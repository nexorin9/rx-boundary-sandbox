"""
LLM Judgement Module - LLM判断边界器模块
将非结构化临床文本转为结构化边界判断，输出「边界触发」标记
"""

from .llm_gateway import (
    LLMGateway,
    LLMDegradedMode,
    to_structured_review,
    boundary_tag_from_llm,
    StructuredReviewResult,
    BoundaryTag
)
from .clinical_structuring import (
    ClinicalTextParser,
    BoundaryInferenceEngine,
    ClinicalTextStructured,
    DrugEntity,
    DiagnosisEntity,
    DrugEntityType,
    BoundaryCondition,
    parse_clinical_text,
    infer_boundary_conditions
)

__all__ = [
    # llm_gateway
    'LLMGateway',
    'LLMDegradedMode',
    'to_structured_review',
    'boundary_tag_from_llm',
    'StructuredReviewResult',
    'BoundaryTag',
    # clinical_structuring
    'ClinicalTextParser',
    'BoundaryInferenceEngine',
    'ClinicalTextStructured',
    'DrugEntity',
    'DiagnosisEntity',
    'DrugEntityType',
    'BoundaryCondition',
    'parse_clinical_text',
    'infer_boundary_conditions'
]