"""
跨系统链路模拟器 (M7)
模拟HIS—药房—医保三节点的规则衔接，检测跨系统规则冲突
"""

from dataclasses import dataclass, field
from typing import List, Dict, Any, Optional, Set
from enum import Enum

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from src.sandbox_replay.prescription_loader import Prescription


class NodeType(Enum):
    """系统节点类型"""
    HIS = "his"
    PHARMACY = "pharmacy"
    INSURANCE = "insurance"


class ConflictType(Enum):
    """冲突类型"""
    RULE_MISMATCH = "rule_mismatch"           # 规则不一致
    TIMING_CONFLICT = "timing_conflict"      # 时序冲突
    DATA_INCONSISTENCY = "data_inconsistency"  # 数据不一致
    AUTHORIZATION_CONFLICT = "authorization_conflict"  # 授权冲突
    STATE_CONFLICT = "state_conflict"        # 状态冲突


@dataclass
class RuleCheckResult:
    """规则检查结果"""
    node: str
    prescription_id: str
    drug_code: str
    rule_id: str
    check_type: str
    result: str  # pass / warning / block
    message: str
    severity: str
    timestamp: str


@dataclass
class CrossSystemConflict:
    """跨系统规则冲突"""
    conflict_id: str
    conflict_type: ConflictType
    involved_nodes: List[str]
    drug_codes: List[str]
    prescription_id: Optional[str]
    description: str
    reason: str
    severity: str
    affected_prescriptions: List[str]
    resolution_suggestion: str

    def to_dict(self) -> Dict[str, Any]:
        return {
            "conflict_id": self.conflict_id,
            "conflict_type": self.conflict_type.value,
            "involved_nodes": self.involved_nodes,
            "drug_codes": self.drug_codes,
            "prescription_id": self.prescription_id,
            "description": self.description,
            "reason": self.reason,
            "severity": self.severity,
            "affected_prescriptions": self.affected_prescriptions,
            "resolution_suggestion": self.resolution_suggestion,
        }


@dataclass
class NodeSimulationResult:
    """节点模拟结果"""
    node_type: NodeType
    prescription_id: str
    drug_code: str
    check_results: List[RuleCheckResult]
    warnings: List[str]
    blocks: List[str]
    audit_trail: List[Dict[str, Any]]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "node_type": self.node_type.value,
            "prescription_id": self.prescription_id,
            "drug_code": self.drug_code,
            "check_results": [
                {
                    "node": r.node,
                    "prescription_id": r.prescription_id,
                    "drug_code": r.drug_code,
                    "rule_id": r.rule_id,
                    "check_type": r.check_type,
                    "result": r.result,
                    "message": r.message,
                    "severity": r.severity,
                    "timestamp": r.timestamp,
                }
                for r in self.check_results
            ],
            "warnings": self.warnings,
            "blocks": self.blocks,
            "audit_trail": self.audit_trail,
        }


class HISSimulator:
    """
    HIS（医院信息系统）模拟器
    模拟HIS处方录入节点的规则校验
    """

    def __init__(self, ddi_rules: List[Dict[str, Any]], contraindication_rules: List[Dict[str, Any]]):
        """
        初始化HIS模拟器

        Args:
            ddi_rules: DDI规则列表
            contraindication_rules: 禁忌症规则列表
        """
        self.ddi_rules = ddi_rules
        self.contraindication_rules = contraindication_rules
        self._drug_rule_index: Dict[str, List[Dict[str, Any]]] = {}
        self._build_drug_index()

    def _build_drug_index(self) -> None:
        """构建药品规则索引"""
        for rule in self.contraindication_rules:
            drug_code = rule.get('drug_code', '')
            if drug_code:
                if drug_code not in self._drug_rule_index:
                    self._drug_rule_index[drug_code] = []
                self._drug_rule_index[drug_code].append(rule)

    def simulate(self, prescription: Prescription) -> NodeSimulationResult:
        """
        模拟HIS节点规则校验

        Args:
            prescription: 处方对象

        Returns:
            节点模拟结果
        """
        from datetime import datetime
        check_results = []
        warnings = []
        blocks = []

        drug_codes = [drug.get("drug_code") or drug.get("code") for drug in prescription.drugs]
        drug_codes = [c for c in drug_codes if c]

        # 禁忌症检查
        for drug_code in drug_codes:
            ci_rules = self._drug_rule_index.get(drug_code, [])
            for rule in ci_rules:
                check_result = RuleCheckResult(
                    node=NodeType.HIS.value,
                    prescription_id=prescription.prescription_id,
                    drug_code=drug_code,
                    rule_id=rule.get('id', ''),
                    check_type='contraindication',
                    result='block' if rule.get('severity') == 'critical' else 'warning',
                    message=rule.get('description', ''),
                    severity=rule.get('severity', 'moderate'),
                    timestamp=datetime.now().isoformat(),
                )
                check_results.append(check_result)
                if rule.get('severity') == 'critical':
                    blocks.append(f"CI:{rule.get('id')} - {rule.get('description')}")
                else:
                    warnings.append(f"CI:{rule.get('id')} - {rule.get('description')}")

        # DDI检查（只做提示，不过滤）
        for i, drug1 in enumerate(drug_codes):
            for drug2 in drug_codes[i + 1:]:
                for rule in self.ddi_rules:
                    rule_pair = rule.get('drug_pair', [])
                    if len(rule_pair) == 2 and drug1 in rule_pair and drug2 in rule_pair:
                        check_result = RuleCheckResult(
                            node=NodeType.HIS.value,
                            prescription_id=prescription.prescription_id,
                            drug_code=f"{drug1}+{drug2}",
                            rule_id=rule.get('id', ''),
                            check_type='ddi',
                            result='warning',
                            message=rule.get('description', ''),
                            severity=rule.get('severity', 'moderate'),
                            timestamp=datetime.now().isoformat(),
                        )
                        check_results.append(check_result)
                        warnings.append(f"DDI:{rule.get('id')} - {rule.get('description')}")

        audit_trail = [
            {
                "action": "his_check",
                "timestamp": datetime.now().isoformat(),
                "drugs_checked": len(drug_codes),
                "warnings": len(warnings),
                "blocks": len(blocks),
            }
        ]

        return NodeSimulationResult(
            node_type=NodeType.HIS,
            prescription_id=prescription.prescription_id,
            drug_code=",".join(drug_codes),
            check_results=check_results,
            warnings=warnings,
            blocks=blocks,
            audit_trail=audit_trail,
        )


class PharmacySimulator:
    """
    药房审核模拟器
    模拟药房审核节点的规则校验
    """

    def __init__(self, indication_rules: List[Dict[str, Any]], cumulative_rules: List[Dict[str, Any]]):
        """
        初始化药房模拟器

        Args:
            indication_rules: 适应症规则列表
            cumulative_rules: 累计用量规则列表
        """
        self.indication_rules = indication_rules
        self.cumulative_rules = cumulative_rules
        self._indication_index: Dict[str, List[Dict[str, Any]]] = {}
        self._cumulative_index: Dict[str, List[Dict[str, Any]]] = {}
        self._build_indexes()

    def _build_indexes(self) -> None:
        """构建索引"""
        for rule in self.indication_rules:
            drug_code = rule.get('drug_code', '')
            if drug_code:
                if drug_code not in self._indication_index:
                    self._indication_index[drug_code] = []
                self._indication_index[drug_code].append(rule)

        for rule in self.cumulative_rules:
            drug_code = rule.get('drug_code', '')
            if drug_code:
                if drug_code not in self._cumulative_index:
                    self._cumulative_index[drug_code] = []
                self._cumulative_index[drug_code].append(rule)

    def simulate(self, prescription: Prescription) -> NodeSimulationResult:
        """
        模拟药房审核节点规则校验

        Args:
            prescription: 处方对象

        Returns:
            节点模拟结果
        """
        from datetime import datetime
        check_results = []
        warnings = []
        blocks = []

        diagnosis = prescription.diagnosis_text or ""

        for drug in prescription.drugs:
            drug_code = drug.get("drug_code") or drug.get("code")
            if not drug_code:
                continue

            # 适应症检查
            ind_rules = self._indication_index.get(drug_code, [])
            for rule in ind_rules:
                indications = rule.get('indications', [])
                matched = False
                for ind in indications:
                    pattern = ind.get('diagnosis_pattern', '')
                    match_type = ind.get('match_type', 'exact')
                    if match_type == 'exact' and pattern in diagnosis:
                        matched = True
                        break
                    elif match_type == 'fuzzy' and pattern.lower() in diagnosis.lower():
                        matched = True
                        break

                check_result = RuleCheckResult(
                    node=NodeType.PHARMACY.value,
                    prescription_id=prescription.prescription_id,
                    drug_code=drug_code,
                    rule_id=rule.get('id', ''),
                    check_type='indication',
                    result='pass' if matched else 'warning',
                    message=f"适应症{'匹配' if matched else '不匹配'}: {rule.get('description', '')}",
                    severity='mild' if matched else rule.get('severity', 'moderate'),
                    timestamp=datetime.now().isoformat(),
                )
                check_results.append(check_result)
                if not matched:
                    warnings.append(f"IND:{rule.get('id')} - 适应症不符")

            # 累计用量检查（药房能看到患者历史）
            cum_rules = self._cumulative_index.get(drug_code, [])
            for rule in cum_rules:
                threshold = rule.get('threshold', float('inf'))
                current_dosage = drug.get('dosage', 0)

                check_result = RuleCheckResult(
                    node=NodeType.PHARMACY.value,
                    prescription_id=prescription.prescription_id,
                    drug_code=drug_code,
                    rule_id=rule.get('id', ''),
                    check_type='cumulative',
                    result='warning' if current_dosage > threshold * 0.8 else 'pass',
                    message=f"累计用量检查: {current_dosage}{drug.get('unit', 'mg')} vs {threshold}",
                    severity=rule.get('severity', 'moderate'),
                    timestamp=datetime.now().isoformat(),
                )
                check_results.append(check_result)
                if current_dosage > threshold:
                    warnings.append(f"CUM:{rule.get('id')} - 累计用量超限")

        audit_trail = [
            {
                "action": "pharmacy_check",
                "timestamp": datetime.now().isoformat(),
                "drugs_checked": len(prescription.drugs),
                "warnings": len(warnings),
                "blocks": len(blocks),
            }
        ]

        return NodeSimulationResult(
            node_type=NodeType.PHARMACY,
            prescription_id=prescription.prescription_id,
            drug_code=",".join([d.get("drug_code") or d.get("code", "") for d in prescription.drugs]),
            check_results=check_results,
            warnings=warnings,
            blocks=blocks,
            audit_trail=audit_trail,
        )


class InsuranceSimulator:
    """
    医保结算模拟器
    模拟医保结算节点的规则校验
    """

    def __init__(self, ddi_rules: List[Dict[str, Any]], cumulative_rules: List[Dict[str, Any]]):
        """
        初始化医保模拟器

        Args:
            ddi_rules: DDI规则列表
            cumulative_rules: 累计用量规则列表
        """
        self.ddi_rules = ddi_rules
        self.cumulative_rules = cumulative_rules
        self._ddi_pair_index: Dict[str, List[Dict[str, Any]]] = {}
        self._cumulative_index: Dict[str, List[Dict[str, Any]]] = {}
        self._build_indexes()

    def _build_indexes(self) -> None:
        """构建索引"""
        for rule in self.ddi_rules:
            drug_pair = rule.get('drug_pair', [])
            if len(drug_pair) == 2:
                key = f"{drug_pair[0]}|{drug_pair[1]}"
                key_rev = f"{drug_pair[1]}|{drug_pair[0]}"
                self._ddi_pair_index[key] = self._ddi_pair_index.get(key, [])
                self._ddi_pair_index[key].append(rule)
                self._ddi_pair_index[key_rev] = self._ddi_pair_index.get(key_rev, [])
                self._ddi_pair_index[key_rev].append(rule)

        for rule in self.cumulative_rules:
            drug_code = rule.get('drug_code', '')
            if drug_code:
                if drug_code not in self._cumulative_index:
                    self._cumulative_index[drug_code] = []
                self._cumulative_index[drug_code].append(rule)

    def simulate(self, prescription: Prescription) -> NodeSimulationResult:
        """
        模拟医保结算节点规则校验

        Args:
            prescription: 处方对象

        Returns:
            节点模拟结果
        """
        from datetime import datetime
        check_results = []
        warnings = []
        blocks = []

        drug_codes = [drug.get("drug_code") or drug.get("code") for drug in prescription.drugs]
        drug_codes = [c for c in drug_codes if c]

        # DDI检查（医保关注严重相互作用）
        for i, drug1 in enumerate(drug_codes):
            for drug2 in drug_codes[i + 1:]:
                key = f"{drug1}|{drug2}"
                matched_rules = self._ddi_pair_index.get(key, [])
                for rule in matched_rules:
                    severity = rule.get('severity', 'moderate')
                    check_result = RuleCheckResult(
                        node=NodeType.INSURANCE.value,
                        prescription_id=prescription.prescription_id,
                        drug_code=f"{drug1}+{drug2}",
                        rule_id=rule.get('id', ''),
                        check_type='ddi_insurance',
                        result='block' if severity in ('severe', 'critical') else 'pass',
                        message=rule.get('description', ''),
                        severity=severity,
                        timestamp=datetime.now().isoformat(),
                    )
                    check_results.append(check_result)
                    if severity in ('severe', 'critical'):
                        blocks.append(f"DDI:{rule.get('id')} - {rule.get('description')}")

        # 累计用量超限检查（医保重点关注）
        for drug in prescription.drugs:
            drug_code = drug.get("drug_code") or drug.get("code")
            if not drug_code:
                continue

            cum_rules = self._cumulative_index.get(drug_code, [])
            for rule in cum_rules:
                threshold = rule.get('threshold', float('inf'))
                severity = rule.get('severity', 'moderate')
                check_result = RuleCheckResult(
                    node=NodeType.INSURANCE.value,
                    prescription_id=prescription.prescription_id,
                    drug_code=drug_code,
                    rule_id=rule.get('id', ''),
                    check_type='cumulative_insurance',
                    result='block' if severity in ('severe', 'critical') else 'pass',
                    message=f"医保累计用量超限检查: {drug.get('dosage', 0)} vs {threshold}",
                    severity=severity,
                    timestamp=datetime.now().isoformat(),
                )
                check_results.append(check_result)
                if severity in ('severe', 'critical'):
                    blocks.append(f"CUM:{rule.get('id')} - 累计用量严重超限")

        audit_trail = [
            {
                "action": "insurance_check",
                "timestamp": datetime.now().isoformat(),
                "drugs_checked": len(drug_codes),
                "warnings": len(warnings),
                "blocks": len(blocks),
            }
        ]

        return NodeSimulationResult(
            node_type=NodeType.INSURANCE,
            prescription_id=prescription.prescription_id,
            drug_code=",".join(drug_codes),
            check_results=check_results,
            warnings=warnings,
            blocks=blocks,
            audit_trail=audit_trail,
        )


class CrossSystemLinkageSimulator:
    """
    跨系统链路模拟器
    模拟HIS—药房—医保三节点的规则衔接，检测跨系统规则冲突
    """

    def __init__(
        self,
        his_simulator: HISSimulator,
        pharmacy_simulator: PharmacySimulator,
        insurance_simulator: InsuranceSimulator,
    ):
        """
        初始化跨系统链路模拟器

        Args:
            his_simulator: HIS模拟器
            pharmacy_simulator: 药房模拟器
            insurance_simulator: 医保模拟器
        """
        self.his_simulator = his_simulator
        self.pharmacy_simulator = pharmacy_simulator
        self.insurance_simulator = insurance_simulator
        self._conflict_counter = 0

    def simulate_linkage(self, prescription: Prescription) -> Dict[str, Any]:
        """
        模拟三节点链路

        Args:
            prescription: 处方对象

        Returns:
            包含三节点模拟结果的字典
        """
        his_result = self.his_simulator.simulate(prescription)
        pharmacy_result = self.pharmacy_simulator.simulate(prescription)
        insurance_result = self.insurance_simulator.simulate(prescription)

        # 检测跨节点冲突
        conflicts = self._detect_cross_node_conflicts(
            prescription, his_result, pharmacy_result, insurance_result
        )

        return {
            "prescription_id": prescription.prescription_id,
            "his_result": his_result.to_dict(),
            "pharmacy_result": pharmacy_result.to_dict(),
            "insurance_result": insurance_result.to_dict(),
            "cross_node_conflicts": [c.to_dict() for c in conflicts],
            "has_conflicts": len(conflicts) > 0,
        }

    def _detect_cross_node_conflicts(
        self,
        prescription: Prescription,
        his_result: NodeSimulationResult,
        pharmacy_result: NodeSimulationResult,
        insurance_result: NodeSimulationResult,
    ) -> List[CrossSystemConflict]:
        """检测跨节点规则冲突"""
        conflicts = []

        # 提取各节点的信息
        his_blocks = set(his_result.blocks)
        pharmacy_blocks = set(pharmacy_result.blocks)
        insurance_blocks = set(insurance_result.blocks)

        his_warnings = set(his_result.warnings)
        pharmacy_warnings = set(pharmacy_result.warnings)
        insurance_warnings = set(insurance_result.warnings)

        # 检测HIS阻塞但药房/医保通过的情况
        for block in his_blocks:
            rule_id = block.split(":")[1] if ":" in block else ""
            # 药房通过
            if not pharmacy_blocks and not pharmacy_warnings:
                self._conflict_counter += 1
                conflicts.append(CrossSystemConflict(
                    conflict_id=f"CONF-{self._conflict_counter:04d}",
                    conflict_type=ConflictType.RULE_MISMATCH,
                    involved_nodes=[NodeType.HIS.value, NodeType.PHARMACY.value],
                    drug_codes=[],
                    prescription_id=prescription.prescription_id,
                    description="HIS节点阻塞，但药房审核通过",
                    reason="HIS与药房规则执行逻辑不一致，可能导致HIS拒绝的处方在药房被放行",
                    severity="high",
                    affected_prescriptions=[prescription.prescription_id],
                    resolution_suggestion="统一HIS与药房的规则执行逻辑，确保一致性",
                ))

            # 医保通过
            if not insurance_blocks and not insurance_warnings:
                self._conflict_counter += 1
                conflicts.append(CrossSystemConflict(
                    conflict_id=f"CONF-{self._conflict_counter:04d}",
                    conflict_type=ConflictType.RULE_MISMATCH,
                    involved_nodes=[NodeType.HIS.value, NodeType.INSURANCE.value],
                    drug_codes=[],
                    prescription_id=prescription.prescription_id,
                    description="HIS节点阻塞，但医保结算通过",
                    reason="HIS与医保规则执行逻辑不一致，可能导致合规问题",
                    severity="high",
                    affected_prescriptions=[prescription.prescription_id],
                    resolution_suggestion="统一HIS与医保的规则执行逻辑",
                ))

        # 检测药房阻塞但医保通过的情况
        for block in pharmacy_blocks:
            if not insurance_blocks and not insurance_warnings:
                self._conflict_counter += 1
                conflicts.append(CrossSystemConflict(
                    conflict_id=f"CONF-{self._conflict_counter:04d}",
                    conflict_type=ConflictType.RULE_MISMATCH,
                    involved_nodes=[NodeType.PHARMACY.value, NodeType.INSURANCE.value],
                    drug_codes=[],
                    prescription_id=prescription.prescription_id,
                    description="药房审核阻塞，但医保结算通过",
                    reason="药房与医保规则执行逻辑不一致",
                    severity="medium",
                    affected_prescriptions=[prescription.prescription_id],
                    resolution_suggestion="协调药房与医保的规则标准",
                ))

        # 检测严重程度不一致
        his_severe_rules = {w.split(":")[1] for w in his_warnings if ":" in w and "severe" in w.lower()}
        pharmacy_severe_rules = {w.split(":")[1] for w in pharmacy_warnings if ":" in w and "severe" in w.lower()}
        insurance_severe_rules = {w.split(":")[1] for w in insurance_warnings if ":" in w and "severe" in w.lower()}

        severe_diff = his_severe_rules.symmetric_difference(pharmacy_severe_rules)
        if severe_diff:
            self._conflict_counter += 1
            conflicts.append(CrossSystemConflict(
                conflict_id=f"CONF-{self._conflict_counter:04d}",
                conflict_type=ConflictType.SEVERITY_MISMATCH if hasattr(ConflictType, 'SEVERITY_MISMATCH') else ConflictType.RULE_MISMATCH,
                involved_nodes=[
                    NodeType.HIS.value,
                    NodeType.PHARMACY.value,
                    NodeType.INSURANCE.value,
                ],
                drug_codes=[],
                prescription_id=prescription.prescription_id,
                description="三节点对严重规则的判定不一致",
                reason=f"不同节点对严重程度判定存在差异: HIS={his_severe_rules}, Pharmacy={pharmacy_severe_rules}, Insurance={insurance_severe_rules}",
                severity="medium",
                affected_prescriptions=[prescription.prescription_id],
                resolution_suggestion="统一各节点对严重规则的判定标准",
            ))

        return conflicts

    def simulate_batch(
        self,
        prescriptions: List[Prescription],
        progress_callback=None,
    ) -> Dict[str, Any]:
        """
        批量模拟跨系统链路

        Args:
            prescriptions: 处方列表
            progress_callback: 进度回调函数

        Returns:
            批量模拟结果统计
        """
        results = []
        total_conflicts = 0
        total_prescriptions = len(prescriptions)

        for idx, prescription in enumerate(prescriptions):
            result = self.simulate_linkage(prescription)
            results.append(result)
            if result["has_conflicts"]:
                total_conflicts += len(result["cross_node_conflicts"])

            if progress_callback:
                progress_callback(idx + 1, total_prescriptions)

        return {
            "total_prescriptions": total_prescriptions,
            "prescriptions_with_conflicts": sum(1 for r in results if r["has_conflicts"]),
            "total_conflicts": total_conflicts,
            "conflict_rate": total_conflicts / total_prescriptions if total_prescriptions > 0 else 0,
            "results": results,
        }