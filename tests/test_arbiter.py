"""
测试仲裁器模块
验证混合边界仲裁器的冲突决策逻辑
"""

import pytest
import sys
import os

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


class TestArbiterConfig:
    """测试仲裁配置"""

    def test_default_config(self):
        """测试默认配置"""
        config = ArbiterConfig()
        assert config.default_mode == "safety_first"
        assert config.get_severity_priority("critical") == 100
        assert config.get_severity_priority("severe") == 80
        assert config.get_severity_priority("moderate") == 50
        assert config.get_severity_priority("mild") == 10

    def test_custom_config(self):
        """测试自定义配置"""
        config_data = {
            "default_mode": "safety_first",
            "priority_matrix": {
                "critical": 100,
                "severe": 90,
                "moderate": 60,
                "mild": 20
            }
        }
        config = ArbiterConfig(config_data)
        assert config.get_severity_priority("severe") == 90


class TestResolveConflict:
    """测试冲突仲裁逻辑"""

    def test_both_pass(self):
        """两者都无触发 - 通过"""
        result = resolve_conflict(None, None)
        assert result.decision == ArbitrationDecision.PASS
        assert result.final_severity == "none"

    def test_rule_only_severe(self):
        """仅规则引擎触发严重边界 - 拦截"""
        rule_result = RuleResult(
            boundary_type="contraindication",
            severity="severe",
            description="严重禁忌症",
            rule_id="CI-001"
        )
        result = resolve_conflict(rule_result, None)
        assert result.decision == ArbitrationDecision.BLOCK
        assert result.final_severity == "severe"
        assert result.requires_human_review == True

    def test_llm_only_moderate(self):
        """仅LLM触发中等边界 - 以LLM为准"""
        llm_result = LLMResult(
            boundary_type="ddi",
            severity="moderate",
            description="中度药物相互作用",
            confidence=0.8,
            reasoning="LLM分析发现"
        )
        result = resolve_conflict(None, llm_result)
        assert result.decision == ArbitrationDecision.FAVOR_LLM
        assert result.final_severity == "moderate"

    def test_both_agree_on_severe(self):
        """规则引擎和LLM一致检测到严重边界 - 拦截"""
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
        result = resolve_conflict(rule_result, llm_result)
        assert result.decision == ArbitrationDecision.BLOCK
        assert result.requires_human_review == True

    def test_both_agree_on_mild(self):
        """规则引擎和LLM一致检测到轻微边界 - 通过"""
        rule_result = RuleResult(
            boundary_type="indication",
            severity="mild",
            description="轻微适应症不符"
        )
        llm_result = LLMResult(
            boundary_type="indication",
            severity="mild",
            description="轻微适应症不符",
            confidence=0.9,
            reasoning="LLM分析"
        )
        result = resolve_conflict(rule_result, llm_result)
        assert result.decision == ArbitrationDecision.PASS

    def test_rule_more_severe_than_llm(self):
        """规则引擎比LLM更严重 - 采纳规则"""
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
        result = resolve_conflict(rule_result, llm_result)
        assert result.decision == ArbitrationDecision.FAVOR_RULE
        assert result.final_severity == "severe"

    def test_llm_more_severe_than_rule(self):
        """LLM比规则引擎更严重 - 采纳LLM"""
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
        result = resolve_conflict(rule_result, llm_result)
        assert result.decision == ArbitrationDecision.FAVOR_LLM
        assert result.final_severity == "critical"

    def test_llm_degraded_with_rule(self):
        """LLM降级但规则引擎有结果 - 以规则为准"""
        rule_result = RuleResult(
            boundary_type="ddi",
            severity="severe",
            description="严重DDI"
        )
        llm_result = LLMResult(
            boundary_type="unknown",
            severity="mild",
            description="建议人工复核",
            confidence=0.0,
            reasoning="",
            llm_used=False,
            degraded_reason="API timeout"
        )
        result = resolve_conflict(rule_result, llm_result)
        assert result.decision == ArbitrationDecision.REQUIRE_HUMAN_REVIEW
        assert result.requires_human_review == True
        assert "llm_degraded" in result.triggers

    def test_llm_degraded_without_rule(self):
        """LLM降级且规则引擎无结果 - 人工复核"""
        llm_result = LLMResult(
            boundary_type="unknown",
            severity="moderate",
            description="建议人工复核",
            confidence=0.0,
            reasoning="",
            llm_used=False,
            degraded_reason="API timeout"
        )
        result = resolve_conflict(None, llm_result)
        assert result.decision == ArbitrationDecision.DEGRADED_MODE
        assert result.requires_human_review == True


class TestLogArbiterDecision:
    """测试仲裁日志记录"""

    def test_log_decision(self):
        """测试仲裁决策日志"""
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
        decision = ArbitrationResult(
            decision=ArbitrationDecision.BLOCK,
            final_severity="severe",
            final_boundary_type="contraindication",
            description="严重禁忌症",
            reasoning="规则与LLM一致",
            rule_result=rule_result,
            llm_result=llm_result,
            requires_human_review=True,
            triggers=["contraindication_severe"]
        )

        log = log_arbiter_decision("RX-001", rule_result, llm_result, decision)

        assert log["prescription_id"] == "RX-001"
        assert log["decision"] == "block"
        assert log["final_severity"] == "severe"
        assert log["rule_triggered"] == True
        assert log["llm_triggered"] == True
        assert log["requires_human_review"] == True
        assert "contraindication_severe" in log["triggers"]


if __name__ == "__main__":
    pytest.main([__file__, "-v"])