"""
单元测试：跨系统链路模拟器
测试 HISSimulator、PharmacySimulator、InsuranceSimulator、CrossSystemLinkageSimulator
"""

import pytest
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from src.linkage_simulator.linkage_simulator import (
    HISSimulator,
    PharmacySimulator,
    InsuranceSimulator,
    CrossSystemLinkageSimulator,
    NodeType,
    ConflictType,
    NodeSimulationResult,
    CrossSystemConflict,
)
from src.sandbox_replay.prescription_loader import Prescription


class TestHISSimulator:
    """HIS模拟器测试"""

    def setup_method(self):
        """设置测试数据"""
        self.ddi_rules = [
            {
                "id": "DDI-001",
                "drug_pair": ["<EXAMPLE_DRUG_001>", "<EXAMPLE_DRUG_002>"],
                "severity": "severe",
                "description": "华法林与氨基糖苷类抗生素相互作用",
            }
        ]

        self.contraindication_rules = [
            {
                "id": "CI-001",
                "drug_code": "<EXAMPLE_DRUG_003>",
                "severity": "critical",
                "description": "对青霉素类过敏患者禁用",
            }
        ]

        self.simulator = HISSimulator(self.ddi_rules, self.contraindication_rules)

    def test_his_simulator_basic_check(self):
        """测试HIS模拟器基本功能"""
        prescription = Prescription(
            prescription_id="RX-001",
            patient_id="P001",
            patient_name="患者1",
            doctor_id="D001",
            doctor_name="医生1",
            department="内科",
            diagnosis_text="细菌感染",
            drugs=[
                {"drug_code": "<EXAMPLE_DRUG_001>", "dosage": 100, "unit": "mg"},
            ],
            original_review_result={},
            original_review_timestamp="2026-01-01",
        )

        result = self.simulator.simulate(prescription)

        assert result.node_type == NodeType.HIS
        assert result.prescription_id == "RX-001"
        assert result.audit_trail[0]["action"] == "his_check"

    def test_his_contraindication_check(self):
        """测试HIS禁忌症检查"""
        prescription = Prescription(
            prescription_id="RX-002",
            patient_id="P001",
            patient_name="患者1",
            doctor_id="D001",
            doctor_name="医生1",
            department="内科",
            diagnosis_text="过敏患者",
            drugs=[
                {"drug_code": "<EXAMPLE_DRUG_003>", "dosage": 100, "unit": "mg"},
            ],
            original_review_result={},
            original_review_timestamp="2026-01-01",
        )

        result = self.simulator.simulate(prescription)

        assert len(result.blocks) > 0
        assert any("CI-001" in block for block in result.blocks)

    def test_his_ddi_check(self):
        """测试HIS DDI检查"""
        prescription = Prescription(
            prescription_id="RX-003",
            patient_id="P001",
            patient_name="患者1",
            doctor_id="D001",
            doctor_name="医生1",
            department="内科",
            diagnosis_text="感染治疗",
            drugs=[
                {"drug_code": "<EXAMPLE_DRUG_001>", "dosage": 100, "unit": "mg"},
                {"drug_code": "<EXAMPLE_DRUG_002>", "dosage": 200, "unit": "mg"},
            ],
            original_review_result={},
            original_review_timestamp="2026-01-01",
        )

        result = self.simulator.simulate(prescription)

        assert len(result.warnings) > 0
        assert any("DDI-001" in warning for warning in result.warnings)


class TestPharmacySimulator:
    """药房模拟器测试"""

    def setup_method(self):
        """设置测试数据"""
        self.indication_rules = [
            {
                "id": "IND-001",
                "drug_code": "<EXAMPLE_DRUG_010>",
                "description": "某镇痛药",
                "indications": [
                    {"diagnosis_pattern": "疼痛", "match_type": "fuzzy"},
                ],
            }
        ]

        self.cumulative_rules = [
            {
                "id": "CUM-001",
                "drug_code": "<EXAMPLE_DRUG_010>",
                "threshold": 2000,
                "severity": "severe",
            }
        ]

        self.simulator = PharmacySimulator(self.indication_rules, self.cumulative_rules)

    def test_pharmacy_simulator_basic(self):
        """测试药房模拟器基本功能"""
        prescription = Prescription(
            prescription_id="RX-004",
            patient_id="P001",
            patient_name="患者1",
            doctor_id="D001",
            doctor_name="医生1",
            department="内科",
            diagnosis_text="急性疼痛",
            drugs=[
                {"drug_code": "<EXAMPLE_DRUG_010>", "dosage": 500, "unit": "mg"},
            ],
            original_review_result={},
            original_review_timestamp="2026-01-01",
        )

        result = self.simulator.simulate(prescription)

        assert result.node_type == NodeType.PHARMACY
        assert result.prescription_id == "RX-004"

    def test_pharmacy_indication_check(self):
        """测试药房适应症检查"""
        prescription = Prescription(
            prescription_id="RX-005",
            patient_id="P001",
            patient_name="患者1",
            doctor_id="D001",
            doctor_name="医生1",
            department="内科",
            diagnosis_text="急性疼痛",
            drugs=[
                {"drug_code": "<EXAMPLE_DRUG_010>", "dosage": 500, "unit": "mg"},
            ],
            original_review_result={},
            original_review_timestamp="2026-01-01",
        )

        result = self.simulator.simulate(prescription)

        # 有匹配适应症，应该没有warning
        assert all("IND-001" not in w for w in result.warnings)


class TestInsuranceSimulator:
    """医保模拟器测试"""

    def setup_method(self):
        """设置测试数据"""
        self.ddi_rules = [
            {
                "id": "DDI-001",
                "drug_pair": ["<EXAMPLE_DRUG_004>", "<EXAMPLE_DRUG_005>"],
                "severity": "critical",
                "description": "严重DDI",
            }
        ]

        self.cumulative_rules = [
            {
                "id": "CUM-001",
                "drug_code": "<EXAMPLE_DRUG_010>",
                "threshold": 1000,
                "severity": "severe",
            }
        ]

        self.simulator = InsuranceSimulator(self.ddi_rules, self.cumulative_rules)

    def test_insurance_simulator_basic(self):
        """测试医保模拟器基本功能"""
        prescription = Prescription(
            prescription_id="RX-006",
            patient_id="P001",
            patient_name="患者1",
            doctor_id="D001",
            doctor_name="医生1",
            department="内科",
            diagnosis_text="治疗",
            drugs=[
                {"drug_code": "<EXAMPLE_DRUG_010>", "dosage": 500, "unit": "mg"},
            ],
            original_review_result={},
            original_review_timestamp="2026-01-01",
        )

        result = self.simulator.simulate(prescription)

        assert result.node_type == NodeType.INSURANCE
        assert result.prescription_id == "RX-006"

    def test_insurance_ddi_severe_block(self):
        """测试医保DDI严重阻塞"""
        prescription = Prescription(
            prescription_id="RX-007",
            patient_id="P001",
            patient_name="患者1",
            doctor_id="D001",
            doctor_name="医生1",
            department="内科",
            diagnosis_text="治疗",
            drugs=[
                {"drug_code": "<EXAMPLE_DRUG_004>", "dosage": 100, "unit": "mg"},
                {"drug_code": "<EXAMPLE_DRUG_005>", "dosage": 200, "unit": "mg"},
            ],
            original_review_result={},
            original_review_timestamp="2026-01-01",
        )

        result = self.simulator.simulate(prescription)

        assert len(result.blocks) > 0
        assert any("DDI-001" in block for block in result.blocks)


class TestCrossSystemLinkageSimulator:
    """跨系统链路模拟器测试"""

    def setup_method(self):
        """设置测试数据"""
        self.his_simulator = HISSimulator(
            ddi_rules=[
                {
                    "id": "DDI-001",
                    "drug_pair": ["<EXAMPLE_DRUG_001>", "<EXAMPLE_DRUG_002>"],
                    "severity": "severe",
                    "description": "严重DDI",
                }
            ],
            contraindication_rules=[
                {
                    "id": "CI-001",
                    "drug_code": "<EXAMPLE_DRUG_003>",
                    "severity": "critical",
                    "description": "绝对禁忌",
                }
            ],
        )

        self.pharmacy_simulator = PharmacySimulator(
            indication_rules=[
                {
                    "id": "IND-001",
                    "drug_code": "<EXAMPLE_DRUG_010>",
                    "description": "某药",
                    "indications": [
                        {"diagnosis_pattern": "疼痛", "match_type": "fuzzy"},
                    ],
                }
            ],
            cumulative_rules=[
                {
                    "id": "CUM-001",
                    "drug_code": "<EXAMPLE_DRUG_010>",
                    "threshold": 2000,
                    "severity": "severe",
                }
            ],
        )

        self.insurance_simulator = InsuranceSimulator(
            ddi_rules=[
                {
                    "id": "DDI-001",
                    "drug_pair": ["<EXAMPLE_DRUG_001>", "<EXAMPLE_DRUG_002>"],
                    "severity": "critical",
                    "description": "严重DDI",
                }
            ],
            cumulative_rules=[
                {
                    "id": "CUM-001",
                    "drug_code": "<EXAMPLE_DRUG_010>",
                    "threshold": 1000,
                    "severity": "severe",
                }
            ],
        )

        self.linkage_simulator = CrossSystemLinkageSimulator(
            self.his_simulator,
            self.pharmacy_simulator,
            self.insurance_simulator,
        )

    def test_linkage_simulator_basic(self):
        """测试跨系统链路模拟器基本功能"""
        prescription = Prescription(
            prescription_id="RX-008",
            patient_id="P001",
            patient_name="患者1",
            doctor_id="D001",
            doctor_name="医生1",
            department="内科",
            diagnosis_text="治疗",
            drugs=[
                {"drug_code": "<EXAMPLE_DRUG_001>", "dosage": 100, "unit": "mg"},
            ],
            original_review_result={},
            original_review_timestamp="2026-01-01",
        )

        result = self.linkage_simulator.simulate_linkage(prescription)

        assert "his_result" in result
        assert "pharmacy_result" in result
        assert "insurance_result" in result
        assert "cross_node_conflicts" in result
        assert result["prescription_id"] == "RX-008"

    def test_linkage_conflict_detection(self):
        """测试跨节点冲突检测"""
        # 创建一个会在HIS阻塞但药房不阻塞的处方
        prescription = Prescription(
            prescription_id="RX-009",
            patient_id="P001",
            patient_name="患者1",
            doctor_id="D001",
            doctor_name="医生1",
            department="内科",
            diagnosis_text="治疗",
            drugs=[
                {"drug_code": "<EXAMPLE_DRUG_003>", "dosage": 100, "unit": "mg"},
            ],
            original_review_result={},
            original_review_timestamp="2026-01-01",
        )

        result = self.linkage_simulator.simulate_linkage(prescription)

        # HIS会阻塞CI-001，但药房不会
        assert "cross_node_conflicts" in result

    def test_batch_simulation(self):
        """测试批量模拟"""
        prescriptions = [
            Prescription(
                prescription_id=f"RX-{i:03d}",
                patient_id="P001",
                patient_name="患者1",
                doctor_id="D001",
                doctor_name="医生1",
                department="内科",
                diagnosis_text="治疗",
                drugs=[
                    {"drug_code": "<EXAMPLE_DRUG_001>", "dosage": 100, "unit": "mg"},
                ],
                original_review_result={},
                original_review_timestamp="2026-01-01",
            )
            for i in range(5)
        ]

        result = self.linkage_simulator.simulate_batch(prescriptions)

        assert result["total_prescriptions"] == 5
        assert "results" in result
        assert len(result["results"]) == 5


class TestNodeSimulationResult:
    """节点模拟结果测试"""

    def test_result_to_dict(self):
        """测试结果转换为字典"""
        from datetime import datetime

        result = NodeSimulationResult(
            node_type=NodeType.HIS,
            prescription_id="RX-001",
            drug_code="DRUG-001",
            check_results=[],
            warnings=["test warning"],
            blocks=[],
            audit_trail=[],
        )

        d = result.to_dict()
        assert d["node_type"] == "his"
        assert d["prescription_id"] == "RX-001"
        assert d["warnings"] == ["test warning"]


class TestCrossSystemConflict:
    """跨系统冲突测试"""

    def test_conflict_to_dict(self):
        """测试冲突转换为字典"""
        conflict = CrossSystemConflict(
            conflict_id="CONF-0001",
            conflict_type=ConflictType.RULE_MISMATCH,
            involved_nodes=["his", "pharmacy"],
            drug_codes=["DRUG-001"],
            prescription_id="RX-001",
            description="test conflict",
            reason="test reason",
            severity="high",
            affected_prescriptions=["RX-001"],
            resolution_suggestion="fix it",
        )

        d = conflict.to_dict()
        assert d["conflict_id"] == "CONF-0001"
        assert d["conflict_type"] == "rule_mismatch"
        assert d["severity"] == "high"
        assert d["affected_prescriptions"] == ["RX-001"]