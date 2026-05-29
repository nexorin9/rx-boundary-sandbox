"""
Unit tests for WorkOrderStore
"""

import os
import tempfile
import pytest
from datetime import datetime, timedelta

from src.human_review_trigger.work_order_store import WorkOrderStore
from src.human_review_trigger.work_order import (
    WorkOrder, WorkOrderStatus, TriggerType, SeverityLevel
)


@pytest.fixture
def temp_db():
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        db_path = f.name
    store = WorkOrderStore(db_path=db_path)
    yield store
    if os.path.exists(db_path):
        os.unlink(db_path)


@pytest.fixture
def sample_work_order() -> WorkOrder:
    return WorkOrder(
        id="WO-20260529-000001",
        prescription_id="RX-EXAMPLE-001",
        patient_id="PT-EXAMPLE-001",
        drugs=["DrugA", "DrugB"],
        trigger_type=TriggerType.DDI,
        trigger_conditions=["DDI: DrugA + DrugB = severe"],
        severity=SeverityLevel.SEVERE,
        ai_suggestion="建议人工复核：严重药物相互作用",
        status=WorkOrderStatus.CREATED,
        created_at=datetime.now(),
        updated_at=datetime.now(),
        assigned_to="pharmacist",
    )


def test_save_and_get_work_order(temp_db, sample_work_order):
    temp_db.save_work_order(sample_work_order)
    fetched = temp_db.get_work_order(sample_work_order.id)
    assert fetched is not None
    assert fetched.id == sample_work_order.id
    assert fetched.prescription_id == sample_work_order.prescription_id
    assert fetched.patient_id == sample_work_order.patient_id
    assert fetched.drugs == sample_work_order.drugs
    assert fetched.trigger_type == sample_work_order.trigger_type
    assert fetched.severity == sample_work_order.severity
    assert fetched.status == WorkOrderStatus.CREATED


def test_list_work_orders_filter_by_status(temp_db, sample_work_order):
    temp_db.save_work_order(sample_work_order)

    # Filter by status
    results = temp_db.list_work_orders(status=WorkOrderStatus.CREATED)
    assert len(results) == 1

    results = temp_db.list_work_orders(status=WorkOrderStatus.RESOLVED)
    assert len(results) == 0


def test_list_work_orders_filter_by_trigger_type(temp_db, sample_work_order):
    temp_db.save_work_order(sample_work_order)

    results = temp_db.list_work_orders(trigger_type=TriggerType.DDI)
    assert len(results) == 1

    results = temp_db.list_work_orders(trigger_type=TriggerType.CONTRAINDICATION)
    assert len(results) == 0


def test_list_work_orders_filter_by_date_range(temp_db, sample_work_order):
    temp_db.save_work_order(sample_work_order)

    now = datetime.now()
    results = temp_db.list_work_orders(
        from_date=now - timedelta(hours=1),
        to_date=now + timedelta(hours=1)
    )
    assert len(results) == 1

    results = temp_db.list_work_orders(
        from_date=now + timedelta(hours=1),
        to_date=now + timedelta(hours=2)
    )
    assert len(results) == 0


def test_update_work_order_status(temp_db, sample_work_order):
    temp_db.save_work_order(sample_work_order)

    updated = temp_db.update_work_order_status(
        sample_work_order.id,
        WorkOrderStatus.ASSIGNED,
        "admin"
    )
    assert updated is not None
    assert updated.status == WorkOrderStatus.ASSIGNED

    fetched = temp_db.get_work_order(sample_work_order.id)
    assert fetched.status == WorkOrderStatus.ASSIGNED


def test_update_work_order_status_to_resolved(temp_db, sample_work_order):
    temp_db.save_work_order(sample_work_order)

    updated = temp_db.update_work_order_status(
        sample_work_order.id,
        WorkOrderStatus.RESOLVED,
        "admin",
        resolution_note="已处理，无需干预"
    )
    assert updated is not None
    assert updated.status == WorkOrderStatus.RESOLVED
    assert updated.resolved_at is not None
    assert updated.resolution_note == "已处理，无需干预"


def test_get_timed_out_work_orders(temp_db, sample_work_order):
    # Create an old work order
    old_order = WorkOrder(
        id="WO-OLD-001",
        prescription_id="RX-OLD-001",
        patient_id="PT-OLD-001",
        drugs=["DrugX"],
        trigger_type=TriggerType.CONTRAINDICATION,
        trigger_conditions=["old condition"],
        severity=SeverityLevel.MODERATE,
        ai_suggestion="建议复核",
        status=WorkOrderStatus.CREATED,
        created_at=datetime.now() - timedelta(hours=48),
        updated_at=datetime.now() - timedelta(hours=48),
        assigned_to="pharmacist",
    )
    temp_db.save_work_order(old_order)

    # Create a recent work order
    recent_order = WorkOrder(
        id="WO-RECENT-001",
        prescription_id="RX-RECENT-001",
        patient_id="PT-RECENT-001",
        drugs=["DrugY"],
        trigger_type=TriggerType.CONTRAINDICATION,
        trigger_conditions=["recent condition"],
        severity=SeverityLevel.MODERATE,
        ai_suggestion="建议复核",
        status=WorkOrderStatus.CREATED,
        created_at=datetime.now() - timedelta(hours=1),
        updated_at=datetime.now() - timedelta(hours=1),
        assigned_to="pharmacist",
    )
    temp_db.save_work_order(recent_order)

    timed_out = temp_db.get_timed_out_work_orders(timeout_hours=24)
    assert len(timed_out) == 1
    assert timed_out[0].id == "WO-OLD-001"


def test_get_work_order_stats(temp_db, sample_work_order):
    temp_db.save_work_order(sample_work_order)

    # Add another work order with different status
    order2 = WorkOrder(
        id="WO-20260529-000002",
        prescription_id="RX-EXAMPLE-002",
        patient_id="PT-EXAMPLE-002",
        drugs=["DrugC"],
        trigger_type=TriggerType.CUMULATIVE,
        trigger_conditions=["cumulative exceeded"],
        severity=SeverityLevel.MODERATE,
        ai_suggestion="累计用量超限",
        status=WorkOrderStatus.RESOLVED,
        created_at=datetime.now(),
        updated_at=datetime.now(),
        assigned_to="prescriber",
    )
    temp_db.save_work_order(order2)

    stats = temp_db.get_work_order_stats()
    assert stats["total"] == 2
    assert stats["by_status"]["created"] == 1
    assert stats["by_status"]["resolved"] == 1
    assert stats["by_trigger_type"]["ddi"] == 1
    assert stats["by_trigger_type"]["cumulative"] == 1


def test_list_work_orders_pagination(temp_db):
    # Create 15 work orders with distinct timestamps
    for i in range(15):
        wo = WorkOrder(
            id=f"WO-PAG-{i:03d}",
            prescription_id=f"RX-{i:03d}",
            patient_id=f"PT-{i:03d}",
            drugs=[f"Drug{i}"],
            trigger_type=TriggerType.INDICATION,
            trigger_conditions=[f"condition {i}"],
            severity=SeverityLevel.MILD,
            ai_suggestion=f"Suggestion {i}",
            status=WorkOrderStatus.CREATED,
            created_at=datetime.now(),
            updated_at=datetime.now(),
            assigned_to="prescriber",
        )
        temp_db.save_work_order(wo)

    # Test limit
    results = temp_db.list_work_orders(limit=5)
    assert len(results) == 5

    # Test offset - records should be different from first page
    first_page_ids = {r.id for r in temp_db.list_work_orders(limit=5)}
    second_page_results = temp_db.list_work_orders(limit=5, offset=5)
    assert len(second_page_results) == 5
    second_page_ids = {r.id for r in second_page_results}
    # Second page should not overlap with first page
    assert first_page_ids.isdisjoint(second_page_ids)


def test_update_nonexistent_work_order(temp_db):
    result = temp_db.update_work_order_status(
        "NONEXISTENT-ID",
        WorkOrderStatus.ASSIGNED,
        "admin"
    )
    assert result is None