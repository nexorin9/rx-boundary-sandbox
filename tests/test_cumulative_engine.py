"""
累计用量引擎单元测试
"""

import pytest
from datetime import datetime, timedelta
from src.rule_executor.cumulative_engine import (
    CumulativeRuleEngine,
    CumulativePeriod,
    CumulativeViolation,
    CumulativeCheckResult,
    check_cumulative
)


@pytest.fixture
def sample_cumulative_rules():
    """累计用量规则样例"""
    return [
        {
            'id': 'CUM001',
            'drug_code': 'DRUG_A',
            'period': 7,
            'threshold': 1000,
            'threshold_type': 'absolute',
            'clinical_action': '超过7日累计用量上限，请人工复核'
        },
        {
            'id': 'CUM002',
            'drug_code': 'DRUG_A',
            'period': 30,
            'threshold': 3000,
            'threshold_type': 'absolute',
            'clinical_action': '超过30日累计用量上限，请人工复核'
        },
        {
            'id': 'CUM003',
            'drug_code': 'DRUG_B',
            'period': 30,
            'threshold': 2000,
            'threshold_type': 'absolute',
            'clinical_action': '超过30日累计用量上限，请人工复核'
        },
        {
            'id': 'CUM004',
            'drug_code': 'DRUG_C',
            'period': 7,
            'threshold': 150,
            'threshold_type': 'relative',
            'baseline': 100,
            'clinical_action': '超过相对阈值，请人工复核'
        }
    ]


@pytest.fixture
def sample_history():
    """历史处方样例"""
    now = datetime.now()
    return [
        {
            'patient_id': 'PATIENT_001',
            'drug_code': 'DRUG_A',
            'dosage': 200,
            'prescription_date': (now - timedelta(days=3)).isoformat()
        },
        {
            'patient_id': 'PATIENT_001',
            'drug_code': 'DRUG_A',
            'dosage': 300,
            'prescription_date': (now - timedelta(days=1)).isoformat()
        },
        {
            'patient_id': 'PATIENT_001',
            'drug_code': 'DRUG_B',
            'dosage': 100,
            'prescription_date': (now - timedelta(days=5)).isoformat()
        }
    ]


class TestCumulativeRuleEngine:
    """累计用量引擎测试"""

    def test_init(self, sample_cumulative_rules):
        """测试初始化"""
        engine = CumulativeRuleEngine(sample_cumulative_rules)
        assert engine is not None
        assert len(engine._drug_rule_index) == 3  # DRUG_A, DRUG_B, DRUG_C

    def test_init_empty_rules(self):
        """测试空规则列表初始化"""
        engine = CumulativeRuleEngine([])
        assert engine is not None
        assert len(engine._drug_rule_index) == 0

    def test_check_cumulative_no_exceed(self, sample_cumulative_rules, sample_history):
        """测试累计用量未超限"""
        engine = CumulativeRuleEngine(sample_cumulative_rules)
        # 历史累计500(200+300) + 当前100 = 600，7日阈值1000，未超限
        result = engine.check_cumulative(
            patient_id='PATIENT_001',
            drug_code='DRUG_A',
            current_dosage=100,
            history=sample_history
        )

        assert result is not None
        assert result.patient_id == 'PATIENT_001'
        assert result.drug_code == 'DRUG_A'
        # 600 < 1000，未超限
        assert result.has_exceeded == False

    def test_check_cumulative_exceed(self, sample_cumulative_rules, sample_history):
        """测试累计用量超限"""
        engine = CumulativeRuleEngine(sample_cumulative_rules)
        # 当前处方500 + 历史600 = 1100 > 7日阈值1000，应触发
        result = engine.check_cumulative(
            patient_id='PATIENT_001',
            drug_code='DRUG_A',
            current_dosage=500,
            history=sample_history
        )

        assert result is not None
        assert result.has_exceeded == True
        assert len(result.violations) > 0

    def test_check_cumulative_no_rules(self, sample_cumulative_rules, sample_history):
        """测试无对应规则时"""
        engine = CumulativeRuleEngine(sample_cumulative_rules)
        result = engine.check_cumulative(
            patient_id='PATIENT_001',
            drug_code='DRUG_UNKNOWN',
            current_dosage=100,
            history=sample_history
        )

        assert result is not None
        assert result.has_exceeded == False
        assert len(result.violations) == 0

    def test_check_cumulative_relative_threshold(self, sample_cumulative_rules, sample_history):
        """测试相对阈值计算"""
        engine = CumulativeRuleEngine(sample_cumulative_rules)
        # DRUG_C: baseline=100, threshold=150%, 即阈值=150
        result = engine.check_cumulative(
            patient_id='PATIENT_001',
            drug_code='DRUG_C',
            current_dosage=120,
            history=[]
        )

        assert result is not None
        assert result.threshold_type == 'relative'

    def test_check_cumulative_empty_history(self, sample_cumulative_rules):
        """测试空历史记录"""
        engine = CumulativeRuleEngine(sample_cumulative_rules)
        result = engine.check_cumulative(
            patient_id='PATIENT_001',
            drug_code='DRUG_A',
            current_dosage=500,
            history=[]
        )

        assert result is not None
        assert result.total_amount == 500
        assert result.prescription_count == 1

    def test_parse_period_days(self, sample_cumulative_rules):
        """测试周期解析"""
        engine = CumulativeRuleEngine(sample_cumulative_rules)

        assert engine._parse_period_days(7) == 7
        assert engine._parse_period_days('30') == 30
        assert engine._parse_period_days('7d') == 7
        assert engine._parse_period_days('7days') == 7
        assert engine._parse_period_days('30days') == 30
        assert engine._parse_period_days('invalid') == 30  # 默认值

    def test_get_rules_for_drug(self, sample_cumulative_rules):
        """测试获取药品规则"""
        engine = CumulativeRuleEngine(sample_cumulative_rules)
        rules_a = engine.get_rules_for_drug('DRUG_A')
        rules_b = engine.get_rules_for_drug('DRUG_B')
        rules_unknown = engine.get_rules_for_drug('DRUG_UNKNOWN')

        assert len(rules_a) == 2  # 7天和30天
        assert len(rules_b) == 1
        assert len(rules_unknown) == 0

    def test_to_summary_dict(self, sample_cumulative_rules, sample_history):
        """测试结果摘要转换"""
        engine = CumulativeRuleEngine(sample_cumulative_rules)
        result = engine.check_cumulative(
            patient_id='PATIENT_001',
            drug_code='DRUG_A',
            current_dosage=500,
            history=sample_history
        )

        summary = engine.to_summary_dict(result)
        assert 'status' in summary
        assert 'patient_id' in summary
        assert 'drug_code' in summary
        assert 'has_exceeded' in summary


class TestCheckCumulativeFunction:
    """便捷函数测试"""

    def test_check_cumulative_function(self, sample_cumulative_rules, sample_history):
        """测试便捷函数"""
        result = check_cumulative(
            patient_id='PATIENT_001',
            drug_code='DRUG_A',
            current_dosage=100,
            history=sample_history,
            cumulative_rules=sample_cumulative_rules
        )

        assert result is not None
        assert 'status' in result
        assert result['patient_id'] == 'PATIENT_001'
        assert result['drug_code'] == 'DRUG_A'


if __name__ == '__main__':
    pytest.main([__file__, '-v'])