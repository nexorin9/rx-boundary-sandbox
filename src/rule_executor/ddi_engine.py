"""
DDI Engine - 药物相互作用禁忌引擎
执行 DDI 规则，检查药品组合是否存在相互作用
"""

from typing import List, Dict, Any, Optional
from dataclasses import dataclass
from enum import Enum


class DDISeverity(Enum):
    """DDI 严重程度分级"""
    MILD = "mild"
    MODERATE = "moderate"
    SEVERE = "severe"
    CRITICAL = "critical"


@dataclass
class DDIViolation:
    """DDI 违规记录"""
    rule_id: str
    drug_pair: List[str]
    severity: str
    description: str
    mechanism: str
    clinical_action: str
    references: List[str]


@dataclass
class DDICheckResult:
    """DDI 检查结果"""
    has_interaction: bool
    violations: List[DDIViolation]
    unknown_drugs: List[str]
    degraded: bool = False
    degradation_reason: Optional[str] = None


class DDIRuleEngine:
    """药物相互作用禁忌引擎"""

    def __init__(self, ddi_rules: List[Dict[str, Any]]):
        """
        初始化 DDI 规则引擎

        Args:
            ddi_rules: DDI 规则列表，从边界配置加载
        """
        self._rules = ddi_rules
        self._drug_pair_index: Dict[str, List[Dict[str, Any]]] = {}
        self._build_index()

    def _build_index(self) -> None:
        """构建药品对索引，加速查询"""
        for rule in self._rules:
            drug_pair = rule.get('drug_pair', [])
            if len(drug_pair) == 2:
                # 建立双向索引
                key1 = self._make_key(drug_pair[0], drug_pair[1])
                key2 = self._make_key(drug_pair[1], drug_pair[0])
                self._drug_pair_index[key1] = self._drug_pair_index.get(key1, [])
                self._drug_pair_index[key1].append(rule)
                if key1 != key2:
                    self._drug_pair_index[key2] = self._drug_pair_index.get(key2, [])
                    self._drug_pair_index[key2].append(rule)

    def _make_key(self, drug1: str, drug2: str) -> str:
        """生成药品对键"""
        return f"{drug1}|{drug2}"

    def check_ddi(self, drugs: List[str]) -> DDICheckResult:
        """
        检查药品列表是否存在 DDI 冲突

        Args:
            drugs: 药品编码列表

        Returns:
            DDICheckResult: 包含违规列表和未知药品
        """
        violations: List[DDIViolation] = []
        unknown_drugs: List[str] = []
        all_drug_codes = set(drugs)

        # 检查所有药品对
        for i, drug1 in enumerate(drugs):
            for drug2 in drugs[i + 1:]:
                key = self._make_key(drug1, drug2)
                matched_rules = self._drug_pair_index.get(key, [])

                for rule in matched_rules:
                    # 检查药品对是否匹配（考虑双向）
                    rule_pair = rule.get('drug_pair', [])
                    if (drug1 in rule_pair and drug2 in rule_pair and
                        (drug1, drug2) != (rule_pair[0], rule_pair[1]) if len(rule_pair) == 2 else True):
                        pass

                    # 标准化检查
                    if self._check_drug_pair_match(drug1, drug2, rule):
                        violation = DDIViolation(
                            rule_id=rule.get('id', ''),
                            drug_pair=[drug1, drug2],
                            severity=rule.get('severity', 'moderate'),
                            description=rule.get('description', ''),
                            mechanism=rule.get('mechanism', ''),
                            clinical_action=rule.get('clinical_action', ''),
                            references=rule.get('references', [])
                        )
                        violations.append(violation)

        return DDICheckResult(
            has_interaction=len(violations) > 0,
            violations=violations,
            unknown_drugs=unknown_drugs,
            degraded=False
        )

    def _check_drug_pair_match(self, drug1: str, drug2: str, rule: Dict[str, Any]) -> bool:
        """检查药品对是否匹配规则"""
        drug_pair = rule.get('drug_pair', [])
        if len(drug_pair) != 2:
            return False

        # 双向匹配
        return ((drug1 == drug_pair[0] and drug2 == drug_pair[1]) or
                (drug1 == drug_pair[1] and drug2 == drug_pair[0]))

    def get_severity_level(self, severity_str: str) -> DDISeverity:
        """获取严重程度枚举"""
        try:
            return DDISeverity(severity_str.lower())
        except ValueError:
            return DDISeverity.MODERATE

    def get_severity_score(self, severity_str: str) -> int:
        """获取严重程度分数（用于排序）"""
        score_map = {
            'mild': 1,
            'moderate': 2,
            'severe': 3,
            'critical': 4
        }
        return score_map.get(severity_str.lower(), 2)

    def filter_by_severity(self, violations: List[DDIViolation],
                          min_severity: str = 'mild') -> List[DDIViolation]:
        """按最低严重程度过滤违规"""
        min_score = self.get_severity_score(min_severity)
        return [
            v for v in violations
            if self.get_severity_score(v.severity) >= min_score
        ]

    def to_summary_dict(self, result: DDICheckResult) -> Dict[str, Any]:
        """将检查结果转换为摘要字典"""
        if result.degraded:
            return {
                'status': 'degraded',
                'reason': result.degradation_reason,
                'degraded': True
            }

        severity_counts = {
            'mild': 0,
            'moderate': 0,
            'severe': 0,
            'critical': 0
        }

        for v in result.violations:
            severity_counts[v.severity] = severity_counts.get(v.severity, 0) + 1

        return {
            'status': 'normal',
            'has_interaction': result.has_interaction,
            'violation_count': len(result.violations),
            'severity_counts': severity_counts,
            'violations': [
                {
                    'rule_id': v.rule_id,
                    'drug_pair': v.drug_pair,
                    'severity': v.severity,
                    'description': v.description,
                    'clinical_action': v.clinical_action
                }
                for v in result.violations
            ],
            'unknown_drugs': result.unknown_drugs,
            'degraded': result.degraded
        }


def check_ddi(drugs: List[str], ddi_rules: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    便捷函数：检查药品列表的 DDI 冲突

    Args:
        drugs: 药品编码列表
        ddi_rules: DDI 规则列表

    Returns:
        包含检查结果的字典
    """
    engine = DDIRuleEngine(ddi_rules)
    result = engine.check_ddi(drugs)
    return engine.to_summary_dict(result)