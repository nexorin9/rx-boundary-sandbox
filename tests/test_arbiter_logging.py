"""
测试仲裁日志与审计记录
验证仲裁决策的防篡改写入与追溯查询
"""

import pytest
import sys
import os
from datetime import datetime, timedelta
from typing import Optional

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))

from arbiter import (
    ArbiterConfig,
    RuleResult,
    LLMResult,
    ArbitrationResult,
    ArbitrationDecision,
    resolve_conflict,
    log_arbiter_decision
)


class InMemoryAuditStore:
    """内存审计存储（临时替代SQLite）"""

    def __init__(self):
        self._store = []
        self._hash_chain = []

    def add_audit_entry(
        self,
        prescription_id: str,
        rule_result: Optional[RuleResult],
        llm_result: Optional[LLMResult],
        decision: ArbitrationResult
    ) -> dict:
        """添加仲裁审计日志条目"""
        entry = log_arbiter_decision(prescription_id, rule_result, llm_result, decision)
        entry["timestamp"] = datetime.now().isoformat()
        entry["id"] = len(self._store) + 1

        # 防篡改：计算哈希链
        if self._hash_chain:
            prev_hash = self._hash_chain[-1]["entry_hash"]
        else:
            prev_hash = "0000000000000000"

        entry_data = f"{entry['prescription_id']}|{entry['timestamp']}|{entry['decision']}|{prev_hash}"
        import hashlib
        entry_hash = hashlib.sha256(entry_data.encode()).hexdigest()
        entry["entry_hash"] = entry_hash
        entry["prev_hash"] = prev_hash

        self._store.append(entry)
        self._hash_chain.append(entry)
        return entry

    def query_by_prescription_id(self, prescription_id: str) -> list:
        """按处方ID查询审计记录"""
        return [e for e in self._store if e["prescription_id"] == prescription_id]

    def query_by_time_range(self, start: datetime, end: datetime) -> list:
        """按时段查询审计记录"""
        result = []
        for e in self._store:
            ts = datetime.fromisoformat(e["timestamp"])
            if start <= ts <= end:
                result.append(e)
        return result

    def verify_chain_integrity(self) -> bool:
        """验证哈希链完整性"""
        if not self._hash_chain:
            return True

        import hashlib
        for i in range(len(self._hash_chain)):
            entry = self._hash_chain[i]
            if i == 0:
                if entry["prev_hash"] != "0000000000000000":
                    return False
            else:
                prev_entry = self._hash_chain[i - 1]
                if entry["prev_hash"] != prev_entry["entry_hash"]:
                    return False

            # 重新计算哈希验证
            entry_data = f"{entry['prescription_id']}|{entry['timestamp']}|{entry['decision']}|{entry['prev_hash']}"
            expected_hash = hashlib.sha256(entry_data.encode()).hexdigest()
            if entry["entry_hash"] != expected_hash:
                return False

        return True

    def get_all(self) -> list:
        """获取所有审计记录"""
        return list(self._store)


class TestArbiterLogging:
    """测试仲裁日志与审计记录"""

    def setup_method(self):
        """每个测试前设置"""
        self.store = InMemoryAuditStore()
        self.config = ArbiterConfig()

    def test_add_single_audit_entry(self):
        """测试添加单条审计记录"""
        rule_result = RuleResult(
            boundary_type="contraindication",
            severity="severe",
            description="严重禁忌症",
            rule_id="CI-001"
        )
        llm_result = LLMResult(
            boundary_type="contraindication",
            severity="severe",
            description="严重禁忌症",
            confidence=0.9,
            reasoning="LLM分析"
        )
        decision = resolve_conflict(rule_result, llm_result, self.config)

        entry = self.store.add_audit_entry("RX-001", rule_result, llm_result, decision)

        assert entry["prescription_id"] == "RX-001"
        assert entry["decision"] == "block"
        assert entry["final_severity"] == "severe"
        assert entry["rule_triggered"] == True
        assert entry["llm_triggered"] == True
        assert entry["requires_human_review"] == True
        assert "contraindication_severe" in entry["triggers"]
        assert "timestamp" in entry
        assert "entry_hash" in entry

    def test_add_multiple_audit_entries(self):
        """测试添加多条审计记录（验证哈希链）"""
        for i in range(3):
            rule_result = RuleResult(
                boundary_type="ddi",
                severity="moderate",
                description=f"中度DDI-{i}"
            )
            decision = resolve_conflict(rule_result, None, self.config)
            self.store.add_audit_entry(f"RX-{i:03d}", rule_result, None, decision)

        assert len(self.store.get_all()) == 3
        assert self.store.verify_chain_integrity() == True

    def test_hash_chain_integrity(self):
        """测试哈希链完整性验证"""
        entries = []
        for i in range(5):
            rule_result = RuleResult(
                boundary_type="cumulative",
                severity="mild" if i % 2 == 0 else "moderate",
                description=f"累计用量-{i}"
            )
            llm_result = LLMResult(
                boundary_type="cumulative",
                severity="moderate",
                description="中度累计用量",
                confidence=0.8,
                reasoning="LLM分析"
            )
            decision = resolve_conflict(rule_result, llm_result, self.config)
            entry = self.store.add_audit_entry(f"RX-{i:03d}", rule_result, llm_result, decision)
            entries.append(entry)

        # 验证每条记录的prev_hash指向前一条
        for i in range(1, 5):
            assert entries[i]["prev_hash"] == entries[i - 1]["entry_hash"]

        # 验证整链完整
        assert self.store.verify_chain_integrity() == True

    def test_query_by_prescription_id(self):
        """测试按处方ID查询"""
        rule_result = RuleResult(
            boundary_type="indication",
            severity="mild",
            description="适应症不符"
        )
        decision = resolve_conflict(rule_result, None, self.config)
        self.store.add_audit_entry("RX-TARGET", rule_result, None, decision)

        # 添加其他处方
        for i in range(3):
            r = RuleResult(boundary_type="ddi", severity="mild", description="DDI")
            d = resolve_conflict(r, None, self.config)
            self.store.add_audit_entry(f"RX-OTHER-{i}", r, None, d)

        results = self.store.query_by_prescription_id("RX-TARGET")
        assert len(results) == 1
        assert results[0]["prescription_id"] == "RX-TARGET"

    def test_query_by_time_range(self):
        """测试按时段查询"""
        # 添加两条记录
        rule1 = RuleResult(boundary_type="ddi", severity="mild", description="DDI1")
        dec1 = resolve_conflict(rule1, None, self.config)
        self.store.add_audit_entry("RX-001", rule1, None, dec1)

        import time
        time.sleep(0.01)  # 确保时间戳不同

        rule2 = RuleResult(boundary_type="ddi", severity="moderate", description="DDI2")
        dec2 = resolve_conflict(rule2, None, self.config)
        self.store.add_audit_entry("RX-002", rule2, None, dec2)

        all_entries = self.store.get_all()
        start_time = datetime.fromisoformat(all_entries[0]["timestamp"])
        end_time = datetime.now()

        results = self.store.query_by_time_range(start_time, end_time)
        assert len(results) == 2

    def test_audit_log_structure_for_report(self):
        """测试审计日志结构化输出（供报告生成器使用）"""
        rule_result = RuleResult(
            boundary_type="contraindication",
            severity="severe",
            description="严重禁忌症",
            rule_id="CI-001",
            reasoning="规则引擎检测到用药禁忌"
        )
        llm_result = LLMResult(
            boundary_type="contraindication",
            severity="severe",
            description="严重禁忌症",
            confidence=0.95,
            reasoning="LLM分析确认",
            llm_used=True
        )
        decision = resolve_conflict(rule_result, llm_result, self.config)
        entry = self.store.add_audit_entry("RX-REPORT-TEST", rule_result, llm_result, decision)

        # 验证报告生成器需要的关键字段
        assert "prescription_id" in entry
        assert "timestamp" in entry
        assert "decision" in entry
        assert "final_severity" in entry
        assert "final_boundary_type" in entry
        assert "rule_triggered" in entry
        assert "llm_triggered" in entry
        assert "requires_human_review" in entry
        assert "triggers" in entry
        assert "reasoning" in entry

        # 报告可能需要的额外字段
        assert "entry_hash" in entry
        assert "prev_hash" in entry

    def test_human_review_triggers(self):
        """测试触发人工复核的条件"""
        # 场景1：规则severe + LLM一致 → 需要人工复核
        rule_result = RuleResult(
            boundary_type="contraindication",
            severity="severe",
            description="严重禁忌症"
        )
        llm_result = LLMResult(
            boundary_type="contraindication",
            severity="severe",
            description="严重禁忌症",
            confidence=0.9,
            reasoning="LLM分析"
        )
        decision = resolve_conflict(rule_result, llm_result, self.config)
        entry = self.store.add_audit_entry("RX-HR-1", rule_result, llm_result, decision)

        assert entry["requires_human_review"] == True
        assert entry["decision"] == "block"

        # 场景2：仅LLM降级 → 需要人工复核
        llm_degraded = LLMResult(
            boundary_type="unknown",
            severity="moderate",
            description="建议人工复核",
            confidence=0.0,
            reasoning="",
            llm_used=False,
            degraded_reason="API timeout"
        )
        decision2 = resolve_conflict(None, llm_degraded, self.config)
        entry2 = self.store.add_audit_entry("RX-HR-2", None, llm_degraded, decision2)

        assert entry2["requires_human_review"] == True

    def test_empty_store_integrity(self):
        """测试空存储的完整性验证"""
        empty_store = InMemoryAuditStore()
        assert empty_store.verify_chain_integrity() == True

    def test_favor_rule_decision_logged(self):
        """测试采纳规则引擎决策时的日志记录"""
        rule_result = RuleResult(
            boundary_type="ddi",
            severity="severe",
            description="严重DDI"
        )
        llm_result = LLMResult(
            boundary_type="ddi",
            severity="moderate",
            description="中度DDI",
            confidence=0.7,
            reasoning="LLM分析"
        )
        decision = resolve_conflict(rule_result, llm_result, self.config)
        entry = self.store.add_audit_entry("RX-FAVOR-RULE", rule_result, llm_result, decision)

        assert entry["decision"] == "favor_rule"
        assert entry["final_severity"] == "severe"
        assert entry["rule_triggered"] == True
        assert entry["llm_triggered"] == True

    def test_favor_llm_decision_logged(self):
        """测试采纳LLM决策时的日志记录"""
        rule_result = RuleResult(
            boundary_type="cumulative",
            severity="mild",
            description="轻微累计用量超限"
        )
        llm_result = LLMResult(
            boundary_type="cumulative",
            severity="critical",
            description="严重累计用量超限",
            confidence=0.95,
            reasoning="LLM分析"
        )
        decision = resolve_conflict(rule_result, llm_result, self.config)
        entry = self.store.add_audit_entry("RX-FAVOR-LLM", rule_result, llm_result, decision)

        assert entry["decision"] == "favor_llm"
        assert entry["final_severity"] == "critical"
        assert entry["rule_triggered"] == True
        assert entry["llm_triggered"] == True


class TestArbiterHistoryQuery:
    """测试仲裁历史查询接口"""

    def setup_method(self):
        """每个测试前设置"""
        self.store = InMemoryAuditStore()
        self.config = ArbiterConfig()

    def _add_sample_entries(self, count: int):
        """批量添加示例条目"""
        severities = ["mild", "moderate", "severe", "critical"]
        for i in range(count):
            rule_result = RuleResult(
                boundary_type="ddi",
                severity=severities[i % len(severities)],
                description=f"DDI-{i}"
            )
            decision = resolve_conflict(rule_result, None, self.config)
            self.store.add_audit_entry(f"RX-{i:04d}", rule_result, None, decision)

    def test_query_interface_by_prescription_id(self):
        """测试处方ID查询接口"""
        self._add_sample_entries(10)
        result = self.store.query_by_prescription_id("RX-0005")
        assert len(result) == 1
        assert result[0]["prescription_id"] == "RX-0005"

    def test_query_interface_returns_empty_for_not_found(self):
        """测试查询不存在处方返回空"""
        self._add_sample_entries(5)
        result = self.store.query_by_prescription_id("RX-NOT-EXIST")
        assert len(result) == 0

    def test_all_entries_retrievable(self):
        """测试所有条目可检索"""
        self._add_sample_entries(20)
        all_entries = self.store.get_all()
        assert len(all_entries) == 20


if __name__ == "__main__":
    pytest.main([__file__, "-v"])