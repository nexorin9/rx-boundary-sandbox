"""
BoundaryDSLParser - 边界规则DSL解析器
解析 boundaries.yaml 配置文件，生成结构化规则集
"""

import yaml
import hashlib
import json
from pathlib import Path
from typing import Dict, List, Optional, Any
from dataclasses import dataclass, field


@dataclass
class ContraindicationRule:
    """禁忌症规则"""
    id: str
    drug_code: str
    drug_name: str
    severity: str
    description: str
    clinical_context: List[Dict[str, Any]]
    alternatives: List[Dict[str, str]]


@dataclass
class DDIRule:
    """药物相互作用规则 (Drug-Drug Interaction)"""
    id: str
    drug_pair: List[str]
    severity: str
    description: str
    mechanism: str
    clinical_action: str
    references: List[str] = field(default_factory=list)


@dataclass
class CumulativeRule:
    """累计用量规则"""
    id: str
    drug_code: str
    drug_name: str
    cumulative_period_days: int
    thresholds: List[Dict[str, Any]]
    clinical_action: str


@dataclass
class IndicationRule:
    """适应症白名单规则"""
    id: str
    drug_code: str
    drug_name: str
    indications: List[Dict[str, str]]
    required_tests: List[Dict[str, str]]
    clinical_action: str


@dataclass
class HumanReviewTrigger:
    """人工复核触发条件"""
    id: str
    trigger_type: str
    description: str
    auto_escalate: bool
    urgency: str


@dataclass
class ArbiterConfig:
    """仲裁优先级配置"""
    default_mode: str
    priority_matrix: Dict[str, int]
    conflict_resolution: Dict[str, str]


@dataclass
class SeverityDefinition:
    """严重程度分级定义"""
    score: int
    color: str
    description: str
    auto_block: bool


@dataclass
class BoundaryRules:
    """完整边界规则集"""
    version: str
    effective_date: str
    description: str
    contraindications: List[ContraindicationRule]
    ddi_rules: List[DDIRule]
    cumulative_rules: List[CumulativeRule]
    indication_rules: List[IndicationRule]
    human_review_triggers: List[HumanReviewTrigger]
    arbiter_config: ArbiterConfig
    severity_levels: Dict[str, SeverityDefinition]


class BoundaryDSLParser:
    """边界规则DSL解析器"""

    def __init__(self, boundaries_yaml_path: str, rules_version_yaml_path: Optional[str] = None):
        self.boundaries_yaml_path = Path(boundaries_yaml_path)
        self.rules_version_yaml_path = Path(rules_version_yaml_path) if rules_version_yaml_path else None
        self._rules: Optional[BoundaryRules] = None
        self._config_hash: Optional[str] = None
        self._load_rules()

    def _load_rules(self) -> None:
        """加载并解析YAML配置"""
        with open(self.boundaries_yaml_path, 'r', encoding='utf-8') as f:
            raw_config = yaml.safe_load(f)

        # 计算配置哈希用于变更检测
        self._config_hash = self._compute_config_hash(raw_config)

        # 解析各类型规则
        contraindications = self._parse_contraindications(raw_config.get('contraindications', []))
        ddi_rules = self._parse_ddi_rules(raw_config.get('ddi_rules', []))
        cumulative_rules = self._parse_cumulative_rules(raw_config.get('cumulative_rules', []))
        indication_rules = self._parse_indication_rules(raw_config.get('indication_rules', []))
        human_review_triggers = self._parse_human_review_triggers(raw_config.get('human_review_triggers', []))
        arbiter_config = self._parse_arbiter_config(raw_config.get('arbiter_priority', {}))
        severity_levels = self._parse_severity_levels(raw_config.get('severity_levels', {}))

        self._rules = BoundaryRules(
            version=raw_config.get('version', '1.0'),
            effective_date=raw_config.get('effective_date', ''),
            description=raw_config.get('description', ''),
            contraindications=contraindications,
            ddi_rules=ddi_rules,
            cumulative_rules=cumulative_rules,
            indication_rules=indication_rules,
            human_review_triggers=human_review_triggers,
            arbiter_config=arbiter_config,
            severity_levels=severity_levels
        )

    def _compute_config_hash(self, config: Dict) -> str:
        """计算配置哈希用于变更检测"""
        config_str = json.dumps(config, sort_keys=True, ensure_ascii=False)
        return hashlib.sha256(config_str.encode('utf-8')).hexdigest()[:16]

    def _parse_contraindications(self, data: List[Dict]) -> List[ContraindicationRule]:
        """解析禁忌症规则"""
        rules = []
        for item in data:
            rule = ContraindicationRule(
                id=item['id'],
                drug_code=item['drug_code'],
                drug_name=item['drug_name'],
                severity=item['severity'],
                description=item['description'],
                clinical_context=item.get('clinical_context', []),
                alternatives=item.get('alternatives', [])
            )
            rules.append(rule)
        return rules

    def _parse_ddi_rules(self, data: List[Dict]) -> List[DDIRule]:
        """解析DDI规则"""
        rules = []
        for item in data:
            rule = DDIRule(
                id=item['id'],
                drug_pair=item['drug_pair'],
                severity=item['severity'],
                description=item['description'],
                mechanism=item.get('mechanism', ''),
                clinical_action=item.get('clinical_action', ''),
                references=item.get('references', [])
            )
            rules.append(rule)
        return rules

    def _parse_cumulative_rules(self, data: List[Dict]) -> List[CumulativeRule]:
        """解析累计用量规则"""
        rules = []
        for item in data:
            rule = CumulativeRule(
                id=item['id'],
                drug_code=item['drug_code'],
                drug_name=item['drug_name'],
                cumulative_period_days=item['cumulative_period_days'],
                thresholds=item.get('thresholds', []),
                clinical_action=item.get('clinical_action', '')
            )
            rules.append(rule)
        return rules

    def _parse_indication_rules(self, data: List[Dict]) -> List[IndicationRule]:
        """解析适应症白名单规则"""
        rules = []
        for item in data:
            rule = IndicationRule(
                id=item['id'],
                drug_code=item['drug_code'],
                drug_name=item['drug_name'],
                indications=item.get('indications', []),
                required_tests=item.get('required_tests', []),
                clinical_action=item.get('clinical_action', '')
            )
            rules.append(rule)
        return rules

    def _parse_human_review_triggers(self, data: List[Dict]) -> List[HumanReviewTrigger]:
        """解析人工复核触发条件"""
        triggers = []
        for item in data:
            trigger = HumanReviewTrigger(
                id=item['id'],
                trigger_type=item['trigger_type'],
                description=item['description'],
                auto_escalate=item.get('auto_escalate', False),
                urgency=item.get('urgency', 'medium')
            )
            triggers.append(trigger)
        return triggers

    def _parse_arbiter_config(self, data: Dict) -> ArbiterConfig:
        """解析仲裁优先级配置"""
        return ArbiterConfig(
            default_mode=data.get('default_mode', 'safety_first'),
            priority_matrix=data.get('priority_matrix', {}),
            conflict_resolution=data.get('conflict_resolution', {})
        )

    def _parse_severity_levels(self, data: Dict) -> Dict[str, SeverityDefinition]:
        """解析严重程度分级定义"""
        levels = {}
        for key, value in data.items():
            levels[key] = SeverityDefinition(
                score=value.get('score', 0),
                color=value.get('color', ''),
                description=value.get('description', ''),
                auto_block=value.get('auto_block', False)
            )
        return levels

    def detect_conflicts(self) -> List[Dict[str, Any]]:
        """
        检测规则冲突
        同一药品多条规则矛盾时报警
        """
        conflicts = []
        drug_rules: Dict[str, List] = {}

        # 收集每个药品的所有规则
        for rule in self._rules.contraindications:
            if rule.drug_code not in drug_rules:
                drug_rules[rule.drug_code] = []
            drug_rules[rule.drug_code].append(('contraindication', rule))

        for rule in self._rules.cumulative_rules:
            if rule.drug_code not in drug_rules:
                drug_rules[rule.drug_code] = []
            drug_rules[rule.drug_code].append(('cumulative', rule))

        for rule in self._rules.indication_rules:
            if rule.drug_code not in drug_rules:
                drug_rules[rule.drug_code] = []
            drug_rules[rule.drug_code].append(('indication', rule))

        # 检测冲突：同一药品有相互矛盾的规则
        for drug_code, rules in drug_rules.items():
            if len(rules) > 1:
                # 检查是否有禁忌症和适应症同时存在的情况
                has_contraindication = any(r[0] == 'contraindication' for r in rules)
                has_indication = any(r[0] == 'indication' for r in rules)
                if has_contraindication and has_indication:
                    conflicts.append({
                        'drug_code': drug_code,
                        'type': 'contraindication_vs_indication',
                        'description': f'药品 {drug_code} 同时存在禁忌症和适应症规则',
                        'severity': 'warning'
                    })

        return conflicts

    def get_rules_version_info(self) -> Dict[str, Any]:
        """获取规则版本信息"""
        return {
            'version': self._rules.version,
            'effective_date': self._rules.effective_date,
            'description': self._rules.description,
            'config_hash': self._config_hash,
            'rule_counts': {
                'contraindications': len(self._rules.contraindications),
                'ddi_rules': len(self._rules.ddi_rules),
                'cumulative_rules': len(self._rules.cumulative_rules),
                'indication_rules': len(self._rules.indication_rules),
                'human_review_triggers': len(self._rules.human_review_triggers)
            }
        }

    def reload(self) -> None:
        """重新加载规则配置"""
        self._load_rules()

    @property
    def rules(self) -> BoundaryRules:
        """获取解析后的规则集"""
        return self._rules

    @property
    def config_hash(self) -> str:
        """获取配置哈希"""
        return self._config_hash or ''


def get_active_boundaries(parser: Optional[BoundaryDSLParser] = None) -> Dict[str, Any]:
    """返回当前生效的全部边界规则"""
    if parser is None:
        parser = _default_parser
    return {
        'version': parser.rules.version,
        'effective_date': parser.rules.effective_date,
        'contraindications': [
            {
                'id': r.id,
                'drug_code': r.drug_code,
                'drug_name': r.drug_name,
                'severity': r.severity,
                'description': r.description
            }
            for r in parser.rules.contraindications
        ],
        'ddi_rules': [
            {
                'id': r.id,
                'drug_pair': r.drug_pair,
                'severity': r.severity,
                'description': r.description
            }
            for r in parser.rules.ddi_rules
        ],
        'cumulative_rules': [
            {
                'id': r.id,
                'drug_code': r.drug_code,
                'drug_name': r.drug_name,
                'cumulative_period_days': r.cumulative_period_days,
                'thresholds': r.thresholds
            }
            for r in parser.rules.cumulative_rules
        ],
        'indication_rules': [
            {
                'id': r.id,
                'drug_code': r.drug_code,
                'drug_name': r.drug_name,
                'indications': r.indications
            }
            for r in parser.rules.indication_rules
        ]
    }


def get_boundary_by_drug(drug_code: str, parser: Optional[BoundaryDSLParser] = None) -> Dict[str, Any]:
    """按药品编码查询相关规则"""
    if parser is None:
        parser = _default_parser

    result = {
        'drug_code': drug_code,
        'contraindications': [],
        'ddi_rules': [],
        'cumulative_rules': [],
        'indication_rules': []
    }

    # 查找禁忌症
    for rule in parser.rules.contraindications:
        if rule.drug_code == drug_code:
            result['contraindications'].append({
                'id': rule.id,
                'severity': rule.severity,
                'description': rule.description,
                'clinical_context': rule.clinical_context
            })

    # 查找DDI规则
    for rule in parser.rules.ddi_rules:
        if drug_code in rule.drug_pair:
            result['ddi_rules'].append({
                'id': rule.id,
                'drug_pair': rule.drug_pair,
                'severity': rule.severity,
                'description': rule.description
            })

    # 查找累计用量规则
    for rule in parser.rules.cumulative_rules:
        if rule.drug_code == drug_code:
            result['cumulative_rules'].append({
                'id': rule.id,
                'cumulative_period_days': rule.cumulative_period_days,
                'thresholds': rule.thresholds
            })

    # 查找适应症规则
    for rule in parser.rules.indication_rules:
        if rule.drug_code == drug_code:
            result['indication_rules'].append({
                'id': rule.id,
                'indications': rule.indications,
                'required_tests': rule.required_tests
            })

    return result


def validate_boundary_config(config: Dict) -> Dict[str, Any]:
    """验证新配置合法性"""
    errors = []
    warnings = []

    # 基本格式检查
    if 'version' not in config:
        errors.append('缺少version字段')

    # 检查禁忌症规则格式
    for idx, ci in enumerate(config.get('contraindications', [])):
        if 'id' not in ci:
            errors.append(f'禁忌症规则[{idx}]缺少id字段')
        if 'drug_code' not in ci:
            errors.append(f'禁忌症规则[{idx}]缺少drug_code字段')
        if 'severity' not in ci:
            errors.append(f'禁忌症规则[{idx}]缺少severity字段')
        elif ci['severity'] not in ['mild', 'moderate', 'severe', 'critical']:
            errors.append(f'禁忌症规则[{idx}]的severity值无效: {ci["severity"]}')

    # 检查DDI规则格式
    for idx, ddi in enumerate(config.get('ddi_rules', [])):
        if 'id' not in ddi:
            errors.append(f'DDI规则[{idx}]缺少id字段')
        if 'drug_pair' not in ddi or len(ddi['drug_pair']) != 2:
            errors.append(f'DDI规则[{idx}]的drug_pair必须是包含2个元素的数组')

    # 检查严重程度级别
    severity_levels = config.get('severity_levels', {})
    required_levels = ['mild', 'moderate', 'severe', 'critical']
    for level in required_levels:
        if level not in severity_levels:
            warnings.append(f'缺少严重程度级别: {level}')

    return {
        'valid': len(errors) == 0,
        'errors': errors,
        'warnings': warnings
    }


# 全局默认parser实例
_default_parser: Optional[BoundaryDSLParser] = None


def init_default_parser(boundaries_yaml_path: str, rules_version_yaml_path: Optional[str] = None) -> BoundaryDSLParser:
    """初始化默认parser"""
    global _default_parser
    _default_parser = BoundaryDSLParser(boundaries_yaml_path, rules_version_yaml_path)
    return _default_parser