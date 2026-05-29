"""
测试边界配置查询API
验证 get_active_boundaries、get_boundary_by_drug、validate_boundary_config 函数
"""

import pytest
import tempfile
import os
from pathlib import Path

from src.boundary_engine.dsl_parser import (
    BoundaryDSLParser,
    get_active_boundaries,
    get_boundary_by_drug,
    validate_boundary_config,
    init_default_parser
)


@pytest.fixture
def parser_with_rules():
    """创建带完整规则的解析器"""
    yaml_content = """
version: "1.0"
effective_date: "2026-01-01"
description: "测试配置"

contraindications:
  - id: "CI-001"
    drug_code: "DRUG_001"
    drug_name: "测试药品A"
    severity: "critical"
    description: "过敏患者禁用"
    clinical_context:
      - condition: "过敏史"
        value: "青霉素"
        match_type: "exact"
    alternatives:
      - drug_code: "DRUG_002"
        drug_name: "替代药品"
        reason: "无交叉过敏"

  - id: "CI-002"
    drug_code: "DRUG_002"
    drug_name: "测试药品B"
    severity: "severe"
    description: "肝功能不全患者禁用"
    clinical_context: []
    alternatives: []

ddi_rules:
  - id: "DDI-001"
    drug_pair:
      - "DRUG_001"
      - "DRUG_003"
    severity: "severe"
    description: "两药相互作用"
    mechanism: "增强效果"
    clinical_action: "密切监测"
    references: []

cumulative_rules:
  - id: "CUM-001"
    drug_code: "DRUG_001"
    drug_name: "测试药品A"
    cumulative_period_days: 7
    thresholds:
      - dosage: 2000
        unit: "mg"
        severity: "severe"
        description: "7天不超过2000mg"
    clinical_action: "超阈值人工复核"

indication_rules:
  - id: "IND-001"
    drug_code: "DRUG_001"
    drug_name: "测试药品A"
    indications:
      - diagnosis_pattern: "肺癌"
        match_type: "fuzzy"
    required_tests:
      - test: "基因检测"
        result_pattern: "突变阳性"
    clinical_action: "无适应症禁用"

human_review_triggers:
  - id: "HR-001"
    trigger_type: "ddi_severe"
    description: "严重药物相互作用"
    auto_escalate: true
    urgency: "high"

arbiter_priority:
  default_mode: "safety_first"
  priority_matrix:
    severe: 80
    critical: 100
    moderate: 50
    mild: 10
    pass: 0

severity_levels:
  critical:
    score: 100
    color: "red"
    description: "严重"
    auto_block: true
  severe:
    score: 80
    color: "orange"
    description: "重度"
    auto_block: true
  moderate:
    score: 50
    color: "yellow"
    description: "中度"
    auto_block: false
  mild:
    score: 10
    color: "blue"
    description: "轻度"
    auto_block: false
"""
    with tempfile.NamedTemporaryFile(mode='w', suffix='.yaml', delete=False, encoding='utf-8') as f:
        f.write(yaml_content)
        f.flush()
        yaml_path = f.name

    parser = BoundaryDSLParser(yaml_path)
    yield parser

    os.unlink(yaml_path)


class TestGetActiveBoundaries:
    """测试 get_active_boundaries 函数"""

    def test_returns_all_boundary_types(self, parser_with_rules):
        """测试返回所有边界类型"""
        result = get_active_boundaries(parser_with_rules)

        assert 'contraindications' in result
        assert 'ddi_rules' in result
        assert 'cumulative_rules' in result
        assert 'indication_rules' in result
        assert 'version' in result
        assert 'effective_date' in result

    def test_contains_version_info(self, parser_with_rules):
        """测试包含版本信息"""
        result = get_active_boundaries(parser_with_rules)

        assert result['version'] == "1.0"
        assert result['effective_date'] == "2026-01-01"

    def test_contains_contraindication_details(self, parser_with_rules):
        """测试禁忌症详情"""
        result = get_active_boundaries(parser_with_rules)

        assert len(result['contraindications']) == 2
        ci = result['contraindications'][0]
        assert ci['id'] == "CI-001"
        assert ci['drug_code'] == "DRUG_001"
        assert ci['severity'] == "critical"
        assert ci['description'] == "过敏患者禁用"

    def test_contains_ddi_details(self, parser_with_rules):
        """测试DDI规则详情"""
        result = get_active_boundaries(parser_with_rules)

        assert len(result['ddi_rules']) == 1
        ddi = result['ddi_rules'][0]
        assert ddi['id'] == "DDI-001"
        assert "DRUG_001" in ddi['drug_pair']
        assert ddi['severity'] == "severe"

    def test_contains_cumulative_rule_details(self, parser_with_rules):
        """测试累计用量规则详情"""
        result = get_active_boundaries(parser_with_rules)

        assert len(result['cumulative_rules']) == 1
        cum = result['cumulative_rules'][0]
        assert cum['id'] == "CUM-001"
        assert cum['drug_code'] == "DRUG_001"
        assert cum['cumulative_period_days'] == 7
        assert len(cum['thresholds']) == 1

    def test_contains_indication_details(self, parser_with_rules):
        """测试适应症规则详情"""
        result = get_active_boundaries(parser_with_rules)

        assert len(result['indication_rules']) == 1
        ind = result['indication_rules'][0]
        assert ind['id'] == "IND-001"
        assert ind['drug_code'] == "DRUG_001"
        assert len(ind['indications']) == 1

    def test_without_parser_uses_default(self, parser_with_rules):
        """测试不传parser时使用默认parser"""
        init_default_parser(parser_with_rules.boundaries_yaml_path)
        result = get_active_boundaries()
        assert 'contraindications' in result


class TestGetBoundaryByDrug:
    """测试 get_boundary_by_drug 函数"""

    def test_returns_all_rule_types_for_drug(self, parser_with_rules):
        """测试返回药品所有规则类型"""
        result = get_boundary_by_drug("DRUG_001", parser_with_rules)

        assert result['drug_code'] == "DRUG_001"
        assert len(result['contraindications']) == 1
        assert len(result['ddi_rules']) == 1
        assert len(result['cumulative_rules']) == 1
        assert len(result['indication_rules']) == 1

    def test_returns_only_contraindication_for_drug(self, parser_with_rules):
        """测试只返回该药品的禁忌症"""
        result = get_boundary_by_drug("DRUG_002", parser_with_rules)

        assert result['drug_code'] == "DRUG_002"
        assert len(result['contraindications']) == 1
        assert result['contraindications'][0]['id'] == "CI-002"
        # DRUG_002 不在DDI规则对中
        assert len(result['ddi_rules']) == 0
        assert len(result['cumulative_rules']) == 0
        assert len(result['indication_rules']) == 0

    def test_returns_empty_for_nonexistent_drug(self, parser_with_rules):
        """测试查询不存在的药品"""
        result = get_boundary_by_drug("NONEXISTENT", parser_with_rules)

        assert result['drug_code'] == "NONEXISTENT"
        assert len(result['contraindications']) == 0
        assert len(result['ddi_rules']) == 0
        assert len(result['cumulative_rules']) == 0
        assert len(result['indication_rules']) == 0

    def test_ddi_rule_found_when_drug_in_pair(self, parser_with_rules):
        """测试药品在DDI规则对中时能查到"""
        result = get_boundary_by_drug("DRUG_003", parser_with_rules)

        assert result['drug_code'] == "DRUG_003"
        assert len(result['ddi_rules']) == 1
        assert result['ddi_rules'][0]['id'] == "DDI-001"

    def test_contraindication_includes_clinical_context(self, parser_with_rules):
        """测试禁忌症包含临床上下文"""
        result = get_boundary_by_drug("DRUG_001", parser_with_rules)

        ci = result['contraindications'][0]
        assert 'clinical_context' in ci
        assert len(ci['clinical_context']) > 0

    def test_without_parser_uses_default(self, parser_with_rules):
        """测试不传parser时使用默认parser"""
        init_default_parser(parser_with_rules.boundaries_yaml_path)
        result = get_boundary_by_drug("DRUG_001")
        assert result['drug_code'] == "DRUG_001"


class TestValidateBoundaryConfig:
    """测试 validate_boundary_config 函数"""

    def test_valid_config_returns_no_errors(self):
        """测试有效配置无错误"""
        config = {
            'version': '1.0',
            'contraindications': [
                {'id': 'CI-001', 'drug_code': 'D1', 'severity': 'critical'}
            ],
            'ddi_rules': [
                {'id': 'DDI-001', 'drug_pair': ['D1', 'D2']}
            ],
            'severity_levels': {
                'mild': {'score': 10, 'color': 'blue', 'description': '', 'auto_block': False},
                'moderate': {'score': 50, 'color': 'yellow', 'description': '', 'auto_block': False},
                'severe': {'score': 80, 'color': 'orange', 'description': '', 'auto_block': True},
                'critical': {'score': 100, 'color': 'red', 'description': '', 'auto_block': True}
            }
        }
        result = validate_boundary_config(config)
        assert result['valid'] is True
        assert len(result['errors']) == 0

    def test_missing_version_returns_error(self):
        """测试缺少version返回错误"""
        config = {
            'contraindications': []
        }
        result = validate_boundary_config(config)
        assert result['valid'] is False
        assert any('version' in err for err in result['errors'])

    def test_invalid_severity_returns_error(self):
        """测试无效severity返回错误"""
        config = {
            'version': '1.0',
            'contraindications': [
                {'id': 'CI-001', 'drug_code': 'D1', 'severity': 'invalid'}
            ],
            'severity_levels': {
                'mild': {'score': 10, 'color': 'blue', 'description': '', 'auto_block': False},
                'moderate': {'score': 50, 'color': 'yellow', 'description': '', 'auto_block': False},
                'severe': {'score': 80, 'color': 'orange', 'description': '', 'auto_block': True},
                'critical': {'score': 100, 'color': 'red', 'description': '', 'auto_block': True}
            }
        }
        result = validate_boundary_config(config)
        assert result['valid'] is False
        assert any('severity' in err.lower() for err in result['errors'])

    def test_invalid_drug_pair_returns_error(self):
        """测试无效drug_pair返回错误"""
        config = {
            'version': '1.0',
            'ddi_rules': [
                {'id': 'DDI-001', 'drug_pair': ['D1']}  # 缺少第二个元素
            ],
            'severity_levels': {
                'mild': {'score': 10, 'color': 'blue', 'description': '', 'auto_block': False},
                'moderate': {'score': 50, 'color': 'yellow', 'description': '', 'auto_block': False},
                'severe': {'score': 80, 'color': 'orange', 'description': '', 'auto_block': True},
                'critical': {'score': 100, 'color': 'red', 'description': '', 'auto_block': True}
            }
        }
        result = validate_boundary_config(config)
        assert result['valid'] is False
        assert any('drug_pair' in err for err in result['errors'])

    def test_missing_severity_level_returns_warning(self):
        """测试缺少严重程度级别返回警告"""
        config = {
            'version': '1.0',
            'severity_levels': {
                'mild': {'score': 10, 'color': 'blue', 'description': '', 'auto_block': False},
                'severe': {'score': 80, 'color': 'orange', 'description': '', 'auto_block': True}
                # 缺少 moderate 和 critical
            }
        }
        result = validate_boundary_config(config)
        assert result['warnings']
        assert any('moderate' in w or 'critical' in w for w in result['warnings'])

    def test_valid_config_with_all_rule_types(self):
        """测试包含所有规则类型的有效配置"""
        config = {
            'version': '1.0',
            'contraindications': [
                {'id': 'CI-001', 'drug_code': 'D1', 'severity': 'critical', 'description': 'test'}
            ],
            'ddi_rules': [
                {'id': 'DDI-001', 'drug_pair': ['D1', 'D2'], 'severity': 'severe',
                 'description': 'test', 'mechanism': 'test', 'clinical_action': 'test'}
            ],
            'cumulative_rules': [
                {'id': 'CUM-001', 'drug_code': 'D1', 'drug_name': 'test',
                 'cumulative_period_days': 7, 'thresholds': [], 'clinical_action': 'test'}
            ],
            'indication_rules': [
                {'id': 'IND-001', 'drug_code': 'D1', 'drug_name': 'test',
                 'indications': [], 'required_tests': [], 'clinical_action': 'test'}
            ],
            'human_review_triggers': [
                {'id': 'HR-001', 'trigger_type': 'test', 'description': 'test',
                 'auto_escalate': True, 'urgency': 'high'}
            ],
            'severity_levels': {
                'mild': {'score': 10, 'color': 'blue', 'description': '', 'auto_block': False},
                'moderate': {'score': 50, 'color': 'yellow', 'description': '', 'auto_block': False},
                'severe': {'score': 80, 'color': 'orange', 'description': '', 'auto_block': True},
                'critical': {'score': 100, 'color': 'red', 'description': '', 'auto_block': True}
            }
        }
        result = validate_boundary_config(config)
        assert result['valid'] is True


class TestBoundaryQueryIntegration:
    """边界查询集成测试"""

    def test_full_query_flow(self, parser_with_rules):
        """测试完整查询流程"""
        # 1. 获取所有生效边界
        all_boundaries = get_active_boundaries(parser_with_rules)
        assert all_boundaries['version'] == "1.0"

        # 2. 按药品查询
        drug_rules = get_boundary_by_drug("DRUG_001", parser_with_rules)
        assert drug_rules['drug_code'] == "DRUG_001"

        # 3. 验证配置
        import yaml
        with open(parser_with_rules.boundaries_yaml_path, 'r', encoding='utf-8') as f:
            config = yaml.safe_load(f)
        validation = validate_boundary_config(config)
        assert validation['valid'] is True

    def test_query_consistency(self, parser_with_rules):
        """测试查询结果一致性"""
        # 多次查询同一药品，结果一致
        result1 = get_boundary_by_drug("DRUG_001", parser_with_rules)
        result2 = get_boundary_by_drug("DRUG_001", parser_with_rules)

        assert result1 == result2

    def test_all_drugs_queryable(self, parser_with_rules):
        """测试所有药品均可查询"""
        drug_codes = ["DRUG_001", "DRUG_002", "DRUG_003", "NONEXISTENT"]
        for code in drug_codes:
            result = get_boundary_by_drug(code, parser_with_rules)
            assert result['drug_code'] == code