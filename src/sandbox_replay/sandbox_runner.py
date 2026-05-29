"""
AI审方沙箱运行器
在隔离环境中重放AI审方流程
"""
from dataclasses import dataclass, field
from typing import List, Dict, Any, Optional, Callable
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ..rule_executor import DDIRuleEngine, CumulativeRuleEngine, IndicationRuleEngine
    from ..llm_judgement import ClinicalTextParser, BoundaryInferenceEngine
    from ..arbiter import ArbiterConfig

from ..rule_executor.ddi_engine import DDICheckResult
from ..rule_executor.cumulative_engine import CumulativeCheckResult
from ..rule_executor.indication_engine import IndicationCheckResult


@dataclass
class SandboxResult:
    """沙箱执行结果"""
    prescription_id: str
    replay_result: Dict[str, Any]
    boundary_hits: List[str]
    ddi_results: List[Dict[str, Any]]
    cumulative_results: List[Dict[str, Any]]
    indication_results: List[Dict[str, Any]]
    llm_review_text: Optional[str] = None
    arbiter_decision: Optional[str] = None
    human_review_triggered: bool = False
    comparison_with_original: Optional[Dict[str, Any]] = None

    def to_dict(self) -> Dict[str, Any]:
        """转换为字典"""
        return {
            "prescription_id": self.prescription_id,
            "replay_result": self.replay_result,
            "boundary_hits": self.boundary_hits,
            "ddi_results": self.ddi_results,
            "cumulative_results": self.cumulative_results,
            "indication_results": self.indication_results,
            "llm_review_text": self.llm_review_text,
            "arbiter_decision": self.arbiter_decision,
            "human_review_triggered": self.human_review_triggered,
            "comparison_with_original": self.comparison_with_original,
        }


class SandboxRunner:
    """沙箱运行器"""

    def __init__(
        self,
        ddi_engine: Optional["DDIRuleEngine"] = None,
        cumulative_engine: Optional["CumulativeRuleEngine"] = None,
        indication_engine: Optional["IndicationRuleEngine"] = None,
        clinical_parser: Optional["ClinicalTextParser"] = None,
        boundary_inference: Optional["BoundaryInferenceEngine"] = None,
        arbiter_config: Optional["ArbiterConfig"] = None,
        llm_gateway=None,
    ):
        """
        初始化沙箱运行器

        Args:
            ddi_engine: DDI规则引擎
            cumulative_engine: 累计用量规则引擎
            indication_engine: 适应症规则引擎
            clinical_parser: 临床文本解析器
            boundary_inference: 边界推理引擎
            arbiter_config: 仲裁配置
            llm_gateway: LLM网关
        """
        self.ddi_engine = ddi_engine
        self.cumulative_engine = cumulative_engine
        self.indication_engine = indication_engine
        self.clinical_parser = clinical_parser
        self.boundary_inference = boundary_inference
        self.arbiter_config = arbiter_config
        self.llm_gateway = llm_gateway

    def run_single(
        self,
        prescription,
        original_result: Optional[Dict[str, Any]] = None,
    ) -> SandboxResult:
        """
        运行单条处方的沙箱验证

        Args:
            prescription: 处方对象
            original_result: 原始AI审方结果（用于对比）

        Returns:
            沙箱执行结果
        """
        from ..llm_judgement import to_structured_review

        prescription_id = prescription.prescription_id
        boundary_hits = []
        ddi_results = []
        cumulative_results = []
        indication_results = []

        # 提取药品列表
        drug_codes = [drug.get("drug_code") or drug.get("code") for drug in prescription.drugs]
        drug_codes = [c for c in drug_codes if c]

        # DDI检查
        if self.ddi_engine and drug_codes:
            try:
                ddi_check = self.ddi_engine.check_ddi(drug_codes)
                for violation in ddi_check.violations:
                    boundary_hits.append(f"DDI:{violation.drug_pair}")
                ddi_results = [
                    {
                        "drug_pair": v.drug_pair,
                        "severity": v.severity.value if hasattr(v.severity, "value") else str(v.severity),
                        "description": v.description,
                    }
                    for v in ddi_check.violations
                ]
            except Exception:
                pass

        # 累计用量检查
        if self.cumulative_engine and prescription.patient_id:
            for drug in prescription.drugs:
                drug_code = drug.get("drug_code") or drug.get("code")
                if not drug_code:
                    continue
                current_dosage = drug.get("dosage", 0)
                try:
                    cumulative_check = self.cumulative_engine.check_cumulative(
                        prescription.patient_id,
                        drug_code,
                        current_dosage,
                        [],
                    )
                    if cumulative_check.violation:
                        boundary_hits.append(f"CUM:{drug_code}")
                    cumulative_results.append({
                        "drug_code": drug_code,
                        "current_dosage": current_dosage,
                        "status": cumulative_check.status,
                        "violation": cumulative_check.violation,
                    })
                except Exception:
                    pass

        # 适应症检查
        if self.indication_engine:
            try:
                indication_results = []
                for drug in prescription.drugs:
                    drug_code = drug.get("drug_code") or drug.get("code")
                    if not drug_code:
                        continue
                    indication_check = self.indication_engine.check_indication(
                        prescription.diagnosis_text,
                        drug_code,
                    )
                    is_compliant = indication_check.is_compliant
                    indication_results.append({
                        "drug_code": drug_code,
                        "is_compliant": is_compliant,
                        "violations": len(indication_check.violations),
                    })
                    if not is_compliant:
                        boundary_hits.append(f"IND:{drug_code}")
            except Exception:
                pass

        # LLM结构化审方
        llm_review_text = None
        if self.clinical_parser and self.boundary_inference:
            try:
                structured = self.clinical_parser.parse_clinical_text(prescription.diagnosis_text)
                inference_result = self.boundary_inference.infer_boundary_conditions(structured)
                if inference_result.triggered_conditions:
                    for cond in inference_result.triggered_conditions:
                        boundary_hits.append(f"LLM:{cond}")
                llm_review_text = str(inference_result)
            except Exception:
                pass

        # 仲裁
        arbiter_decision = None
        human_review_triggered = False
        if boundary_hits:
            human_review_triggered = True
            arbiter_decision = "REQUIRE_HUMAN_REVIEW"

        # 构建结果
        replay_result = {
            "boundary_hits": boundary_hits,
            "ddi_results": ddi_results,
            "cumulative_results": cumulative_results,
            "indication_results": indication_results,
            "llm_review_text": llm_review_text,
        }

        # 与原结果对比
        comparison_with_original = None
        if original_result:
            original_boundary_hits = original_result.get("boundary_hits", [])
            additional_hits = set(boundary_hits) - set(original_boundary_hits)
            missing_hits = set(original_boundary_hits) - set(boundary_hits)
            comparison_with_original = {
                "original_boundary_hits": original_boundary_hits,
                "additional_hits": list(additional_hits),
                "missing_hits": list(missing_hits),
                "is_match": len(additional_hits) == 0 and len(missing_hits) == 0,
            }

        return SandboxResult(
            prescription_id=prescription_id,
            replay_result=replay_result,
            boundary_hits=boundary_hits,
            ddi_results=ddi_results,
            cumulative_results=cumulative_results,
            indication_results=indication_results,
            llm_review_text=llm_review_text,
            arbiter_decision=arbiter_decision,
            human_review_triggered=human_review_triggered,
            comparison_with_original=comparison_with_original,
        )

    def run_batch(
        self,
        prescriptions: List,
        original_results: Optional[Dict[str, Dict[str, Any]]] = None,
        progress_callback: Optional[Callable[[int, int], None]] = None,
    ) -> List[SandboxResult]:
        """
        批量运行沙箱验证

        Args:
            prescriptions: 处方列表
            original_results: 原始AI审方结果字典 {prescription_id: result}
            progress_callback: 进度回调函数 (completed, total)

        Returns:
            沙箱执行结果列表
        """
        results = []
        total = len(prescriptions)

        for idx, prescription in enumerate(prescriptions):
            original_result = None
            if original_results:
                original_result = original_results.get(prescription.prescription_id)

            result = self.run_single(prescription, original_result)
            results.append(result)

            if progress_callback:
                progress_callback(idx + 1, total)

        return results