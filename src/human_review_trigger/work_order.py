"""
M6 - Human Review Trigger: Work Order State Machine
"""

from enum import Enum
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional


class WorkOrderStatus(Enum):
    CREATED = "created"
    ASSIGNED = "assigned"
    PROCESSING = "processing"
    RESOLVED = "resolved"
    CLOSED = "closed"


class TriggerType(Enum):
    CONTRAINDICATION = "contraindication"
    DDI = "ddi"
    CUMULATIVE = "cumulative"
    INDICATION = "indication"
    LLM_FLAG = "llm_flag"
    ARBITER_REVIEW = "arbiter_review"


class SeverityLevel(Enum):
    MILD = "mild"
    MODERATE = "moderate"
    SEVERE = "severe"
    CRITICAL = "critical"


@dataclass
class WorkOrder:
    id: str
    prescription_id: str
    patient_id: str
    drugs: list[str]
    trigger_type: TriggerType
    trigger_conditions: list[str]
    severity: SeverityLevel
    ai_suggestion: str
    status: WorkOrderStatus
    created_at: datetime
    updated_at: datetime
    assigned_to: Optional[str] = None
    resolved_at: Optional[datetime] = None
    resolution_note: Optional[str] = None

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "prescription_id": self.prescription_id,
            "patient_id": self.patient_id,
            "drugs": self.drugs,
            "trigger_type": self.trigger_type.value,
            "trigger_conditions": self.trigger_conditions,
            "severity": self.severity.value,
            "ai_suggestion": self.ai_suggestion,
            "status": self.status.value,
            "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat(),
            "assigned_to": self.assigned_to,
            "resolved_at": self.resolved_at.isoformat() if self.resolved_at else None,
            "resolution_note": self.resolution_note,
        }


@dataclass
class WorkOrderGenerator:
    """
    Generates human review work orders when boundary is triggered.
    Routes to appropriate handler based on trigger type.
    """

    _counter: int = field(default=0, init=False)

    def generate_id(self) -> str:
        self._counter += 1
        return f"WO-{datetime.now().strftime('%Y%m%d')}-{self._counter:06d}"

    def route_to_handler(self, trigger_type: TriggerType) -> str:
        """Route to appropriate handler based on trigger type."""
        routing = {
            TriggerType.CONTRAINDICATION: "pharmacist",
            TriggerType.DDI: "pharmacist",
            TriggerType.CUMULATIVE: "prescriber",
            TriggerType.INDICATION: "prescriber",
            TriggerType.LLM_FLAG: "chief_pharmacist",
            TriggerType.ARBITER_REVIEW: "medical_director",
        }
        return routing.get(trigger_type, "pharmacist")

    def create_work_order(
        self,
        prescription_id: str,
        patient_id: str,
        drugs: list[str],
        trigger_type: TriggerType,
        trigger_conditions: list[str],
        severity: SeverityLevel,
        ai_suggestion: str,
    ) -> WorkOrder:
        """Create a new work order with state machine initialized."""
        now = datetime.now()
        routed_to = self.route_to_handler(trigger_type)

        return WorkOrder(
            id=self.generate_id(),
            prescription_id=prescription_id,
            patient_id=patient_id,
            drugs=drugs,
            trigger_type=trigger_type,
            trigger_conditions=trigger_conditions,
            severity=severity,
            ai_suggestion=ai_suggestion,
            status=WorkOrderStatus.CREATED,
            created_at=now,
            updated_at=now,
            assigned_to=routed_to,
        )

    def next_status(self, current: WorkOrderStatus, action: str) -> Optional[WorkOrderStatus]:
        """Determine next status based on current status and action."""
        transitions = {
            (WorkOrderStatus.CREATED, "assign"): WorkOrderStatus.ASSIGNED,
            (WorkOrderStatus.ASSIGNED, "start"): WorkOrderStatus.PROCESSING,
            (WorkOrderStatus.PROCESSING, "resolve"): WorkOrderStatus.RESOLVED,
            (WorkOrderStatus.RESOLVED, "close"): WorkOrderStatus.CLOSED,
            (WorkOrderStatus.CLOSED, "reopen"): WorkOrderStatus.CREATED,
        }
        return transitions.get((current, action))

    def can_transition(self, current: WorkOrderStatus, target: WorkOrderStatus) -> bool:
        """Check if transition is valid."""
        valid_transitions = {
            WorkOrderStatus.CREATED: [WorkOrderStatus.ASSIGNED],
            WorkOrderStatus.ASSIGNED: [WorkOrderStatus.PROCESSING, WorkOrderStatus.CLOSED],
            WorkOrderStatus.PROCESSING: [WorkOrderStatus.RESOLVED, WorkOrderStatus.ASSIGNED],
            WorkOrderStatus.RESOLVED: [WorkOrderStatus.CLOSED, WorkOrderStatus.PROCESSING],
            WorkOrderStatus.CLOSED: [WorkOrderStatus.CREATED],
        }
        return target in valid_transitions.get(current, [])