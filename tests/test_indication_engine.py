"""
Unit tests for IndicationRuleEngine
"""

import pytest
from src.rule_executor.indication_engine import (
    IndicationRuleEngine,
    IndicationCheckResult,
    IndicationViolation,
    IndicationMatchType,
    BatchExecuteResult
)


@pytest.fixture
def sample_indication_rules():
    """Sample indication rules for testing"""
    return [
        {
            'id': 'IND-001',
            'drug_code': 'DRUG-A',
            'drug_name': '某靶向药',
            'indications': [
                {'diagnosis_pattern': '非小细胞肺癌', 'match_type': 'fuzzy'},
                {'diagnosis_pattern': 'EGFR突变阳性', 'match_type': 'exact'}
            ],
            'required_tests': [
                {'test': 'EGFR基因检测', 'result_pattern': '突变阳性'}
            ],
            'clinical_action': '无相应适应症时禁止使用'
        },
        {
            'id': 'IND-002',
            'drug_code': 'DRUG-B',
            'drug_name': '某免疫检查点抑制剂',
            'indications': [
                {'diagnosis_pattern': '黑色素瘤', 'match_type': 'exact'},
                {'diagnosis_pattern': '实体瘤', 'match_type': 'fuzzy'}
            ],
            'required_tests': [
                {'test': 'PD-L1表达检测', 'result_pattern': '阳性'}
            ],
            'clinical_action': '无相应适应症或生物标志物时建议人工复核'
        },
        {
            'id': 'IND-003',
            'drug_code': 'DRUG-C',
            'drug_name': '某抗生素',
            'indications': [],  # Empty indications = always compliant
            'clinical_action': '按说明书使用'
        }
    ]


class TestIndicationRuleEngine:
    """Tests for IndicationRuleEngine"""

    def test_init(self, sample_indication_rules):
        """Test engine initialization"""
        engine = IndicationRuleEngine(sample_indication_rules)
        assert engine._rules == sample_indication_rules
        assert 'DRUG-A' in engine._drug_rule_index
        assert 'DRUG-B' in engine._drug_rule_index
        assert 'DRUG-C' in engine._drug_rule_index

    def test_fuzzy_match(self, sample_indication_rules):
        """Test fuzzy matching"""
        engine = IndicationRuleEngine(sample_indication_rules)

        assert engine._fuzzy_match('患者诊断为非小细胞肺癌', '非小细胞肺癌') is True
        assert engine._fuzzy_match('患者诊断为非小细胞肺癌', '非小细胞肺癌') is True
        assert engine._fuzzy_match('患者诊断为乳腺癌', '非小细胞肺癌') is False

    def test_exact_match(self, sample_indication_rules):
        """Test exact matching"""
        engine = IndicationRuleEngine(sample_indication_rules)

        assert engine._exact_match('EGFR突变阳性', 'EGFR突变阳性') is True
        assert engine._exact_match('EGFR突变阳性', 'EGFR突变') is True

    def test_check_indication_compliant(self, sample_indication_rules):
        """Test compliant indication check"""
        engine = IndicationRuleEngine(sample_indication_rules)

        result = engine.check_indication('非小细胞肺癌伴EGFR突变阳性', 'DRUG-A')
        assert result.is_compliant is True
        assert len(result.violations) == 0

    def test_check_indication_not_compliant(self, sample_indication_rules):
        """Test non-compliant indication check"""
        engine = IndicationRuleEngine(sample_indication_rules)

        result = engine.check_indication('乳腺癌', 'DRUG-A')
        assert result.is_compliant is False
        assert len(result.violations) > 0

    def test_check_indication_no_rules(self, sample_indication_rules):
        """Test check when no rules for drug"""
        engine = IndicationRuleEngine(sample_indication_rules)

        result = engine.check_indication('肺癌', 'UNKNOWN-DRUG')
        assert result.is_compliant is True  # No rules = compliant

    def test_check_indication_empty_rules(self, sample_indication_rules):
        """Test check with empty indication list (always compliant)"""
        engine = IndicationRuleEngine(sample_indication_rules)

        result = engine.check_indication('任何诊断', 'DRUG-C')
        assert result.is_compliant is True

    def test_get_rules_for_drug(self, sample_indication_rules):
        """Test getting rules for specific drug"""
        engine = IndicationRuleEngine(sample_indication_rules)

        rules = engine.get_rules_for_drug('DRUG-A')
        assert len(rules) == 1
        assert rules[0]['id'] == 'IND-001'

        rules = engine.get_rules_for_drug('UNKNOWN')
        assert len(rules) == 0

    def test_execute_batch(self, sample_indication_rules):
        """Test batch execution"""
        engine = IndicationRuleEngine(sample_indication_rules)

        prescriptions = [
            {'prescription_id': 'RX-001', 'drug_code': 'DRUG-A', 'diagnosis_text': '非小细胞肺癌伴EGFR突变阳性'},
            {'prescription_id': 'RX-002', 'drug_code': 'DRUG-A', 'diagnosis_text': '乳腺癌'},
            {'prescription_id': 'RX-003', 'drug_code': 'DRUG-C', 'diagnosis_text': '任意诊断'},
        ]

        result = engine.execute_batch(prescriptions)

        assert result.total_prescriptions == 3
        assert result.compliant_count >= 1  # DRUG-C with empty indications is always compliant
        assert result.violation_count >= 1   # DRUG-A with 乳腺癌 has violation

    def test_to_summary_dict(self, sample_indication_rules):
        """Test conversion to summary dict"""
        engine = IndicationRuleEngine(sample_indication_rules)

        result = engine.check_indication('乳腺癌', 'DRUG-A')
        summary = engine.to_summary_dict(result)

        assert summary['status'] == 'normal'
        assert summary['drug_code'] == 'DRUG-A'
        assert summary['is_compliant'] is False
        assert summary['violation_count'] > 0
        assert 'matched_indications' in summary
        assert 'missing_indications' in summary or 'violations' in summary


class TestIndicationMatchType:
    """Tests for IndicationMatchType enum"""

    def test_exact_match_type(self):
        """Test EXACT match type"""
        assert IndicationMatchType.EXACT.value == 'exact'

    def test_fuzzy_match_type(self):
        """Test FUZZY match type"""
        assert IndicationMatchType.FUZZY.value == 'fuzzy'


class TestIndicationCheckResult:
    """Tests for IndicationCheckResult dataclass"""

    def test_result_creation(self):
        """Test creating IndicationCheckResult"""
        result = IndicationCheckResult(
            drug_code='DRUG-A',
            diagnosis_text='肺癌',
            is_compliant=True,
            violations=[],
            matched_indications=['肺癌'],
            required_indications=['肺癌']
        )

        assert result.drug_code == 'DRUG-A'
        assert result.is_compliant is True
        assert len(result.violations) == 0

    def test_result_with_violations(self):
        """Test result with violations"""
        violations = [
            IndicationViolation(
                rule_id='IND-001',
                drug_code='DRUG-A',
                drug_name='某靶向药',
                diagnosis_text='肺癌',
                matched_indications=[],
                required_indications=['非小细胞肺癌'],
                missing_indications=['非小细胞肺癌'],
                clinical_action='禁止使用'
            )
        ]

        result = IndicationCheckResult(
            drug_code='DRUG-A',
            diagnosis_text='肺癌',
            is_compliant=False,
            violations=violations,
            matched_indications=[],
            required_indications=['非小细胞肺癌']
        )

        assert result.is_compliant is False
        assert len(result.violations) == 1


class TestBatchExecuteResult:
    """Tests for BatchExecuteResult dataclass"""

    def test_batch_result_creation(self):
        """Test creating BatchExecuteResult"""
        result = BatchExecuteResult(
            total_prescriptions=10,
            compliant_count=7,
            violation_count=3,
            results=[]
        )

        assert result.total_prescriptions == 10
        assert result.compliant_count == 7
        assert result.violation_count == 3


if __name__ == '__main__':
    pytest.main([__file__, '-v'])