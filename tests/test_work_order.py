"""
Unit tests for Work Order Generator (Task 16)
"""

import pytest
from datetime import datetime
from src.human_review_trigger import (
    WorkOrderStatus,
    TriggerType,
    SeverityLevel,
    WorkOrder,
    WorkOrderGenerator,
)


class TestWorkOrderGenerator:
    """Test WorkOrderGenerator class."""

    def setup_method(self):
        self.generator = WorkOrderGenerator()

    def test_generate_id_increments(self):
        id1 = self.generator.generate_id()
        id2 = self.generator.generate_id()
        assert id1 != id2
        assert id1 < id2

    def test_generate_id_format(self):
        wo_id = self.generator.generate_id()
        assert wo_id.startswith("WO-")
        assert len(wo_id.split("-")) == 3

    def test_route_to_handler_pharmacist(self):
        assert self.generator.route_to_handler(TriggerType.CONTRAINDICATION) == "pharmacist"
        assert self.generator.route_to_handler(TriggerType.DDI) == "pharmacist"

    def test_route_to_handler_prescriber(self):
        assert self.generator.route_to_handler(TriggerType.CUMULATIVE) == "prescriber"
        assert self.generator.route_to_handler(TriggerType.INDICATION) == "prescriber"

    def test_route_to_handler_chief_pharmacist(self):
        assert self.generator.route_to_handler(TriggerType.LLM_FLAG) == "chief_pharmacist"

    def test_route_to_handler_medical_director(self):
        assert self.generator.route_to_handler(TriggerType.ARBITER_REVIEW) == "medical_director"

    def test_create_work_order_basic(self):
        wo = self.generator.create_work_order(
            prescription_id="RX001",
            patient_id="P001",
            drugs=["Aspirin", "Warfarin"],
            trigger_type=TriggerType.DDI,
            trigger_conditions=["DDI between Aspirin and Warfarin"],
            severity=SeverityLevel.SEVERE,
            ai_suggestion="Consider reducing Warfarin dose",
        )
        assert wo.id.startswith("WO-")
        assert wo.prescription_id == "RX001"
        assert wo.patient_id == "P001"
        assert wo.drugs == ["Aspirin", "Warfarin"]
        assert wo.trigger_type == TriggerType.DDI
        assert wo.status == WorkOrderStatus.CREATED
        assert wo.assigned_to == "pharmacist"

    def test_create_work_order_routing(self):
        wo = self.generator.create_work_order(
            prescription_id="RX002",
            patient_id="P002",
            drugs=["DrugA"],
            trigger_type=TriggerType.CUMULATIVE,
            trigger_conditions=["Cumulative dose exceeded"],
            severity=SeverityLevel.MODERATE,
            ai_suggestion="Review dosage",
        )
        assert wo.assigned_to == "prescriber"

    def test_create_work_order_timestamp(self):
        before = datetime.now()
        wo = self.generator.create_work_order(
            prescription_id="RX003",
            patient_id="P003",
            drugs=["DrugX"],
            trigger_type=TriggerType.CONTRAINDICATION,
            trigger_conditions=["Contraindication detected"],
            severity=SeverityLevel.CRITICAL,
            ai_suggestion="Hold prescription",
        )
        after = datetime.now()
        assert before <= wo.created_at <= after
        assert wo.updated_at == wo.created_at


class TestWorkOrderStatusMachine:
    """Test work order status state machine."""

    def setup_method(self):
        self.generator = WorkOrderGenerator()

    def test_next_status_created_to_assigned(self):
        result = self.generator.next_status(WorkOrderStatus.CREATED, "assign")
        assert result == WorkOrderStatus.ASSIGNED

    def test_next_status_assigned_to_processing(self):
        result = self.generator.next_status(WorkOrderStatus.ASSIGNED, "start")
        assert result == WorkOrderStatus.PROCESSING

    def test_next_status_processing_to_resolved(self):
        result = self.generator.next_status(WorkOrderStatus.PROCESSING, "resolve")
        assert result == WorkOrderStatus.RESOLVED

    def test_next_status_resolved_to_closed(self):
        result = self.generator.next_status(WorkOrderStatus.RESOLVED, "close")
        assert result == WorkOrderStatus.CLOSED

    def test_next_status_closed_reopen(self):
        result = self.generator.next_status(WorkOrderStatus.CLOSED, "reopen")
        assert result == WorkOrderStatus.CREATED

    def test_next_status_invalid_transition(self):
        result = self.generator.next_status(WorkOrderStatus.CREATED, "resolve")
        assert result is None

    def test_can_transition_valid(self):
        assert self.generator.can_transition(WorkOrderStatus.CREATED, WorkOrderStatus.ASSIGNED)
        assert self.generator.can_transition(WorkOrderStatus.ASSIGNED, WorkOrderStatus.PROCESSING)
        assert self.generator.can_transition(WorkOrderStatus.PROCESSING, WorkOrderStatus.RESOLVED)
        assert self.generator.can_transition(WorkOrderStatus.RESOLVED, WorkOrderStatus.CLOSED)

    def test_can_transition_invalid(self):
        assert not self.generator.can_transition(WorkOrderStatus.CREATED, WorkOrderStatus.CLOSED)
        assert not self.generator.can_transition(WorkOrderStatus.CLOSED, WorkOrderStatus.PROCESSING)


class TestWorkOrderDataClass:
    """Test WorkOrder dataclass."""

    def test_to_dict(self):
        now = datetime.now()
        wo = WorkOrder(
            id="WO-20260529-000001",
            prescription_id="RX001",
            patient_id="P001",
            drugs=["DrugA", "DrugB"],
            trigger_type=TriggerType.DDI,
            trigger_conditions=["DDI rule 1"],
            severity=SeverityLevel.SEVERE,
            ai_suggestion="Reduce dosage",
            status=WorkOrderStatus.CREATED,
            created_at=now,
            updated_at=now,
        )
        d = wo.to_dict()
        assert d["id"] == "WO-20260529-000001"
        assert d["prescription_id"] == "RX001"
        assert d["trigger_type"] == "ddi"
        assert d["severity"] == "severe"
        assert d["status"] == "created"
        assert d["assigned_to"] is None

    def test_work_order_created_with_all_fields(self):
        now = datetime.now()
        wo = WorkOrder(
            id="WO-20260529-000002",
            prescription_id="RX002",
            patient_id="P002",
            drugs=["DrugC"],
            trigger_type=TriggerType.CUMULATIVE,
            trigger_conditions=["Threshold exceeded"],
            severity=SeverityLevel.MODERATE,
            ai_suggestion="Review needed",
            status=WorkOrderStatus.ASSIGNED,
            created_at=now,
            updated_at=now,
            assigned_to="prescriber",
        )
        assert wo.assigned_to == "prescriber"
        assert wo.status == WorkOrderStatus.ASSIGNED