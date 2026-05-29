"""
Cumulative Engine - 累计用量规则引擎
跨处方核算患者一段时间内的药品累计用量
"""

from typing import List, Dict, Any, Optional
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import Enum


class CumulativePeriod(Enum):
    """累计周期"""
    DAYS_7 = 7
    DAYS_30 = 30
    DAYS_90 = 90


@dataclass
class CumulativeViolation:
    """累计用量违规记录"""
    rule_id: str
    drug_code: str
    period: int
    threshold: float
    actual_amount: float
    threshold_type: str  # absolute or relative
    start_date: str
    end_date: str
    prescription_count: int
    clinical_action: str


@dataclass
class CumulativeCheckResult:
    """累计用量检查结果"""
    patient_id: str
    drug_code: str
    period: int
    has_exceeded: bool
    violations: List[CumulativeViolation]
    total_amount: float
    threshold: float
    threshold_type: str
    start_date: Optional[str] = None
    end_date: Optional[str] = None
    prescription_count: int = 0
    degraded: bool = False
    degradation_reason: Optional[str] = None


class CumulativeRuleEngine:
    """累计用量规则引擎"""

    def __init__(self, cumulative_rules: List[Dict[str, Any]]):
        """
        初始化累计用量规则引擎

        Args:
            cumulative_rules: 累计用量规则列表，从边界配置加载
        """
        self._rules = cumulative_rules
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

    def _parse_period_days(self, period: Any) -> int:
        """解析累计周期（天）"""
        if isinstance(period, int):
            return period
        if isinstance(period, str):
            period_lower = period.lower()
            if period_lower == '7d' or period_lower == '7days':
                return 7
            elif period_lower == '30d' or period_lower == '30days':
                return 30
            elif period_lower == '90d' or period_lower == '90days':
                return 90
        try:
            return int(period)
        except (ValueError, TypeError):
            return 30  # 默认30天

    def check_cumulative(
        self,
        patient_id: str,
        drug_code: str,
        current_dosage: float,
        history: List[Dict[str, Any]]
    ) -> CumulativeCheckResult:
        """
        检查患者某药品累计用量是否超限

        Args:
            patient_id: 患者ID
            drug_code: 药品编码
            current_dosage: 当前处方用量
            history: 历史处方列表（从沙箱回放引擎获取）

        Returns:
            CumulativeCheckResult: 包含违规列表和累计用量信息
        """
        violations: List[CumulativeViolation] = []
        rules = self._drug_rule_index.get(drug_code, [])

        if not rules:
            return CumulativeCheckResult(
                patient_id=patient_id,
                drug_code=drug_code,
                period=0,
                has_exceeded=False,
                violations=[],
                total_amount=current_dosage,
                threshold=0,
                threshold_type='none'
            )

        # 按周期分组规则
        rules_by_period: Dict[int, List[Dict[str, Any]]] = {}
        for rule in rules:
            period_days = self._parse_period_days(rule.get('period', 30))
            if period_days not in rules_by_period:
                rules_by_period[period_days] = []
            rules_by_period[period_days].append(rule)

        # 计算各周期累计用量并检查
        all_relevant_prescriptions = []  # 收集所有周期相关处方用于最终计算
        for period_days, period_rules in rules_by_period.items():
            # 计算累计时间范围
            now = datetime.now()
            start_date = now - timedelta(days=period_days)

            # 过滤历史处方（同一患者、同一药品、在周期内）
            relevant_prescriptions = []
            for rx in history:
                rx_patient_id = rx.get('patient_id', '')
                rx_drug_code = rx.get('drug_code', '')
                rx_date_str = rx.get('prescription_date', '')

                if rx_patient_id != patient_id or rx_drug_code != drug_code:
                    continue

                try:
                    rx_date = datetime.fromisoformat(rx_date_str.replace('Z', '+00:00'))
                    if rx_date.replace(tzinfo=None) >= start_date:
                        relevant_prescriptions.append(rx)
                except (ValueError, AttributeError):
                    # 无法解析日期时，保守地包含该处方
                    relevant_prescriptions.append(rx)

            all_relevant_prescriptions.extend(relevant_prescriptions)

            # 计算累计用量
            cumulative_amount = current_dosage
            for rx in relevant_prescriptions:
                dosage = rx.get('dosage', 0)
                if isinstance(dosage, (int, float)):
                    cumulative_amount += dosage

            # 检查每条规则
            for rule in period_rules:
                threshold_type = rule.get('threshold_type', 'absolute')
                if threshold_type == 'absolute':
                    threshold = rule.get('threshold', float('inf'))
                else:
                    # relative: 相对于基线的百分比
                    baseline = rule.get('baseline', 0)
                    percentage = rule.get('threshold', 100)
                    threshold = baseline * (percentage / 100.0)

                if cumulative_amount >= threshold:
                    violation = CumulativeViolation(
                        rule_id=rule.get('id', ''),
                        drug_code=drug_code,
                        period=period_days,
                        threshold=threshold,
                        actual_amount=cumulative_amount,
                        threshold_type=threshold_type,
                        start_date=start_date.isoformat(),
                        end_date=now.isoformat(),
                        prescription_count=len(relevant_prescriptions) + 1,
                        clinical_action=rule.get('clinical_action', '')
                    )
                    violations.append(violation)

        # 合并违规（取最严重的）
        has_exceeded = len(violations) > 0

        # 计算总用量（用于报告）
        total_amount = current_dosage + sum(
            rx.get('dosage', 0) for rx in all_relevant_prescriptions
            if isinstance(rx.get('dosage'), (int, float))
        )

        # 取最大阈值用于报告
        max_threshold = 0
        max_threshold_type = 'absolute'
        if rules:
            first_rule = rules[0]
            max_threshold = first_rule.get('threshold', 0)
            max_threshold_type = first_rule.get('threshold_type', 'absolute')

        return CumulativeCheckResult(
            patient_id=patient_id,
            drug_code=drug_code,
            period=self._parse_period_days(rules[0].get('period', 30)) if rules else 30,
            has_exceeded=has_exceeded,
            violations=violations,
            total_amount=total_amount,
            threshold=max_threshold,
            threshold_type=max_threshold_type,
            start_date=(datetime.now() - timedelta(days=30)).isoformat(),
            end_date=datetime.now().isoformat(),
            prescription_count=len(history) + 1
        )

    def get_rules_for_drug(self, drug_code: str) -> List[Dict[str, Any]]:
        """获取某药品的全部累计用量规则"""
        return self._drug_rule_index.get(drug_code, [])

    def to_summary_dict(self, result: CumulativeCheckResult) -> Dict[str, Any]:
        """将检查结果转换为摘要字典"""
        if result.degraded:
            return {
                'status': 'degraded',
                'reason': result.degradation_reason,
                'degraded': True
            }

        return {
            'status': 'normal',
            'patient_id': result.patient_id,
            'drug_code': result.drug_code,
            'period': result.period,
            'has_exceeded': result.has_exceeded,
            'total_amount': result.total_amount,
            'threshold': result.threshold,
            'threshold_type': result.threshold_type,
            'violation_count': len(result.violations),
            'violations': [
                {
                    'rule_id': v.rule_id,
                    'period': v.period,
                    'threshold': v.threshold,
                    'actual_amount': v.actual_amount,
                    'clinical_action': v.clinical_action
                }
                for v in result.violations
            ],
            'degraded': result.degraded
        }


def check_cumulative(
    patient_id: str,
    drug_code: str,
    current_dosage: float,
    history: List[Dict[str, Any]],
    cumulative_rules: List[Dict[str, Any]]
) -> Dict[str, Any]:
    """
    便捷函数：检查患者某药品累计用量

    Args:
        patient_id: 患者ID
        drug_code: 药品编码
        current_dosage: 当前处方用量
        history: 历史处方列表
        cumulative_rules: 累计用量规则列表

    Returns:
        包含检查结果的字典
    """
    engine = CumulativeRuleEngine(cumulative_rules)
    result = engine.check_cumulative(patient_id, drug_code, current_dosage, history)
    return engine.to_summary_dict(result)