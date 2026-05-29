"""
Indication Engine - 适应症白名单引擎
检查处方药品是否符合适应症要求
"""

from typing import List, Dict, Any, Optional, Tuple
from dataclasses import dataclass
from enum import Enum
import re


class IndicationMatchType(Enum):
    """适应症匹配类型"""
    EXACT = "exact"
    FUZZY = "fuzzy"


@dataclass
class IndicationViolation:
    """适应症违规记录"""
    rule_id: str
    drug_code: str
    drug_name: str
    diagnosis_text: str
    matched_indications: List[str]
    required_indications: List[str]
    missing_indications: List[str]
    clinical_action: str


@dataclass
class IndicationCheckResult:
    """适应症检查结果"""
    drug_code: str
    diagnosis_text: str
    is_compliant: bool
    violations: List[IndicationViolation]
    matched_indications: List[str]
    required_indications: List[str]
    degraded: bool = False
    degradation_reason: Optional[str] = None


@dataclass
class BatchExecuteResult:
    """批量执行结果"""
    total_prescriptions: int
    compliant_count: int
    violation_count: int
    results: List[Dict[str, Any]]


class IndicationRuleEngine:
    """适应症白名单引擎"""

    def __init__(self, indication_rules: List[Dict[str, Any]]):
        """
        初始化适应症白名单引擎

        Args:
            indication_rules: 适应症规则列表，从边界配置加载
        """
        self._rules = indication_rules
        self._drug_rule_index: Dict[str, List[Dict[str, Any]]] = {}
        self._build_index()

    def _build_index(self) -> None:
        """构建药品规则索引"""
        for rule in self._rules:
            drug_code = rule.get('drug_code', '')
            if drug_code:
                if drug_code not in self._drug_rule_index:
                    self._drug_rule_index[drug_code] = []
                self._drug_rule_index[drug_code].append(rule)

    def _fuzzy_match(self, text: str, pattern: str) -> bool:
        """
        模糊匹配：检查文本中是否包含模式（忽略大小写、标点）

        Args:
            text: 待匹配文本
            pattern: 匹配模式

        Returns:
            是否匹配成功
        """
        text_lower = text.lower().replace(' ', '').replace('　', '')
        pattern_lower = pattern.lower().replace(' ', '').replace('　', '')
        return pattern_lower in text_lower

    def _exact_match(self, text: str, pattern: str) -> bool:
        """
        精确匹配：文本与模式完全一致（或完整包含于诊断文本）

        Args:
            text: 待匹配文本
            pattern: 匹配模式

        Returns:
            是否匹配成功
        """
        return pattern in text

    def _match_indication(self, diagnosis_text: str, rule: Dict[str, Any]) -> Tuple[bool, List[str], List[str]]:
        """
        检查诊断文本是否匹配适应症规则

        Args:
            diagnosis_text: 诊断文本
            rule: 适应症规则

        Returns:
            (是否合规, 匹配的适应症列表, 缺失的适应症列表)
        """
        indications = rule.get('indications', [])
        if not indications:
            return True, [], []

        required_tests = rule.get('required_tests', [])

        matched: List[str] = []
        missing: List[str] = []

        for indication in indications:
            pattern = indication.get('diagnosis_pattern', '')
            match_type_str = indication.get('match_type', 'fuzzy')

            try:
                match_type = IndicationMatchType(match_type_str.lower())
            except ValueError:
                match_type = IndicationMatchType.FUZZY

            matched_flag = False
            if match_type == IndicationMatchType.EXACT:
                matched_flag = self._exact_match(diagnosis_text, pattern)
            else:
                matched_flag = self._fuzzy_match(diagnosis_text, pattern)

            if matched_flag:
                matched.append(pattern)
            else:
                missing.append(pattern)

        # 如果没有配置indications或配置为空，认为合规
        if not indications:
            return True, [], []

        return len(missing) == 0, matched, missing

    def check_indication(self, diagnosis_text: str, drug_code: str) -> IndicationCheckResult:
        """
        检查诊断文本是否符合药品适应症

        Args:
            diagnosis_text: 诊断文本
            drug_code: 药品编码

        Returns:
            IndicationCheckResult: 适应症检查结果
        """
        rules = self._drug_rule_index.get(drug_code, [])

        if not rules:
            return IndicationCheckResult(
                drug_code=drug_code,
                diagnosis_text=diagnosis_text,
                is_compliant=True,
                violations=[],
                matched_indications=[],
                required_indications=[]
            )

        violations: List[IndicationViolation] = []
        all_matched: List[str] = []
        all_required: List[str] = []

        for rule in rules:
            is_compliant, matched, missing = self._match_indication(diagnosis_text, rule)

            all_matched.extend(matched)
            all_required.extend([ind.get('diagnosis_pattern', '') for ind in rule.get('indications', [])])

            if not is_compliant:
                violation = IndicationViolation(
                    rule_id=rule.get('id', ''),
                    drug_code=drug_code,
                    drug_name=rule.get('drug_name', ''),
                    diagnosis_text=diagnosis_text,
                    matched_indications=matched,
                    required_indications=[ind.get('diagnosis_pattern', '') for ind in rule.get('indications', [])],
                    missing_indications=missing,
                    clinical_action=rule.get('clinical_action', '')
                )
                violations.append(violation)

        return IndicationCheckResult(
            drug_code=drug_code,
            diagnosis_text=diagnosis_text,
            is_compliant=len(violations) == 0,
            violations=violations,
            matched_indications=list(set(all_matched)),
            required_indications=list(set(all_required))
        )

    def get_rules_for_drug(self, drug_code: str) -> List[Dict[str, Any]]:
        """获取某药品的全部适应症规则"""
        return self._drug_rule_index.get(drug_code, [])

    def execute_batch(self, prescription_list: List[Dict[str, Any]]) -> BatchExecuteResult:
        """
        批量执行所有规则引擎（供沙箱回放引擎调用）

        Args:
            prescription_list: 处方列表，每项包含 diagnosis_text, drug_code 等

        Returns:
            BatchExecuteResult: 批量执行结果
        """
        results: List[Dict[str, Any]] = []
        compliant_count = 0
        violation_count = 0

        for prescription in prescription_list:
            diagnosis_text = prescription.get('diagnosis_text', '')
            drug_code = prescription.get('drug_code', '')

            result = self.check_indication(diagnosis_text, drug_code)
            result_dict = self.to_summary_dict(result)

            results.append({
                'prescription_id': prescription.get('prescription_id', ''),
                'drug_code': drug_code,
                'diagnosis_text': diagnosis_text,
                'is_compliant': result.is_compliant,
                'result': result_dict
            })

            if result.is_compliant:
                compliant_count += 1
            else:
                violation_count += 1

        return BatchExecuteResult(
            total_prescriptions=len(prescription_list),
            compliant_count=compliant_count,
            violation_count=violation_count,
            results=results
        )

    def to_summary_dict(self, result: IndicationCheckResult) -> Dict[str, Any]:
        """将检查结果转换为摘要字典"""
        if result.degraded:
            return {
                'status': 'degraded',
                'reason': result.degradation_reason,
                'degraded': True
            }

        return {
            'status': 'normal',
            'drug_code': result.drug_code,
            'diagnosis_text': result.diagnosis_text,
            'is_compliant': result.is_compliant,
            'violation_count': len(result.violations),
            'matched_indications': result.matched_indications,
            'required_indications': result.required_indications,
            'violations': [
                {
                    'rule_id': v.rule_id,
                    'drug_name': v.drug_name,
                    'matched_indications': v.matched_indications,
                    'missing_indications': v.missing_indications,
                    'clinical_action': v.clinical_action
                }
                for v in result.violations
            ],
            'degraded': result.degraded
        }