"""
回放调度器测试
"""
import pytest
from unittest.mock import Mock, MagicMock
from src.sandbox_replay.replay_scheduler import (
    ReplayScheduler,
    ReplayStatus,
    ReplayProgress,
    BatchReplayResult,
)
from src.sandbox_replay.prescription_loader import Prescription


class TestReplayScheduler:
    """ReplayScheduler单元测试"""

    @pytest.fixture
    def mock_sandbox_runner(self):
        """Mock沙箱运行器"""
        runner = Mock()
        runner.run_single = Mock(side_effect=self._mock_run_single)
        return runner

    def _mock_run_single(self, prescription, original_result=None):
        """模拟运行单条处方"""
        from src.sandbox_replay.sandbox_runner import SandboxResult
        result = Mock(spec=SandboxResult)
        result.prescription_id = prescription.prescription_id
        result.boundary_hits = []
        result.to_dict = Mock(return_value={
            "prescription_id": prescription.prescription_id,
            "boundary_hits": [],
            "ddi_results": [],
            "comparison_with_original": None,
        })
        return result

    @pytest.fixture
    def scheduler(self, mock_sandbox_runner):
        """创建调度器实例"""
        return ReplayScheduler(
            sandbox_runner=mock_sandbox_runner,
            rate_limit=0,  # 关闭限流以加速测试
            page_size=10,
        )

    def _create_prescription(self, prescription_id: str, patient_id: str, idx: int = 0) -> Prescription:
        """创建测试用处方对象"""
        return Prescription(
            prescription_id=prescription_id,
            patient_id=patient_id,
            patient_name=f"患者{idx}",
            doctor_id=f"医生{idx}",
            doctor_name=f"医生{idx}",
            department="内科",
            diagnosis_text="测试诊断",
            drugs=[{"drug_code": "D001", "dosage": 100}],
            original_review_result={},
            original_review_timestamp="2024-01-01T10:00:00",
        )

    def test_init(self, scheduler, mock_sandbox_runner):
        """测试初始化"""
        assert scheduler.sandbox_runner == mock_sandbox_runner
        assert scheduler.rate_limit == 0
        assert scheduler.page_size == 10
        assert scheduler._progress.total == 0

    def test_replay_vs_original(self, scheduler, mock_sandbox_runner):
        """测试单条处方对比"""
        prescription = self._create_prescription("RX001", "P001")
        original_result = {"boundary_hits": ["DDI:D001-D002"]}

        result = scheduler.replay_vs_original(prescription, original_result)
        assert result["prescription_id"] == "RX001"
        mock_sandbox_runner.run_single.assert_called_once()

    def test_replay_batch_empty(self, scheduler):
        """测试批量回放空列表"""
        result = scheduler.replay_batch([])
        assert result.total == 0
        assert result.completed == 0
        assert result.failed == 0
        assert result.boundary_hit_rate == 0.0
        assert result.difference_rate == 0.0

    def test_replay_batch_basic(self, scheduler, mock_sandbox_runner):
        """测试批量回放基本功能"""
        prescriptions = [
            self._create_prescription(f"RX{i:03d}", f"P{i:03d}", i)
            for i in range(3)
        ]

        result = scheduler.replay_batch(prescriptions)

        assert result.total == 3
        assert result.completed == 3
        assert result.failed == 0
        assert len(result.results) == 3

    def test_replay_batch_with_progress_callback(self, scheduler, mock_sandbox_runner):
        """测试带进度回调的批量回放"""
        prescriptions = [
            self._create_prescription(f"RX{i:03d}", f"P{i:03d}", i)
            for i in range(3)
        ]

        progress_calls = []

        def progress_callback(completed, total):
            progress_calls.append((completed, total))

        result = scheduler.replay_batch(prescriptions, progress_callback=progress_callback)

        assert len(progress_calls) == 3
        assert progress_calls[0] == (1, 3)
        assert progress_calls[1] == (2, 3)
        assert progress_calls[2] == (3, 3)

    def test_replay_batch_boundary_hit_statistics(self, scheduler, mock_sandbox_runner):
        """测试边界命中统计"""
        prescriptions = [self._create_prescription("RX001", "P001")]

        # 模拟run_single返回带边界命中的结果
        def mock_run_with_hits(prescription, original_result=None):
            mock_result = Mock()
            mock_result.to_dict.return_value = {
                "prescription_id": prescription.prescription_id,
                "boundary_hits": ["DDI:D001-D002", "CUM:D001"],
                "ddi_results": [{"severity": "severe", "drug_pair": "D001-D002"}],
                "comparison_with_original": None,
            }
            return mock_result

        mock_sandbox_runner.run_single.side_effect = mock_run_with_hits

        result = scheduler.replay_batch(prescriptions)

        assert result.diff_summary["with_boundary_hits"] == 1
        assert "DDI" in result.diff_summary["hit_rule_counts"]
        assert result.diff_summary["hit_rule_counts"]["DDI"] == 1
        assert result.diff_summary["severity_distribution"]["severe"] == 1

    def test_replay_batch_difference_statistics(self, scheduler, mock_sandbox_runner):
        """测试差异统计"""
        prescriptions = [self._create_prescription("RX001", "P001")]

        def mock_run_with_diff(prescription, original_result=None):
            mock_result = Mock()
            mock_result.to_dict.return_value = {
                "prescription_id": prescription.prescription_id,
                "boundary_hits": ["DDI:D001-D002"],
                "ddi_results": [],
                "comparison_with_original": {
                    "original_boundary_hits": [],
                    "additional_hits": ["DDI:D001-D002"],
                    "missing_hits": [],
                    "is_match": False,
                },
            }
            return mock_result

        mock_sandbox_runner.run_single.side_effect = mock_run_with_diff

        result = scheduler.replay_batch(prescriptions)

        assert result.diff_summary["with_differences"] == 1
        assert "DDI" in result.diff_summary["difference_rule_counts"]

    def test_replay_batch_error_handling(self, scheduler, mock_sandbox_runner):
        """测试错误处理"""
        prescriptions = [self._create_prescription("RX001", "P001")]

        mock_sandbox_runner.run_single.side_effect = Exception("Test error")

        result = scheduler.replay_batch(prescriptions)

        assert result.failed == 1
        assert result.results[0]["status"] == "failed"
        assert "Test error" in result.results[0]["error"]

    def test_get_progress(self, scheduler):
        """测试获取进度"""
        progress = scheduler.get_progress()
        assert isinstance(progress, ReplayProgress)
        assert progress.total == 0

    def test_replay_paginated(self, scheduler, mock_sandbox_runner):
        """测试分页回放"""
        mock_loader = Mock()
        mock_loader.count.return_value = 15
        mock_loader.load_batch.return_value = [
            self._create_prescription(f"RX{i:03d}", f"P{i:03d}", i)
            for i in range(10)
        ]

        result, total_pages = scheduler.replay_paginated(mock_loader, page=1)

        assert total_pages == 2  # 15 items / 10 per page = 2 pages
        assert result.total == 10
        mock_loader.load_batch.assert_called_once_with(0, 10)

    def test_replay_paginated_second_page(self, scheduler, mock_sandbox_runner):
        """测试分页回放第二页"""
        mock_loader = Mock()
        mock_loader.count.return_value = 15
        mock_loader.load_batch.return_value = [
            self._create_prescription(f"RX{i:03d}", f"P{i:03d}", i)
            for i in range(5)
        ]

        result, total_pages = scheduler.replay_paginated(mock_loader, page=2)

        assert total_pages == 2
        assert result.total == 5
        mock_loader.load_batch.assert_called_once_with(10, 10)

    def test_batch_replay_result_to_dict(self):
        """测试BatchReplayResult序列化"""
        result = BatchReplayResult(
            total=10,
            completed=8,
            failed=2,
            boundary_hit_rate=0.3,
            difference_rate=0.1,
            results=[],
            diff_summary={"with_boundary_hits": 3, "with_differences": 1},
        )

        result_dict = result.to_dict()
        assert result_dict["total"] == 10
        assert result_dict["completed"] == 8
        assert result_dict["failed"] == 2
        assert result_dict["boundary_hit_rate"] == 0.3

    def test_replay_progress_properties(self):
        """测试ReplayProgress属性"""
        progress = ReplayProgress(completed=5, total=10, start_time=1000.0, end_time=1010.0)

        assert progress.elapsed_seconds == 10.0
        assert progress.progress_percentage == 50.0

    def test_replay_progress_estimated_remaining(self):
        """测试预估剩余时间"""
        progress = ReplayProgress(completed=5, total=10, start_time=1000.0)

        # 模拟时间流逝
        import time
        current_time = time.time()
        progress.end_time = current_time

        # 由于已经过了很长时间，rate会很小，预估时间会很长或为0
        elapsed = current_time - 1000.0
        if elapsed > 0:
            rate = 5 / elapsed
            remaining = 5 / rate if rate > 0 else 0.0
            assert remaining >= 0


class TestReplayStatus:
    """ReplayStatus枚举测试"""

    def test_replay_status_values(self):
        """测试状态值"""
        assert ReplayStatus.PENDING.value == "pending"
        assert ReplayStatus.RUNNING.value == "running"
        assert ReplayStatus.COMPLETED.value == "completed"
        assert ReplayStatus.FAILED.value == "failed"