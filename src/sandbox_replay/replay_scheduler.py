"""
AI审方沙箱回放调度器
支持批量回放调度、多批次处方并行回放，对比输出差异报告
"""
from dataclasses import dataclass, field
from typing import List, Dict, Any, Optional, Callable, Tuple
from enum import Enum
import time


class ReplayStatus(Enum):
    """回放状态"""
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


@dataclass
class ReplayProgress:
    """回放进度"""
    completed: int = 0
    total: int = 0
    failed: int = 0
    start_time: Optional[float] = None
    end_time: Optional[float] = None

    @property
    def elapsed_seconds(self) -> float:
        """已用时间（秒）"""
        if self.start_time is None:
            return 0.0
        end = self.end_time if self.end_time else time.time()
        return end - self.start_time

    @property
    def estimated_remaining_seconds(self) -> float:
        """预估剩余时间（秒）"""
        if self.completed == 0 or self.start_time is None:
            return 0.0
        elapsed = self.elapsed_seconds
        rate = self.completed / elapsed if elapsed > 0 else 0.0
        remaining = self.total - self.completed
        return remaining / rate if rate > 0 else 0.0

    @property
    def progress_percentage(self) -> float:
        """进度百分比"""
        if self.total == 0:
            return 0.0
        return (self.completed / self.total) * 100


@dataclass
class BatchReplayResult:
    """批量回放结果"""
    total: int
    completed: int
    failed: int
    boundary_hit_rate: float
    difference_rate: float
    results: List[Dict[str, Any]]
    diff_summary: Dict[str, Any]

    def to_dict(self) -> Dict[str, Any]:
        """转换为字典"""
        return {
            "total": self.total,
            "completed": self.completed,
            "failed": self.failed,
            "boundary_hit_rate": self.boundary_hit_rate,
            "difference_rate": self.difference_rate,
            "results": self.results,
            "diff_summary": self.diff_summary,
        }


class ReplayScheduler:
    """回放调度器"""

    def __init__(
        self,
        sandbox_runner,
        rate_limit: int = 10,
        page_size: int = 100,
    ):
        """
        初始化回放调度器

        Args:
            sandbox_runner: 沙箱运行器实例
            rate_limit: 每秒最大回放数（限流）
            page_size: 分页大小
        """
        self.sandbox_runner = sandbox_runner
        self.rate_limit = rate_limit
        self.page_size = page_size
        self._progress = ReplayProgress()

    def replay_vs_original(
        self,
        prescription,
        original_result: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """
        对比单条处方回放结果与原AI审方结果

        Args:
            prescription: 处方对象
            original_result: 原始AI审方结果

        Returns:
            对比结果字典
        """
        result = self.sandbox_runner.run_single(prescription, original_result)
        return result.to_dict()

    def replay_batch(
        self,
        prescriptions: List,
        original_results: Optional[Dict[str, Dict[str, Any]]] = None,
        progress_callback: Optional[Callable[[int, int], None]] = None,
    ) -> BatchReplayResult:
        """
        批量回放处方

        Args:
            prescriptions: 处方列表
            original_results: 原始AI审方结果字典
            progress_callback: 进度回调函数

        Returns:
            批量回放结果
        """
        total = len(prescriptions)
        self._progress = ReplayProgress(total=total, start_time=time.time())

        results = []
        diff_summary = {
            "total_prescriptions": total,
            "with_boundary_hits": 0,
            "with_differences": 0,
            "hit_rule_counts": {},
            "difference_rule_counts": {},
            "severity_distribution": {"mild": 0, "moderate": 0, "severe": 0, "critical": 0},
        }

        for idx, prescription in enumerate(prescriptions):
            try:
                original_result = None
                if original_results:
                    original_result = original_results.get(prescription.prescription_id)

                result_dict = self.replay_vs_original(prescription, original_result)
                results.append(result_dict)

                # 更新进度
                self._progress.completed += 1

                # 统计边界命中
                boundary_hits = result_dict.get("boundary_hits", [])
                if boundary_hits:
                    diff_summary["with_boundary_hits"] += 1
                    for hit in boundary_hits:
                        rule_type = hit.split(":")[0] if ":" in hit else hit
                        diff_summary["hit_rule_counts"][rule_type] = \
                            diff_summary["hit_rule_counts"].get(rule_type, 0) + 1

                # 统计差异
                comparison = result_dict.get("comparison_with_original")
                if comparison:
                    additional = comparison.get("additional_hits", [])
                    missing = comparison.get("missing_hits", [])
                    if additional or missing:
                        diff_summary["with_differences"] += 1
                        for hit in additional + missing:
                            rule_type = hit.split(":")[0] if ":" in hit else hit
                            diff_summary["difference_rule_counts"][rule_type] = \
                                diff_summary["difference_rule_counts"].get(rule_type, 0) + 1

                # 统计严重程度
                for ddi_result in result_dict.get("ddi_results", []):
                    severity = ddi_result.get("severity", "mild").lower()
                    if severity in diff_summary["severity_distribution"]:
                        diff_summary["severity_distribution"][severity] += 1

                if progress_callback:
                    progress_callback(self._progress.completed, total)

                # 限流
                if self.rate_limit > 0 and idx < total - 1:
                    time.sleep(1.0 / self.rate_limit)

            except Exception as e:
                self._progress.failed += 1
                results.append({
                    "prescription_id": prescription.prescription_id if hasattr(prescription, 'prescription_id') else f"unknown_{idx}",
                    "error": str(e),
                    "status": "failed",
                })

        # 计算完成
        self._progress.end_time = time.time()
        completed = self._progress.completed - self._progress.failed
        boundary_hit_rate = diff_summary["with_boundary_hits"] / total if total > 0 else 0.0
        difference_rate = diff_summary["with_differences"] / total if total > 0 else 0.0

        return BatchReplayResult(
            total=total,
            completed=completed,
            failed=self._progress.failed,
            boundary_hit_rate=boundary_hit_rate,
            difference_rate=difference_rate,
            results=results,
            diff_summary=diff_summary,
        )

    def get_progress(self) -> ReplayProgress:
        """获取当前进度"""
        return self._progress

    def replay_paginated(
        self,
        prescription_loader,
        page: int = 1,
        original_results: Optional[Dict[str, Dict[str, Any]]] = None,
    ) -> Tuple[BatchReplayResult, int]:
        """
        分页回放

        Args:
            prescription_loader: 处方加载器
            page: 页码（从1开始）
            original_results: 原始AI审方结果

        Returns:
            (批量回放结果, 总页数)
        """
        total_count = prescription_loader.count()
        total_pages = (total_count + self.page_size - 1) // self.page_size

        offset = (page - 1) * self.page_size
        prescriptions = prescription_loader.load_batch(offset, self.page_size)

        result = self.replay_batch(prescriptions, original_results)
        return result, total_pages

    def replay_all_pages(
        self,
        prescription_loader,
        original_results: Optional[Dict[str, Dict[str, Any]]] = None,
        progress_callback: Optional[Callable[[int, int], None]] = None,
    ) -> BatchReplayResult:
        """
        回放所有分页数据

        Args:
            prescription_loader: 处方加载器
            original_results: 原始AI审方结果
            progress_callback: 进度回调函数

        Returns:
            汇总批量回放结果
        """
        total_count = prescription_loader.count()
        total_pages = (total_count + self.page_size - 1) // self.page_size

        all_results = []
        total_completed = 0
        total_failed = 0
        total_boundary_hits = 0
        total_differences = 0
        hit_rule_counts: Dict[str, int] = {}
        difference_rule_counts: Dict[str, int] = {}
        severity_distribution = {"mild": 0, "moderate": 0, "severe": 0, "critical": 0}

        for page in range(1, total_pages + 1):
            offset = (page - 1) * self.page_size
            prescriptions = prescription_loader.load_batch(offset, self.page_size)

            result = self.replay_batch(prescriptions, original_results)
            all_results.extend(result.results)
            total_completed += result.completed
            total_failed += result.failed
            total_boundary_hits += result.diff_summary.get("with_boundary_hits", 0)
            total_differences += result.diff_summary.get("with_differences", 0)

            # 合并统计
            for rule_type, count in result.diff_summary.get("hit_rule_counts", {}).items():
                hit_rule_counts[rule_type] = hit_rule_counts.get(rule_type, 0) + count
            for rule_type, count in result.diff_summary.get("difference_rule_counts", {}).items():
                difference_rule_counts[rule_type] = difference_rule_counts.get(rule_type, 0) + count
            for severity, count in result.diff_summary.get("severity_distribution", {}).items():
                severity_distribution[severity] = severity_distribution.get(severity, 0) + count

            if progress_callback:
                progress_callback(self._progress.completed, total_count)

        # 构建汇总差异摘要
        diff_summary = {
            "total_prescriptions": total_count,
            "with_boundary_hits": total_boundary_hits,
            "with_differences": total_differences,
            "hit_rule_counts": hit_rule_counts,
            "difference_rule_counts": difference_rule_counts,
            "severity_distribution": severity_distribution,
        }

        return BatchReplayResult(
            total=total_count,
            completed=total_completed,
            failed=total_failed,
            boundary_hit_rate=total_boundary_hits / total_count if total_count > 0 else 0.0,
            difference_rate=total_differences / total_count if total_count > 0 else 0.0,
            results=all_results,
            diff_summary=diff_summary,
        )