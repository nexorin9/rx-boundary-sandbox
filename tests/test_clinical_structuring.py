"""
单元测试：临床文本结构化与边界推理
"""

import pytest
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))

from llm_judgement.clinical_structuring import (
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


class TestClinicalTextParser:
    """测试临床文本解析器"""

    def setup_method(self):
        self.parser = ClinicalTextParser()

    def test_parse_empty_text(self):
        """测试空文本解析"""
        result = self.parser.parse_clinical_text("")
        assert result.raw_text == ""
        assert len(result.drug_entities) == 0
        assert len(result.diagnosis_entities) == 0
        assert "Empty text" in result.parse_warnings[0]

    def test_parse_drug_entities(self):
        """测试药品实体提取"""
        text = "阿司匹林100mg口服，每日一次"
        result = self.parser.parse_clinical_text(text)

        assert len(result.drug_entities) >= 1

    def test_parse_diagnosis_entities(self):
        """测试诊断实体提取"""
        text = "诊断：高血压；入院诊断：冠心病"
        result = self.parser.parse_clinical_text(text)

        assert len(result.diagnosis_entities) >= 1

    def test_parse_patient_info(self):
        """测试患者信息提取"""
        text = "患者男，65岁，体重75kg"
        result = self.parser.parse_clinical_text(text)

        assert result.patient_info.get('gender') == 'male'
        assert '65' in result.patient_info.get('age', '')

    def test_parse_allergy_info(self):
        """测试过敏史提取"""
        text = "过敏史：青霉素；既往史：糖尿病"
        result = self.parser.parse_clinical_text(text)

        assert len(result.allergy_info) >= 1
        assert any('青霉素' in a for a in result.allergy_info)

    def test_normalize_drug_name(self):
        """测试药品名称标准化"""
        normalized = self.parser._normalize_drug_name("阿司匹林片")
        assert normalized == "阿司匹林"

        normalized = self.parser._normalize_drug_name("布洛芬胶囊")
        assert normalized == "布洛芬"

    def test_is_likely_not_drug(self):
        """测试非药品判断"""
        assert self.parser._is_likely_not_drug("患者") == True
        assert self.parser._is_likely_not_drug("血压") == True
        assert self.parser._is_likely_not_drug("阿司匹林") == False

    def test_extract_severity(self):
        """测试严重程度提取"""
        engine = BoundaryInferenceEngine()
        text = "危及生命的严重不良反应"
        severity = engine._extract_severity(text, "严重")
        assert severity == "critical"

        text = "中度不良反应"
        severity = engine._extract_severity(text, "不良反应")
        assert severity == "moderate"


class TestBoundaryInferenceEngine:

    def setup_method(self):
        self.parser = ClinicalTextParser()
        self.engine = BoundaryInferenceEngine(parser=self.parser)

    def test_infer_empty_data(self):
        """测试空数据推理"""
        structured = ClinicalTextStructured(
            raw_text="",
            drug_entities=[],
            diagnosis_entities=[],
            patient_info={},
            allergy_info=[],
            parse_warnings=[]
        )

        conditions = self.engine.infer_boundary_conditions(structured)
        assert len(conditions) >= 1
        assert conditions[0].condition_type == "unknown"
        assert conditions[0].confidence == 0.0

    def test_infer_contraindication(self):
        """测试禁忌症推理"""
        structured = ClinicalTextStructured(
            raw_text="患者有青霉素过敏史，本次禁用青霉素类药物",
            drug_entities=[DrugEntity("青霉素", DrugEntityType.GENERIC_NAME, "青霉素", (0, 3))],
            diagnosis_entities=[],
            patient_info={},
            allergy_info=["青霉素"],
            parse_warnings=[]
        )

        conditions = self.engine.infer_boundary_conditions(structured)
        contra = [c for c in conditions if c.condition_type == "contraindication"]
        assert len(contra) >= 1

    def test_infer_ddi_multi_drug(self):
        """测试多药相互作用推理"""
        structured = ClinicalTextStructured(
            raw_text="患者同时使用阿司匹林和华法林",
            drug_entities=[
                DrugEntity("阿司匹林", DrugEntityType.GENERIC_NAME, "阿司匹林", (0, 4)),
                DrugEntity("华法林", DrugEntityType.GENERIC_NAME, "华法林", (10, 13))
            ],
            diagnosis_entities=[],
            patient_info={},
            allergy_info=[],
            parse_warnings=[]
        )

        conditions = self.engine.infer_boundary_conditions(structured)
        ddi = [c for c in conditions if c.condition_type == "ddi"]
        assert len(ddi) >= 1
        assert len(ddi[0].related_drugs) == 2

    def test_infer_indication(self):
        """测试适应症推理"""
        structured = ClinicalTextStructured(
            raw_text="诊断：高血压；使用硝苯地平",
            drug_entities=[
                DrugEntity("硝苯地平", DrugEntityType.GENERIC_NAME, "硝苯地平", (12, 16))
            ],
            diagnosis_entities=[
                DiagnosisEntity("高血压", category="cardiovascular")
            ],
            patient_info={},
            allergy_info=[],
            parse_warnings=[]
        )

        conditions = self.engine.infer_boundary_conditions(structured)
        indication = [c for c in conditions if c.condition_type == "indication"]
        assert len(indication) >= 1

    def test_infer_allergy(self):
        """测试过敏推理"""
        structured = ClinicalTextStructured(
            raw_text="患者过敏史：头孢菌素；使用头孢克洛",
            drug_entities=[
                DrugEntity("头孢克洛", DrugEntityType.GENERIC_NAME, "头孢克洛", (14, 18))
            ],
            diagnosis_entities=[],
            patient_info={},
            allergy_info=["头孢菌素"],
            parse_warnings=[]
        )

        conditions = self.engine.infer_boundary_conditions(structured)
        allergy = [c for c in conditions if c.condition_type == "contraindication" and c.trigger_source == "inference"]
        assert len(allergy) >= 1


class TestConvenienceFunctions:
    """测试便捷函数"""

    def test_parse_clinical_text_function(self):
        """测试parse_clinical_text便捷函数"""
        result = parse_clinical_text("患者使用阿司匹林")
        assert isinstance(result, ClinicalTextStructured)
        assert result.raw_text == "患者使用阿司匹林"

    def test_infer_boundary_conditions_function(self):
        """测试infer_boundary_conditions便捷函数"""
        structured = ClinicalTextStructured(
            raw_text="测试",
            drug_entities=[],
            diagnosis_entities=[],
            patient_info={},
            allergy_info=[],
            parse_warnings=[]
        )
        conditions = infer_boundary_conditions(structured)
        assert isinstance(conditions, list)
        assert len(conditions) >= 1


class TestDataClasses:
    """测试数据结构"""

    def test_drug_entity_creation(self):
        """测试DrugEntity创建"""
        entity = DrugEntity(
            text="阿司匹林",
            entity_type=DrugEntityType.GENERIC_NAME,
            normalized="阿司匹林",
            position=(0, 3)
        )
        assert entity.text == "阿司匹林"
        assert entity.entity_type == DrugEntityType.GENERIC_NAME

    def test_diagnosis_entity_creation(self):
        """测试DiagnosisEntity创建"""
        entity = DiagnosisEntity(
            text="高血压",
            icd_code="I10",
            category="cardiovascular"
        )
        assert entity.text == "高血压"
        assert entity.icd_code == "I10"

    def test_boundary_condition_creation(self):
        """测试BoundaryCondition创建"""
        condition = BoundaryCondition(
            condition_type="contraindication",
            severity="severe",
            trigger_source="inference",
            description="测试禁忌症",
            reasoning_chain=["步骤1：识别药品", "步骤2：发现禁忌"],
            confidence=0.8,
            related_drugs=["药物A"],
            evidence=["文本中存在禁忌关键词"]
        )
        assert condition.condition_type == "contraindication"
        assert condition.confidence == 0.8
        assert len(condition.reasoning_chain) == 2


if __name__ == "__main__":
    pytest.main([__file__, "-v"])