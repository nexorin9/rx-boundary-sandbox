"""
Clinical Text Structuring Module - 临床文本结构化与边界推理
M3模块：对诊断文本、不良反应描述进行结构化，输出边界推理结果
"""

import re
import logging
from typing import Dict, List, Optional, Any, Tuple
from dataclasses import dataclass, field
from enum import Enum

logger = logging.getLogger(__name__)


class DrugEntityType(Enum):
    """药品实体类型"""
    GENERIC_NAME = "generic_name"  # 通用名
    BRAND_NAME = "brand_name"      # 商品名
    DOSAGE = "dosage"             # 剂量
    ROUTE = "route"               # 给药途径
    FREQUENCY = "frequency"       # 用药频率
    DURATION = "duration"         # 用药时长


@dataclass
class DrugEntity:
    """药品实体"""
    text: str
    entity_type: DrugEntityType
    normalized: str  # 标准化后的名称
    position: Tuple[int, int]  # (start, end) 在原文中的位置


@dataclass
class DiagnosisEntity:
    """诊断实体"""
    text: str
    icd_code: Optional[str] = None
    category: Optional[str] = None


@dataclass
class ClinicalTextStructured:
    """结构化临床文本"""
    raw_text: str
    drug_entities: List[DrugEntity]
    diagnosis_entities: List[DiagnosisEntity]
    patient_info: Dict[str, str]  # 年龄、性别、体重等
    allergy_info: List[str]  # 过敏史
    parse_warnings: List[str]  # 解析警告


@dataclass
class BoundaryCondition:
    """边界触发条件"""
    condition_type: str  # contraindication, ddi, cumulative, indication, unknown
    severity: str  # mild, moderate, severe, critical
    trigger_source: str  # 触发来源：rule, llm, inference
    description: str
    reasoning_chain: List[str]  # 推理链，每步有理由
    confidence: float  # 0.0 - 1.0
    related_drugs: List[str]  # 相关药品列表
    evidence: List[str]  # 支持证据


class ClinicalTextParser:
    """临床文本解析器"""

    # 常见给药途径模式
    ROUTE_PATTERNS = [
        r'口服', r'静脉', r'静注', r'静滴', r'肌注', r'皮下', r'皮内',
        r'雾化', r'吸入', r'外用', r'涂抹', r'贴皮', r'滴眼', r'滴耳',
        r'静脉泵入', r'微量泵', r'输液泵'
    ]

    # 频率模式
    FREQUENCY_PATTERNS = [
        r'qd|每日1次', r'bid|每日2次', r'tid|每日3次', r'qid|每日4次',
        r'q12h|每12小时', r'q8h|每8小时', r'q6h|每6小时', r'q4h|每4小时',
        r'prn|必要时', r'sos|必要时', r'st|立即'
    ]

    # 剂量单位
    DOSAGE_UNITS = [
        r'mg', r'g', r'ml', r'ug', r'μg', r'片', r'支', r'瓶',
        r'袋', r'粒', r'丸', r'枚', r'单位', r'IU', r'U'
    ]

    def __init__(self):
        self._drug_synonyms: Dict[str, str] = {}  # 药品同义词映射
        self._contraindication_keywords = [
            '禁忌', '禁用', '忌用', '不宜', '过敏', '禁用', '禁止'
        ]
        self._severity_keywords = {
            'critical': ['危及', '致命', '严重', '危险'],
            'severe': ['重度', '严重', '显著'],
            'moderate': ['中度', '明显'],
            'mild': ['轻度', '轻微', '偶见']
        }

    def parse_clinical_text(self, text: str) -> ClinicalTextStructured:
        """
        从诊断文本提取药品相关实体

        Args:
            text: 非结构化临床文本（诊断、处方、过敏史等）

        Returns:
            ClinicalTextStructured: 结构化临床文本
        """
        if not text or not text.strip():
            return ClinicalTextStructured(
                raw_text=text,
                drug_entities=[],
                diagnosis_entities=[],
                patient_info={},
                allergy_info=[],
                parse_warnings=["Empty text provided"]
            )

        warnings = []
        drug_entities = []
        diagnosis_entities = []
        patient_info = {}
        allergy_info = []

        # 提取药品实体
        drug_entities, drug_warnings = self._extract_drug_entities(text)
        warnings.extend(drug_warnings)

        # 提取诊断实体
        diagnosis_entities, diag_warnings = self._extract_diagnosis_entities(text)
        warnings.extend(diag_warnings)

        # 提取患者信息
        patient_info = self._extract_patient_info(text)

        # 提取过敏史
        allergy_info = self._extract_allergy_info(text)

        return ClinicalTextStructured(
            raw_text=text,
            drug_entities=drug_entities,
            diagnosis_entities=diagnosis_entities,
            patient_info=patient_info,
            allergy_info=allergy_info,
            parse_warnings=warnings
        )

    def _extract_drug_entities(self, text: str) -> Tuple[List[DrugEntity], List[str]]:
        """提取药品实体"""
        entities = []
        warnings = []

        # 通用药名模式（简化版，实际应接药品数据库）
        drug_pattern = r'([A-Za-z]+(?:\s+[A-Za-z]+)*|[^\s,，;；]+(?:片|胶囊|注射液|口服液|颗粒|软膏|凝胶))'
        matches = list(re.finditer(drug_pattern, text))

        for match in matches:
            drug_text = match.group().strip()
            # 过滤太短的文本
            if len(drug_text) < 2:
                continue
            # 过滤常见非药品词
            if self._is_likely_not_drug(drug_text):
                continue

            normalized = self._normalize_drug_name(drug_text)
            entity = DrugEntity(
                text=drug_text,
                entity_type=DrugEntityType.GENERIC_NAME,
                normalized=normalized,
                position=(match.start(), match.end())
            )
            entities.append(entity)

        if not entities:
            warnings.append("No drug entities found in text")

        return entities, warnings

    def _is_likely_not_drug(self, text: str) -> bool:
        """判断是否可能不是药品"""
        non_drug_keywords = [
            '患者', '诊断', '治疗', '方案', '病史', '入院', '出院',
            '体温', '血压', '脉搏', '呼吸', '症状', '体征', '检查',
            '检验', '结果', '建议', '注意', '继续', '暂停', '停止'
        ]
        return any(kw in text for kw in non_drug_keywords)

    def _normalize_drug_name(self, drug_text: str) -> str:
        """标准化药品名称"""
        # 去除常见剂型后缀
        normalization_rules = [
            (r'\s*(片|胶囊|注射液|口服液|颗粒|软膏|凝胶|栓剂|贴剂)$', ''),
            (r'\s*(规格|剂量|用法)$', ''),
        ]
        normalized = drug_text
        for pattern, replacement in normalization_rules:
            normalized = re.sub(pattern, replacement, normalized)
        return normalized.strip()

    def _extract_diagnosis_entities(self, text: str) -> Tuple[List[DiagnosisEntity], List[str]]:
        """提取诊断实体"""
        entities = []
        warnings = []

        # 简单诊断提取（实际应接ICD数据库）
        diagnosis_patterns = [
            r'(?:诊断|入院诊断|出院诊断)[:：]\s*([^\n，。；]+)',
            r'([A-Za-z0-9]+(?:病|综合征|炎|癌|瘤|症))',
        ]

        for pattern in diagnosis_patterns:
            matches = re.finditer(pattern, text)
            for match in matches:
                diag_text = match.group(1) if match.lastindex else match.group()
                if len(diag_text) >= 2:
                    entity = DiagnosisEntity(
                        text=diag_text.strip(),
                        icd_code=None,  # 简化版不设ICD
                        category=self._categorize_diagnosis(diag_text)
                    )
                    entities.append(entity)

        return entities, warnings

    def _categorize_diagnosis(self, diagnosis: str) -> str:
        """诊断分类"""
        if any(kw in diagnosis for kw in ['癌', '瘤', '恶性']):
            return 'malignant'
        elif any(kw in diagnosis for kw in ['炎', '感染']):
            return 'inflammatory'
        elif any(kw in diagnosis for kw in ['糖', '尿', '代谢']):
            return 'metabolic'
        return 'other'

    def _extract_patient_info(self, text: str) -> Dict[str, str]:
        """提取患者信息"""
        info = {}

        # 年龄
        age_match = re.search(r'(\d+)\s*(岁|个月|天)', text)
        if age_match:
            info['age'] = age_match.group(0)

        # 性别
        if '男' in text or '男性' in text:
            info['gender'] = 'male'
        elif '女' in text or '女性' in text:
            info['gender'] = 'female'

        # 体重
        weight_match = re.search(r'(\d+(?:\.\d+)?)\s*(kg|千克|公斤)', text)
        if weight_match:
            info['weight'] = weight_match.group(0)

        return info

    def _extract_allergy_info(self, text: str) -> List[str]:
        """提取过敏史"""
        allergies = []
        allergy_pattern = r'(?:过敏|过敏史)[：:\s]*([^\n，。；，]+)'
        matches = re.findall(allergy_pattern, text)
        for match in matches:
            if match:
                allergies.append(match.strip())
        return allergies


class BoundaryInferenceEngine:
    """边界推理引擎"""

    def __init__(self, parser: Optional[ClinicalTextParser] = None):
        self.parser = parser or ClinicalTextParser()
        self._rule_cache: Dict[str, Any] = {}

    def infer_boundary_conditions(
        self,
        structured_data: ClinicalTextStructured
    ) -> List[BoundaryCondition]:
        """
        基于结构化数据推断边界触发条件

        Args:
            structured_data: 结构化临床文本

        Returns:
            List[BoundaryCondition]: 推断出的边界触发条件列表
        """
        conditions = []

        if not structured_data.drug_entities and not structured_data.diagnosis_entities:
            # 无药品和诊断信息，添加一个通用提示
            conditions.append(BoundaryCondition(
                condition_type="unknown",
                severity="mild",
                trigger_source="inference",
                description="临床信息不完整，建议人工复核",
                reasoning_chain=[
                    "步骤1：检查输入文本是否包含完整的药品和诊断信息",
                    "步骤2：若信息缺失，标记为需要人工复核"
                ],
                confidence=0.0,
                related_drugs=[],
                evidence=[]
            ))
            return conditions

        # 推理禁忌症
        conditions.extend(self._infer_contraindication(structured_data))

        # 推理DDI（药物相互作用）
        conditions.extend(self._infer_ddi(structured_data))

        # 推理适应症
        conditions.extend(self._infer_indication(structured_data))

        # 推理过敏
        conditions.extend(self._infer_allergy(structured_data))

        return conditions

    def _infer_contraindication(
        self,
        data: ClinicalTextStructured
    ) -> List[BoundaryCondition]:
        """推断禁忌症"""
        conditions = []

        for drug in data.drug_entities:
            # 检查通用禁忌症关键词
            for keyword in self.parser._contraindication_keywords:
                if keyword in data.raw_text:
                    severity = self._extract_severity(data.raw_text, keyword)
                    conditions.append(BoundaryCondition(
                        condition_type="contraindication",
                        severity=severity,
                        trigger_source="inference",
                        description=f"药品{drug.normalized}可能存在禁忌症",
                        reasoning_chain=[
                            f"步骤1：从文本中识别出药品{drug.text}",
                            f"步骤2：发现禁忌症相关关键词「{keyword}」",
                            f"步骤3：根据关键词上下文推断严重程度为{severity}",
                            "步骤4：建议进一步核实药品使用禁忌"
                        ],
                        confidence=0.6,
                        related_drugs=[drug.normalized],
                        evidence=[f"关键词「{keyword}」在文本中出现"]
                    ))

        return conditions

    def _infer_ddi(
        self,
        data: ClinicalTextStructured
    ) -> List[BoundaryCondition]:
        """推断药物相互作用"""
        conditions = []

        if len(data.drug_entities) < 2:
            return conditions

        # 多药使用场景检测
        drug_names = [d.normalized for d in data.drug_entities]
        conditions.append(BoundaryCondition(
            condition_type="ddi",
            severity="moderate",
            trigger_source="inference",
            description="多药合用场景，需关注药物相互作用",
            reasoning_chain=[
                f"步骤1：识别出{len(data.drug_entities)}种药品同时使用",
                f"步骤2：药品列表：{', '.join(drug_names)}",
                "步骤3：多药合用时需关注DDI可能性",
                "步骤4：建议通过规则引擎或LLM进一步核实具体DDI"
            ],
            confidence=0.5,
            related_drugs=drug_names,
            evidence=[f"同时使用{len(data.drug_entities)}种药品"]
        ))

        return conditions

    def _infer_indication(
        self,
        data: ClinicalTextStructured
    ) -> List[BoundaryCondition]:
        """推断适应症"""
        conditions = []

        for diag in data.diagnosis_entities:
            if not data.drug_entities:
                continue

            # 简单适应症推断（实际应接规则库）
            drug = data.drug_entities[0]  # 取第一个药品
            conditions.append(BoundaryCondition(
                condition_type="indication",
                severity="mild",
                trigger_source="inference",
                description=f"药品{drug.normalized}与诊断{diag.text}的适应性待核实",
                reasoning_chain=[
                    f"步骤1：识别出诊断{diag.text}",
                    f"步骤2：识别出药品{drug.normalized}",
                    "步骤3：药品与诊断的适应症关系需进一步核实",
                    "步骤4：建议查阅药品说明书或咨询临床药师"
                ],
                confidence=0.4,
                related_drugs=[drug.normalized],
                evidence=[f"诊断：{diag.text}"]
            ))

        return conditions

    def _infer_allergy(
        self,
        data: ClinicalTextStructured
    ) -> List[BoundaryCondition]:
        """推断过敏相关"""
        conditions = []

        for allergy in data.allergy_info:
            for drug in data.drug_entities:
                # 简化检查（实际应接过敏数据库）
                if any(kw in allergy.lower() for kw in [drug.normalized.lower(), '一般', '常规']):
                    continue

                conditions.append(BoundaryCondition(
                    condition_type="contraindication",
                    severity="severe",
                    trigger_source="inference",
                    description=f"过敏史「{allergy}」与药品{drug.normalized}可能相关",
                    reasoning_chain=[
                        "步骤1：识别出患者过敏史信息",
                        f"步骤2：过敏信息为「{allergy}」",
                        f"步骤3：当前处方包含药品{drug.normalized}",
                        "步骤4：建议核实过敏与药品的关系，必要时更换药品"
                    ],
                    confidence=0.7,
                    related_drugs=[drug.normalized],
                    evidence=[f"过敏史：{allergy}"]
                ))

        return conditions

    def _extract_severity(self, text: str, keyword: str) -> str:
        """从文本中提取严重程度"""
        keyword_pos = text.find(keyword)
        if keyword_pos == -1:
            return "moderate"

        context = text[max(0, keyword_pos-10):keyword_pos+10]

        for severity, keywords in self.parser._severity_keywords.items():
            if any(kw in context for kw in keywords):
                return severity

        return "moderate"


def parse_clinical_text(text: str) -> ClinicalTextStructured:
    """
    从诊断文本提取药品相关实体（便捷函数）

    Args:
        text: 非结构化临床文本

    Returns:
        ClinicalTextStructured: 结构化临床文本
    """
    parser = ClinicalTextParser()
    return parser.parse_clinical_text(text)


def infer_boundary_conditions(
    structured_data: ClinicalTextStructured
) -> List[BoundaryCondition]:
    """
    基于结构化数据推断边界触发条件（便捷函数）

    Args:
        structured_data: 结构化临床文本

    Returns:
        List[BoundaryCondition]: 边界触发条件列表
    """
    engine = BoundaryInferenceEngine()
    return engine.infer_boundary_conditions(structured_data)