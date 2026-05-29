"""
沙箱回放引擎测试
"""
import pytest
import json
import tempfile
import os
from pathlib import Path

from src.sandbox_replay import PrescriptionLoader, SandboxRunner, SandboxResult, Prescription


class TestPrescriptionLoader:
    """处方加载器测试"""

    def test_load_from_file(self, tmp_path):
        """测试从文件加载处方"""
        # 创建临时JSONL文件
        data_file = tmp_path / "prescriptions.jsonl"
        data_file.write_text(
            '{"prescription_id":"RX001","patient_id":"P001","patient_name":"测试患者",'
            '"doctor_id":"D001","doctor_name":"李医生","department":"内科","diagnosis_text":"高血压",'
            '"drugs":[{"drug_code":"D001","drug_name":"苯磺酸氨氯地平片","dosage":"5mg"}],'
            '"original_review_result":{"boundary_hits":[]},"original_review_timestamp":"2024-01-01T10:00:00"}'
            "\n"
            '{"prescription_id":"RX002","patient_id":"P002","patient_name":"测试患者2",'
            '"doctor_id":"D002","doctor_name":"王医生","department":"外科","diagnosis_text":"糖尿病",'
            '"drugs":[{"drug_code":"D002","drug_name":"二甲双胍片","dosage":"500mg"}],'
            '"original_review_result":{"boundary_hits":[]},"original_review_timestamp":"2024-01-02T10:00:00"}'
            "\n",
            encoding="utf-8",
        )

        # 测试加载
        loader = PrescriptionLoader(str(data_file))
        prescriptions = loader.load_all()

        assert len(prescriptions) == 2
        assert prescriptions[0].prescription_id == "RX001"
        assert prescriptions[0].patient_name == "测试患者"
        assert prescriptions[1].prescription_id == "RX002"

    def test_load_batch(self, tmp_path):
        """测试批量加载"""
        data_file = tmp_path / "prescriptions.jsonl"
        lines = []
        for i in range(10):
            lines.append(
                json.dumps(
                    {
                        "prescription_id": f"RX{i:03d}",
                        "patient_id": f"P{i:03d}",
                        "patient_name": f"患者{i}",
                        "doctor_id": f"D{i:03d}",
                        "doctor_name": f"医生{i}",
                        "department": "内科",
                        "diagnosis_text": "测试诊断",
                        "drugs": [{"drug_code": f"D{i:03d}", "drug_name": f"药品{i}", "dosage": "10mg"}],
                        "original_review_result": {"boundary_hits": []},
                        "original_review_timestamp": "2024-01-01T10:00:00",
                    },
                    ensure_ascii=False,
                )
            )
        data_file.write_text("\n".join(lines), encoding="utf-8")

        loader = PrescriptionLoader(str(data_file))

        # 测试批量加载
        batch = loader.load_batch(start=2, count=3)
        assert len(batch) == 3
        assert batch[0].prescription_id == "RX002"

    def test_get_by_id(self, tmp_path):
        """测试根据ID获取处方"""
        data_file = tmp_path / "prescriptions.jsonl"
        data_file.write_text(
            '{"prescription_id":"RX999","patient_id":"P999","patient_name":"特定患者",'
            '"doctor_id":"D999","doctor_name":"测试医生","department":"内科","diagnosis_text":"高血压",'
            '"drugs":[{"drug_code":"D001","drug_name":"药品","dosage":"5mg"}],'
            '"original_review_result":{},"original_review_timestamp":"2024-01-01T10:00:00"}',
            encoding="utf-8",
        )

        loader = PrescriptionLoader(str(data_file))
        rx = loader.get_by_id("RX999")

        assert rx is not None
        assert rx.prescription_id == "RX999"
        assert rx.patient_name == "特定患者"

    def test_get_by_id_not_found(self, tmp_path):
        """测试ID不存在"""
        data_file = tmp_path / "prescriptions.jsonl"
        data_file.write_text(
            '{"prescription_id":"RX001","patient_id":"P001","patient_name":"患者",'
            '"doctor_id":"D001","doctor_name":"医生","department":"内科","diagnosis_text":"诊断",'
            '"drugs":[],"original_review_result":{},"original_review_timestamp":"2024-01-01T10:00:00"}',
            encoding="utf-8",
        )

        loader = PrescriptionLoader(str(data_file))
        rx = loader.get_by_id("NONEXISTENT")

        assert rx is None

    def test_count(self, tmp_path):
        """测试处方计数"""
        data_file = tmp_path / "prescriptions.jsonl"
        data_file.write_text(
            '{"prescription_id":"RX001","patient_id":"P001","patient_name":"患者1",'
            '"doctor_id":"D001","doctor_name":"医生","department":"内科","diagnosis_text":"诊断",'
            '"drugs":[],"original_review_result":{},"original_review_timestamp":"2024-01-01T10:00:00"}'
            "\n"
            '{"prescription_id":"RX002","patient_id":"P002","patient_name":"患者2",'
            '"doctor_id":"D002","doctor_name":"医生","department":"内科","diagnosis_text":"诊断",'
            '"drugs":[],"original_review_result":{},"original_review_timestamp":"2024-01-01T10:00:00"}'
            "\n"
            '{"prescription_id":"RX003","patient_id":"P003","patient_name":"患者3",'
            '"doctor_id":"D003","doctor_name":"医生","department":"内科","diagnosis_text":"诊断",'
            '"drugs":[],"original_review_result":{},"original_review_timestamp":"2024-01-01T10:00:00"}',
            encoding="utf-8",
        )

        loader = PrescriptionLoader(str(data_file))
        assert loader.count() == 3

    def test_clear_cache(self, tmp_path):
        """测试清除缓存"""
        data_file = tmp_path / "prescriptions.jsonl"
        data_file.write_text(
            '{"prescription_id":"RX001","patient_id":"P001","patient_name":"患者",'
            '"doctor_id":"D001","doctor_name":"医生","department":"内科","diagnosis_text":"诊断",'
            '"drugs":[],"original_review_result":{},"original_review_timestamp":"2024-01-01T10:00:00"}',
            encoding="utf-8",
        )

        loader = PrescriptionLoader(str(data_file))
        loader.load_all()
        assert loader.count() == 1

        loader.clear_cache()
        assert len(loader._cache) == 0


class TestSandboxRunner:
    """沙箱运行器测试"""

    def test_run_single_without_engines(self):
        """测试无引擎时的单条处方运行"""
        prescription = Prescription(
            prescription_id="RX001",
            patient_id="P001",
            patient_name="测试患者",
            doctor_id="D001",
            doctor_name="李医生",
            department="内科",
            diagnosis_text="高血压",
            drugs=[{"drug_code": "D001", "drug_name": "药品1", "dosage": "5mg"}],
            original_review_result={},
            original_review_timestamp="2024-01-01T10:00:00",
        )

        runner = SandboxRunner()
        result = runner.run_single(prescription)

        assert result.prescription_id == "RX001"
        assert result.replay_result is not None
        assert "boundary_hits" in result.to_dict()

    def test_run_single_with_comparison(self):
        """测试与原始结果对比"""
        prescription = Prescription(
            prescription_id="RX001",
            patient_id="P001",
            patient_name="测试患者",
            doctor_id="D001",
            doctor_name="李医生",
            department="内科",
            diagnosis_text="高血压",
            drugs=[{"drug_code": "D001", "drug_name": "药品1", "dosage": "5mg"}],
            original_review_result={},
            original_review_timestamp="2024-01-01T10:00:00",
        )

        original_result = {"boundary_hits": ["DDI:D001-D002"]}

        runner = SandboxRunner()
        result = runner.run_single(prescription, original_result)

        assert result.comparison_with_original is not None
        assert "original_boundary_hits" in result.comparison_with_original
        assert "additional_hits" in result.comparison_with_original
        assert "missing_hits" in result.comparison_with_original

    def test_run_batch(self):
        """测试批量运行"""
        prescriptions = [
            Prescription(
                prescription_id=f"RX{i:03d}",
                patient_id=f"P{i:03d}",
                patient_name=f"患者{i}",
                doctor_id=f"D{i:03d}",
                doctor_name=f"医生{i}",
                department="内科",
                diagnosis_text="高血压",
                drugs=[{"drug_code": f"D{i:03d}", "drug_name": f"药品{i}", "dosage": "5mg"}],
                original_review_result={},
                original_review_timestamp="2024-01-01T10:00:00",
            )
            for i in range(3)
        ]

        runner = SandboxRunner()
        results = runner.run_batch(prescriptions)

        assert len(results) == 3
        assert results[0].prescription_id == "RX000"
        assert results[1].prescription_id == "RX001"
        assert results[2].prescription_id == "RX002"

    def test_run_batch_with_progress_callback(self):
        """测试带进度回调的批量运行"""
        prescriptions = [
            Prescription(
                prescription_id=f"RX{i:03d}",
                patient_id=f"P{i:03d}",
                patient_name=f"患者{i}",
                doctor_id=f"D{i:03d}",
                doctor_name=f"医生{i}",
                department="内科",
                diagnosis_text="高血压",
                drugs=[{"drug_code": f"D{i:03d}", "drug_name": f"药品{i}", "dosage": "5mg"}],
                original_review_result={},
                original_review_timestamp="2024-01-01T10:00:00",
            )
            for i in range(3)
        ]

        runner = SandboxRunner()
        progress_log = []

        def progress_callback(completed, total):
            progress_log.append((completed, total))

        runner.run_batch(prescriptions, progress_callback=progress_callback)

        assert len(progress_log) == 3
        assert progress_log[0] == (1, 3)
        assert progress_log[1] == (2, 3)
        assert progress_log[2] == (3, 3)


class TestSandboxResult:
    """沙箱结果测试"""

    def test_to_dict(self):
        """测试结果序列化"""
        result = SandboxResult(
            prescription_id="RX001",
            replay_result={"boundary_hits": ["DDI:D001-D002"]},
            boundary_hits=["DDI:D001-D002"],
            ddi_results=[{"drug_pair": "D001-D002", "severity": "severe"}],
            cumulative_results=[],
            indication_results=[],
            llm_review_text="LLM审方文本",
            arbiter_decision="BLOCK",
            human_review_triggered=True,
            comparison_with_original={"is_match": False},
        )

        result_dict = result.to_dict()

        assert result_dict["prescription_id"] == "RX001"
        assert result_dict["boundary_hits"] == ["DDI:D001-D002"]
        assert result_dict["human_review_triggered"] is True
        assert result_dict["comparison_with_original"]["is_match"] is False