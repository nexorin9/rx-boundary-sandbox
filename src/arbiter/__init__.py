"""
Arbiter - 混合边界仲裁器
当规则引擎与LLM判断冲突时，按「安全优先」原则仲裁并记录
"""

from typing import Dict, List, Optional, Any
from dataclasses import dataclass, field
from enum import Enum
import logging

logger = logging.getLogger(__name__)


class ArbitrationDecision(Enum):
    """仲裁决策结果"""
    PASS = "pass"
    BLOCK = "block"
    REQUIRE_HUMAN_REVIEW = "require_human_review"
    FAVOR_RULE = "favor_rule"
    FAVOR_LLM = "favor_llm"
    DEGRADED_MODE = "degraded_mode"


class SeverityLevel(Enum):
    """严重程度级别"""
    NONE = "none"
    MILD = "mild"
    MODERATE = "moderate"
    SEVERE = "severe"
    CRITICAL = "critical"

    @classmethod
    def from_string(cls, value: str) -> "SeverityLevel":
        """从字符串转换为SeverityLevel"""
        try:
            return cls(value.lower())
        except ValueError:
            return cls.MODERATE

    def get_priority_score(self) -> int:
        """获取优先级分数用于排序"""
        score_map = {
            "none": 0,
            "mild": 10,
            "moderate": 50,
            "severe": 80,
            "critical": 100
        }
        return score_map.get(self.value, 50)


@dataclass
class RuleResult:
    """规则引擎结果"""
    boundary_type: str  # contraindication, ddi, cumulative, indication
    severity: str
    description: str
    rule_id: Optional[str] = None
    confidence: float = 1.0
    reasoning: str = ""
    rules_applied: bool = True
    raw_output: Optional[str] = None


@dataclass
class LLMResult:
    """LLM判断结果"""
    boundary_type: str
    severity: str
    description: str
    confidence: float
    reasoning: str
    llm_used: bool = True
    raw_output: Optional[str] = None
    degraded_reason: Optional[str] = None


@dataclass
class ArbitrationResult:
    """仲裁结果"""
    decision: ArbitrationDecision
    final_severity: str
    final_boundary_type: str
    description: str
    reasoning: str
    rule_result: Optional[RuleResult] = None
    llm_result: Optional[LLMResult] = None
    requires_human_review: bool = False
    triggers: List[str] = field(default_factory=list)


@dataclass
class ConflictResolutionConfig:
    """冲突解决配置"""
    when_rule_is_severe: str = "favor_rule"
    when_llm_is_severe: str = "favor_llm"
    when_both_moderate: str = "favor_llm"
    when_both_severe: str = "require_human_review"


class ArbiterConfig:
    """仲裁策略配置类"""

    def __init__(self, config: Optional[Dict[str, Any]] = None):
        """
        初始化仲裁配置

        Args:
            config: 配置字典，包含default_mode、priority_matrix、conflict_resolution
        """
        if config is None:
            config = {}

        self.default_mode = config.get('default_mode', 'safety_first')
        self.priority_matrix = config.get('priority_matrix', self._default_priority_matrix())
        self.conflict_resolution = self._parse_conflict_resolution(
            config.get('conflict_resolution', {})
        )

    def _default_priority_matrix(self) -> Dict[str, int]:
        """默认优先级矩阵"""
        return {
            "critical": 100,
            "severe": 80,
            "moderate": 50,
            "mild": 10,
            "none": 0
        }

    def _parse_conflict_resolution(self, data: Dict[str, Any]) -> ConflictResolutionConfig:
        """解析冲突解决配置"""
        rule_vs_llm = data.get('rule_vs_llm', {})
        return ConflictResolutionConfig(
            when_rule_is_severe=rule_vs_llm.get('when_rule_is_severe', 'favor_rule'),
            when_llm_is_severe=rule_vs_llm.get('when_llm_is_severe', 'favor_llm'),
            when_both_moderate=rule_vs_llm.get('when_both_moderate', 'favor_llm'),
            when_both_severe=rule_vs_llm.get('when_both_severe', 'require_human_review')
        )

    def get_severity_priority(self, severity: str) -> int:
        """获取严重程度的优先级"""
        return self.priority_matrix.get(severity.lower(), 50)

    def compare_severity(self, sev1: str, sev2: str) -> int:
        """
        比较两个严重程度
        返回: 1 if sev1 > sev2, -1 if sev1 < sev2, 0 if equal
        """
        p1 = self.get_severity_priority(sev1)
        p2 = self.get_severity_priority(sev2)
        if p1 > p2:
            return 1
        elif p1 < p2:
            return -1
        return 0


def resolve_conflict(
    rule_result: Optional[RuleResult],
    llm_result: Optional[LLMResult],
    config: Optional[ArbiterConfig] = None
) -> ArbitrationResult:
    """
    冲突仲裁函数

    当规则引擎与LLM判断冲突时，按「安全优先」原则仲裁

    Args:
        rule_result: 规则引擎结果（可为None表示规则引擎未触发）
        llm_result: LLM判断结果（可为None表示LLM不可用）
        config: 仲裁配置，若为None则使用默认配置

    Returns:
        ArbitrationResult: 仲裁结果
    """
    if config is None:
        config = ArbiterConfig()

    # 处理降级情况
    if llm_result is not None and not llm_result.llm_used:
        # LLM降级模式，以规则引擎结果为准
        return _resolve_degraded_mode(rule_result, llm_result, config)

    # LLM未使用但规则引擎有结果
    if rule_result is not None and llm_result is None:
        return _resolve_rule_only(rule_result, config)

    # 规则引擎未使用但LLM有结果
    if rule_result is None and llm_result is not None:
        return _resolve_llm_only(llm_result, config)

    # 两者都有结果，进行仲裁
    if rule_result is not None and llm_result is not None:
        return _resolve_both(rule_result, llm_result, config)

    # 两者都没有结果 - 通过
    return ArbitrationResult(
        decision=ArbitrationDecision.PASS,
        final_severity="none",
        final_boundary_type="pass",
        description="无边界触发",
        reasoning="规则引擎和LLM均未检测到边界问题"
    )


def _resolve_degraded_mode(
    rule_result: Optional[RuleResult],
    llm_result: LLMResult,
    config: ArbiterConfig
) -> ArbitrationResult:
    """处理LLM降级模式"""
    if rule_result is not None:
        # 规则引擎有结果，以规则为准，但标记需要人工复核
        severity_score = config.get_severity_priority(rule_result.severity)
        requires_review = severity_score >= config.get_severity_priority("severe")

        return ArbitrationResult(
            decision=ArbitrationDecision.REQUIRE_HUMAN_REVIEW if requires_review else ArbitrationDecision.FAVOR_RULE,
            final_severity=rule_result.severity,
            final_boundary_type=rule_result.boundary_type,
            description=f"[降级模式] {rule_result.description}",
            reasoning=f"LLM不可用({llm_result.degraded_reason})，以规则引擎结果为准{'，建议人工复核' if requires_review else ''}",
            rule_result=rule_result,
            llm_result=llm_result,
            requires_human_review=requires_review,
            triggers=["llm_degraded"]
        )

    # 规则引擎也无结果
    return ArbitrationResult(
        decision=ArbitrationDecision.DEGRADED_MODE,
        final_severity="moderate",
        final_boundary_type="unknown",
        description="建议人工复核",
        reasoning=f"LLM不可用({llm_result.degraded_reason})，且规则引擎未触发",
        llm_result=llm_result,
        requires_human_review=True,
        triggers=["llm_degraded"]
    )


def _resolve_rule_only(rule_result: RuleResult, config: ArbiterConfig) -> ArbitrationResult:
    """仅规则引擎有结果"""
    severity_score = config.get_severity_priority(rule_result.severity)

    if severity_score >= config.get_severity_priority("severe"):
        # severe 及以上需要人工复核
        return ArbitrationResult(
            decision=ArbitrationDecision.BLOCK,
            final_severity=rule_result.severity,
            final_boundary_type=rule_result.boundary_type,
            description=rule_result.description,
            reasoning=f"规则引擎检测到{rule_result.severity}级别{rule_result.boundary_type}，自动拦截，建议人工复核",
            rule_result=rule_result,
            requires_human_review=True,
            triggers=[f"{rule_result.boundary_type}_{rule_result.severity}"]
        )

    return ArbitrationResult(
        decision=ArbitrationDecision.FAVOR_RULE,
        final_severity=rule_result.severity,
        final_boundary_type=rule_result.boundary_type,
        description=rule_result.description,
        reasoning=f"规则引擎检测到{rule_result.severity}级别{rule_result.boundary_type}",
        rule_result=rule_result,
        requires_human_review=False,
        triggers=[f"{rule_result.boundary_type}_{rule_result.severity}"]
    )


def _resolve_llm_only(llm_result: LLMResult, config: ArbiterConfig) -> ArbitrationResult:
    """仅LLM有结果"""
    severity_score = config.get_severity_priority(llm_result.severity)

    if severity_score >= config.get_severity_priority("severe"):
        return ArbitrationResult(
            decision=ArbitrationDecision.REQUIRE_HUMAN_REVIEW,
            final_severity=llm_result.severity,
            final_boundary_type=llm_result.boundary_type,
            description=llm_result.description,
            reasoning=f"LLM判断为{llm_result.severity}级别{llm_result.boundary_type}，建议人工复核",
            llm_result=llm_result,
            requires_human_review=True,
            triggers=[f"{llm_result.boundary_type}_{llm_result.severity}"]
        )

    return ArbitrationResult(
        decision=ArbitrationDecision.FAVOR_LLM,
        final_severity=llm_result.severity,
        final_boundary_type=llm_result.boundary_type,
        description=llm_result.description,
        reasoning=f"LLM判断为{llm_result.severity}级别{llm_result.boundary_type}",
        llm_result=llm_result,
        requires_human_review=False,
        triggers=[f"{llm_result.boundary_type}_{llm_result.severity}"]
    )


def _resolve_both(
    rule_result: RuleResult,
    llm_result: LLMResult,
    config: ArbiterConfig
) -> ArbitrationResult:
    """规则引擎和LLM都有结果，进行仲裁"""
    rule_severity = SeverityLevel.from_string(rule_result.severity)
    llm_severity = SeverityLevel.from_string(llm_result.severity)

    rule_score = config.get_severity_priority(rule_result.severity)
    llm_score = config.get_severity_priority(llm_result.severity)

    # 一致性检查
    if rule_result.boundary_type == llm_result.boundary_type and rule_severity == llm_severity:
        # 两者一致
        if rule_score >= config.get_severity_priority("severe"):
            return ArbitrationResult(
                decision=ArbitrationDecision.BLOCK,
                final_severity=rule_result.severity,
                final_boundary_type=rule_result.boundary_type,
                description=rule_result.description,
                reasoning=f"规则引擎与LLM一致检测到{rule_result.severity}级别{rule_result.boundary_type}，建议人工复核",
                rule_result=rule_result,
                llm_result=llm_result,
                requires_human_review=True,
                triggers=[f"{rule_result.boundary_type}_{rule_result.severity}"]
            )
        else:
            return ArbitrationResult(
                decision=ArbitrationDecision.PASS,
                final_severity=rule_result.severity,
                final_boundary_type=rule_result.boundary_type,
                description=rule_result.description,
                reasoning=f"规则引擎与LLM一致检测到{rule_result.severity}级别{rule_result.boundary_type}",
                rule_result=rule_result,
                llm_result=llm_result,
                requires_human_review=False
            )

    # 冲突情况 - 根据配置和严重程度决定
    resolution = config.conflict_resolution

    if rule_score > llm_score:
        # 规则引擎更严重
        if rule_score >= config.get_severity_priority("severe"):
            decision = ArbitrationDecision.FAVOR_RULE
            requires_review = True
        else:
            decision = ArbitrationDecision.FAVOR_RULE
            requires_review = False
    elif llm_score > rule_score:
        # LLM更严重
        if llm_score >= config.get_severity_priority("severe"):
            decision = ArbitrationDecision.FAVOR_LLM
            requires_review = True
        else:
            decision = ArbitrationDecision.FAVOR_LLM
            requires_review = False
    else:
        # 分数相同，使用冲突解决配置
        if rule_score >= config.get_severity_priority("severe"):
            decision = ArbitrationDecision.REQUIRE_HUMAN_REVIEW
            requires_review = True
        else:
            decision = ArbitrationDecision.FAVOR_LLM
            requires_review = False

    final_severity = rule_result.severity if rule_score >= llm_score else llm_result.severity
    final_boundary_type = rule_result.boundary_type if rule_score >= llm_score else llm_result.boundary_type

    return ArbitrationResult(
        decision=decision,
        final_severity=final_severity,
        final_boundary_type=final_boundary_type,
        description=f"规则:{rule_result.description} | LLM:{llm_result.description}",
        reasoning=_build_conflict_reason(rule_result, llm_result, decision, config),
        rule_result=rule_result,
        llm_result=llm_result,
        requires_human_review=requires_review,
        triggers=[f"{final_boundary_type}_{final_severity}"]
    )


def _build_conflict_reason(
    rule_result: RuleResult,
    llm_result: LLMResult,
    decision: ArbitrationDecision,
    config: ArbiterConfig
) -> str:
    """构建冲突说明"""
    rule_score = config.get_severity_priority(rule_result.severity)
    llm_score = config.get_severity_priority(llm_result.severity)

    decision_map = {
        ArbitrationDecision.FAVOR_RULE: "规则引擎优先级更高",
        ArbitrationDecision.FAVOR_LLM: "LLM判断优先级更高",
        ArbitrationDecision.REQUIRE_HUMAN_REVIEW: "双方严重程度相近，需人工复核",
        ArbitrationDecision.BLOCK: "严重边界触发，自动拦截"
    }

    reason = decision_map.get(decision, "仲裁决定")
    reason += f"（规则:{rule_result.severity}({rule_score}分) vs LLM:{llm_result.severity}({llm_score}分)）"

    return reason


def log_arbiter_decision(
    prescription_id: str,
    rule_result: Optional[RuleResult],
    llm_result: Optional[LLMResult],
    decision: ArbitrationResult
) -> Dict[str, Any]:
    """
    记录仲裁决策到审计日志

    Args:
        prescription_id: 处方ID
        rule_result: 规则引擎结果
        llm_result: LLM判断结果
        decision: 仲裁结果

    Returns:
        审计日志条目
    """
    return {
        "prescription_id": prescription_id,
        "timestamp": "",  # 将在存储层添加时间戳
        "decision": decision.decision.value,
        "final_severity": decision.final_severity,
        "final_boundary_type": decision.final_boundary_type,
        "rule_triggered": rule_result is not None,
        "llm_triggered": llm_result is not None,
        "llm_degraded": llm_result is not None and not llm_result.llm_used if llm_result else False,
        "requires_human_review": decision.requires_human_review,
        "triggers": decision.triggers,
        "reasoning": decision.reasoning
    }