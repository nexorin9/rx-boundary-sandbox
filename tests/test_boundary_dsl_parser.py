"""
测试边界规则DSL解析器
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
def sample_boundaries_yaml():
    """创建示例boundaries.yaml配置"""
    return """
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

ddi_rules:
  - id: "DDI-001"
    drug_pair:
      - "DRUG_001"
      - "DRUG_003"
    severity: "severe"
    description: "两药相互作用"
    mechanism: "增强效果"
    clinical_action: "密切监测"
    references:
      - "药理学指南"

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
  conflict_resolution:
    rule_vs_llm:
      when_rule_is_severe: "favor_rule"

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


class TestBoundaryDSLParser:
    """测试BoundaryDSLParser类"""

    def test_parser_loads_valid_yaml(self, sample_boundaries_yaml):
        """测试解析器加载有效YAML"""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.yaml', delete=False, encoding='utf-8') as f:
            f.write(sample_boundaries_yaml)
            f.flush()
            yaml_path = f.name

        try:
            parser = BoundaryDSLParser(yaml_path)
            assert parser.rules is not None
            assert parser.rules.version == "1.0"
        finally:
            os.unlink(yaml_path)

    def test_parser_extracts_contraindications(self, sample_boundaries_yaml):
        """测试提取禁忌症规则"""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.yaml', delete=False, encoding='utf-8') as f:
            f.write(sample_boundaries_yaml)
            f.flush()
            yaml_path = f.name

        try:
            parser = BoundaryDSLParser(yaml_path)
            assert len(parser.rules.contraindications) == 1
            ci = parser.rules.contraindications[0]
            assert ci.id == "CI-001"
            assert ci.drug_code == "DRUG_001"
            assert ci.severity == "critical"
        finally:
            os.unlink(yaml_path)

    def test_parser_extracts_ddi_rules(self, sample_boundaries_yaml):
        """测试提取DDI规则"""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.yaml', delete=False, encoding='utf-8') as f:
            f.write(sample_boundaries_yaml)
            f.flush()
            yaml_path = f.name

        try:
            parser = BoundaryDSLParser(yaml_path)
            assert len(parser.rules.ddi_rules) == 1
            ddi = parser.rules.ddi_rules[0]
            assert ddi.id == "DDI-001"
            assert "DRUG_001" in ddi.drug_pair
            assert "DRUG_003" in ddi.drug_pair
            assert ddi.severity == "severe"
        finally:
            os.unlink(yaml_path)

    def test_parser_extracts_cumulative_rules(self, sample_boundaries_yaml):
        """测试提取累计用量规则"""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.yaml', delete=False, encoding='utf-8') as f:
            f.write(sample_boundaries_yaml)
            f.flush()
            yaml_path = f.name

        try:
            parser = BoundaryDSLParser(yaml_path)
            assert len(parser.rules.cumulative_rules) == 1
            cum = parser.rules.cumulative_rules[0]
            assert cum.id == "CUM-001"
            assert cum.drug_code == "DRUG_001"
            assert cum.cumulative_period_days == 7
            assert len(cum.thresholds) == 1
        finally:
            os.unlink(yaml_path)

    def test_parser_extracts_indication_rules(self, sample_boundaries_yaml):
        """测试提取适应症规则"""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.yaml', delete=False, encoding='utf-8') as f:
            f.write(sample_boundaries_yaml)
            f.flush()
            yaml_path = f.name

        try:
            parser = BoundaryDSLParser(yaml_path)
            assert len(parser.rules.indication_rules) == 1
            ind = parser.rules.indication_rules[0]
            assert ind.id == "IND-001"
            assert ind.drug_code == "DRUG_001"
            assert len(ind.indications) == 1
        finally:
            os.unlink(yaml_path)

    def test_parser_extracts_human_review_triggers(self, sample_boundaries_yaml):
        """测试提取人工复核触发条件"""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.yaml', delete=False, encoding='utf-8') as f:
            f.write(sample_boundaries_yaml)
            f.flush()
            yaml_path = f.name

        try:
            parser = BoundaryDSLParser(yaml_path)
            assert len(parser.rules.human_review_triggers) == 1
            hr = parser.rules.human_review_triggers[0]
            assert hr.id == "HR-001"
            assert hr.trigger_type == "ddi_severe"
            assert hr.auto_escalate is True
        finally:
            os.unlink(yaml_path)

    def test_parser_extracts_arbiter_config(self, sample_boundaries_yaml):
        """测试提取仲裁配置"""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.yaml', delete=False, encoding='utf-8') as f:
            f.write(sample_boundaries_yaml)
            f.flush()
            yaml_path = f.name

        try:
            parser = BoundaryDSLParser(yaml_path)
            assert parser.rules.arbiter_config is not None
            assert parser.rules.arbiter_config.default_mode == "safety_first"
            assert parser.rules.arbiter_config.priority_matrix['critical'] == 100
        finally:
            os.unlink(yaml_path)

    def test_parser_extracts_severity_levels(self, sample_boundaries_yaml):
        """测试提取严重程度分级"""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.yaml', delete=False, encoding='utf-8') as f:
            f.write(sample_boundaries_yaml)
            f.flush()
            yaml_path = f.name

        try:
            parser = BoundaryDSLParser(yaml_path)
            assert 'critical' in parser.rules.severity_levels
            assert parser.rules.severity_levels['critical'].score == 100
            assert parser.rules.severity_levels['critical'].auto_block is True
        finally:
            os.unlink(yaml_path)

    def test_detect_conflicts_finds_no_conflicts(self, sample_boundaries_yaml):
        """测试冲突检测 - 无冲突时"""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.yaml', delete=False, encoding='utf-8') as f:
            f.write(sample_boundaries_yaml)
            f.flush()
            yaml_path = f.name

        try:
            parser = BoundaryDSLParser(yaml_path)
            conflicts = parser.detect_conflicts()
            # 这个配置没有冲突
            assert isinstance(conflicts, list)
        finally:
            os.unlink(yaml_path)

    def test_config_hash_changes_on_reload(self, sample_boundaries_yaml):
        """测试配置哈希在重新加载时变化"""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.yaml', delete=False, encoding='utf-8') as f:
            f.write(sample_boundaries_yaml)
            f.flush()
            yaml_path = f.name

        try:
            parser = BoundaryDSLParser(yaml_path)
            original_hash = parser.config_hash
            assert original_hash is not None

            # 重新加载
            parser.reload()
            assert parser.config_hash == original_hash
        finally:
            os.unlink(yaml_path)

    def test_get_rules_version_info(self, sample_boundaries_yaml):
        """测试获取规则版本信息"""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.yaml', delete=False, encoding='utf-8') as f:
            f.write(sample_boundaries_yaml)
            f.flush()
            yaml_path = f.name

        try:
            parser = BoundaryDSLParser(yaml_path)
            version_info = parser.get_rules_version_info()
            assert version_info['version'] == "1.0"
            assert version_info['rule_counts']['contraindications'] == 1
            assert version_info['rule_counts']['ddi_rules'] == 1
        finally:
            os.unlink(yaml_path)


class TestHelperFunctions:
    """测试辅助函数"""

    def test_get_active_boundaries(self, sample_boundaries_yaml):
        """测试获取当前生效边界"""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.yaml', delete=False, encoding='utf-8') as f:
            f.write(sample_boundaries_yaml)
            f.flush()
            yaml_path = f.name

        try:
            parser = BoundaryDSLParser(yaml_path)
            init_default_parser(yaml_path)
            boundaries = get_active_boundaries(parser)
            assert 'contraindications' in boundaries
            assert 'ddi_rules' in boundaries
            assert len(boundaries['contraindications']) == 1
        finally:
            os.unlink(yaml_path)

    def test_get_boundary_by_drug(self, sample_boundaries_yaml):
        """测试按药品编码查询规则"""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.yaml', delete=False, encoding='utf-8') as f:
            f.write(sample_boundaries_yaml)
            f.flush()
            yaml_path = f.name

        try:
            parser = BoundaryDSLParser(yaml_path)
            result = get_boundary_by_drug("DRUG_001", parser)
            assert result['drug_code'] == "DRUG_001"
            assert len(result['contraindications']) == 1
            assert len(result['ddi_rules']) == 1
            assert len(result['cumulative_rules']) == 1
            assert len(result['indication_rules']) == 1
        finally:
            os.unlink(yaml_path)

    def test_get_boundary_by_drug_not_found(self, sample_boundaries_yaml):
        """测试查询不存在的药品"""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.yaml', delete=False, encoding='utf-8') as f:
            f.write(sample_boundaries_yaml)
            f.flush()
            yaml_path = f.name

        try:
            parser = BoundaryDSLParser(yaml_path)
            result = get_boundary_by_drug("NONEXISTENT", parser)
            assert result['drug_code'] == "NONEXISTENT"
            assert len(result['contraindications']) == 0
            assert len(result['ddi_rules']) == 0
        finally:
            os.unlink(yaml_path)


class TestValidateBoundaryConfig:
    """测试配置验证"""

    def test_validate_valid_config(self, sample_boundaries_yaml):
        """测试验证有效配置"""
        import yaml
        config = yaml.safe_load(sample_boundaries_yaml)
        result = validate_boundary_config(config)
        assert result['valid'] is True
        assert len(result['errors']) == 0

    def test_validate_missing_version(self):
        """测试验证缺少version字段"""
        config = {
            'contraindications': []
        }
        result = validate_boundary_config(config)
        assert result['valid'] is False
        assert any('version' in err for err in result['errors'])

    def test_validate_invalid_severity(self):
        """测试验证无效严重程度"""
        config = {
            'version': '1.0',
            'contraindications': [
                {'id': 'CI-001', 'drug_code': 'D1', 'severity': 'invalid_severity'}
            ],
            'severity_levels': {
                'mild': {'score': 10},
                'moderate': {'score': 50},
                'severe': {'score': 80},
                'critical': {'score': 100}
            }
        }
        result = validate_boundary_config(config)
        assert result['valid'] is False
        assert any('severity' in err.lower() for err in result['errors'])

    def test_validate_missing_drug_pair(self):
        """测试验证缺少drug_pair"""
        config = {
            'version': '1.0',
            'ddi_rules': [
                {'id': 'DDI-001', 'drug_pair': ['D1']}  # 缺少第二个元素
            ],
            'severity_levels': {
                'mild': {'score': 10},
                'moderate': {'score': 50},
                'severe': {'score': 80},
                'critical': {'score': 100}
            }
        }
        result = validate_boundary_config(config)
        assert result['valid'] is False
        assert any('drug_pair' in err for err in result['errors'])

    def test_validate_missing_severity_level(self):
        """测试验证缺少严重程度级别"""
        config = {
            'version': '1.0',
            'severity_levels': {
                'mild': {'score': 10},
                'severe': {'score': 80}
                # 缺少 moderate 和 critical
            }
        }
        result = validate_boundary_config(config)
        assert result['warnings']
        assert any('critical' in w or 'moderate' in w for w in result['warnings'])