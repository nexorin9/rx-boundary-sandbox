"""
Test DDI Engine - 药物相互作用禁忌引擎测试
"""

import pytest
from src.rule_executor.ddi_engine import (
    DDIRuleEngine,
    DDICheckResult,
    DDIViolation,
    check_ddi
)


class TestDDIRuleEngine:
    """DDI 规则引擎测试类"""

    @pytest.fixture
    def sample_ddi_rules(self):
        """样例 DDI 规则"""
        return [
            {
                'id': 'DDI001',
                'drug_pair': ['DRUG_A', 'DRUG_B'],
                'severity': 'severe',
                'description': 'DRUG_A 与 DRUG_B 禁止联用',
                'mechanism': '肝脏代谢酶竞争',
                'clinical_action': '禁止联用，建议替换为 DRUG_C',
                'references': ['FDA Drug Interaction Guide 2024']
            },
            {
                'id': 'DDI002',
                'drug_pair': ['DRUG_B', 'DRUG_C'],
                'severity': 'moderate',
                'description': 'DRUG_B 与 DRUG_C 谨慎联用',
                'mechanism': '胃肠道吸收竞争',
                'clinical_action': '如需联用，间隔2小时服用',
                'references': []
            },
            {
                'id': 'DDI003',
                'drug_pair': ['DRUG_X', 'DRUG_Y'],
                'severity': 'critical',
                'description': 'DRUG_X 与 DRUG_Y 绝对禁止联用',
                'mechanism': '心律失常风险',
                'clinical_action': '绝对禁止联用，立即干预',
                'references': ['Hospital Protocol 2024']
            }
        ]

    @pytest.fixture
    def engine(self, sample_ddi_rules):
        """创建 DDI 规则引擎实例"""
        return DDIRuleEngine(sample_ddi_rules)

    def test_check_ddi_no_interaction(self, engine):
        """测试无相互作用的药品组合"""
        result = engine.check_ddi(['DRUG_A', 'DRUG_C'])
        assert result.has_interaction is False
        assert len(result.violations) == 0
        assert result.degraded is False

    def test_check_ddi_with_severe_interaction(self, engine):
        """测试存在严重相互作用的药品组合"""
        result = engine.check_ddi(['DRUG_A', 'DRUG_B'])
        assert result.has_interaction is True
        assert len(result.violations) == 1
        assert result.violations[0].rule_id == 'DDI001'
        assert result.violations[0].severity == 'severe'
        assert result.degraded is False

    def test_check_ddi_with_critical_interaction(self, engine):
        """测试存在critical相互作用的药品组合"""
        result = engine.check_ddi(['DRUG_X', 'DRUG_Y'])
        assert result.has_interaction is True
        assert len(result.violations) == 1
        assert result.violations[0].severity == 'critical'

    def test_check_ddi_multiple_interactions(self, engine):
        """测试多个相互作用"""
        result = engine.check_ddi(['DRUG_A', 'DRUG_B', 'DRUG_C'])
        assert result.has_interaction is True
        # DRUG_A-DRUG_B 有 severe，DRUG_B-DRUG_C 有 moderate
        assert len(result.violations) == 2

    def test_check_ddi_bidirectional(self, engine):
        """测试双向查找（DRUG_B-DRUG_A 与 DRUG_A-DRUG_B）"""
        result1 = engine.check_ddi(['DRUG_A', 'DRUG_B'])
        result2 = engine.check_ddi(['DRUG_B', 'DRUG_A'])
        assert result1.has_interaction == result2.has_interaction
        assert len(result1.violations) == len(result2.violations)

    def test_check_ddi_same_drug(self, engine):
        """测试单个药品（无配对）"""
        result = engine.check_ddi(['DRUG_A'])
        assert result.has_interaction is False
        assert len(result.violations) == 0

    def test_check_ddi_empty_list(self, engine):
        """测试空药品列表"""
        result = engine.check_ddi([])
        assert result.has_interaction is False
        assert len(result.violations) == 0

    def test_check_ddi_not_in_rules(self, engine):
        """测试不在规则中的药品"""
        result = engine.check_ddi(['DRUG_A', 'DRUG_Z'])  # DRUG_Z 不在规则中
        assert result.has_interaction is False
        assert len(result.violations) == 0

    def test_get_severity_score(self, engine):
        """测试严重程度分数"""
        assert engine.get_severity_score('mild') == 1
        assert engine.get_severity_score('moderate') == 2
        assert engine.get_severity_score('severe') == 3
        assert engine.get_severity_score('critical') == 4
        assert engine.get_severity_score('unknown') == 2  # 默认 moderate

    def test_filter_by_severity(self, engine):
        """测试按严重程度过滤"""
        result = engine.check_ddi(['DRUG_A', 'DRUG_B', 'DRUG_C'])
        filtered = engine.filter_by_severity(result.violations, min_severity='severe')
        assert len(filtered) == 1
        assert filtered[0].severity == 'severe'

    def test_to_summary_dict(self, engine):
        """测试结果转换为摘要字典"""
        result = engine.check_ddi(['DRUG_A', 'DRUG_B'])
        summary = engine.to_summary_dict(result)
        assert summary['has_interaction'] is True
        assert summary['violation_count'] == 1
        assert 'mild' in summary['severity_counts']
        assert 'severe' in summary['severity_counts']
        assert summary.get('degraded', False) is False

    def test_to_summary_dict_degraded(self):
        """测试降级状态的摘要字典"""
        result = DDICheckResult(
            has_interaction=False,
            violations=[],
            unknown_drugs=[],
            degraded=True,
            degradation_reason='LLM gateway unavailable'
        )
        engine = DDIRuleEngine([])
        summary = engine.to_summary_dict(result)
        assert summary['degraded'] is True
        assert summary['status'] == 'degraded'
        assert summary['reason'] == 'LLM gateway unavailable'

    def test_check_ddi_function(self, sample_ddi_rules):
        """测试便捷函数 check_ddi"""
        result = check_ddi(['DRUG_A', 'DRUG_B'], sample_ddi_rules)
        assert result['has_interaction'] is True
        assert result['violation_count'] == 1

    def test_severity_ordering(self, engine):
        """测试按严重程度过滤（不保证排序，仅保证过滤后包含符合条件的项）"""
        critical_v = DDIViolation('r1', ['X', 'Y'], 'critical', '', '', '', [])
        severe_v = DDIViolation('r2', ['X', 'Y'], 'severe', '', '', '', [])
        moderate_v = DDIViolation('r3', ['X', 'Y'], 'moderate', '', '', '', [])
        mild_v = DDIViolation('r4', ['X', 'Y'], 'mild', '', '', '', [])

        violations = [moderate_v, critical_v, mild_v, severe_v]
        filtered = engine.filter_by_severity(violations, min_severity='moderate')
        assert len(filtered) == 3  # 排除 mild
        # 验证过滤后只包含 >= moderate 的项
        for v in filtered:
            assert engine.get_severity_score(v.severity) >= engine.get_severity_score('moderate')


class TestDDICheckResult:
    """DDI 检查结果测试类"""

    def test_ddiviolation_dataclass(self):
        """测试 DDIViolation 数据类"""
        v = DDIViolation(
            rule_id='TEST001',
            drug_pair=['DRUG_1', 'DRUG_2'],
            severity='severe',
            description='Test interaction',
            mechanism='Test mechanism',
            clinical_action='Test action',
            references=['Ref1', 'Ref2']
        )
        assert v.rule_id == 'TEST001'
        assert v.drug_pair == ['DRUG_1', 'DRUG_2']
        assert v.severity == 'severe'

    def test_ddicheckresult_dataclass(self):
        """测试 DDICheckResult 数据类"""
        result = DDICheckResult(
            has_interaction=True,
            violations=[],
            unknown_drugs=['UNKNOWN_DRUG'],
            degraded=False
        )
        assert result.has_interaction is True
        assert result.unknown_drugs == ['UNKNOWN_DRUG']
        assert result.degraded is False


if __name__ == '__main__':
    pytest.main([__file__, '-v'])