"""
M6 - Human Review Trigger: Work Order Store (SQLite Persistence)
"""

import sqlite3
import os
from datetime import datetime, timedelta
from typing import Optional, List, Dict, Any
from contextlib import contextmanager

from .work_order import WorkOrder, WorkOrderStatus, TriggerType, SeverityLevel


class WorkOrderStore:
    """
    Work order persistence layer with SQLite.
    Provides query, filter, status update, and timeout alert capabilities.
    """

    def __init__(self, db_path: str = "data/work_orders.db"):
        self.db_path = db_path
        self._ensure_db_dir()
        self._init_db()

    def _ensure_db_dir(self):
        db_dir = os.path.dirname(self.db_path)
        if db_dir and not os.path.exists(db_dir):
            os.makedirs(db_dir, exist_ok=True)

    @contextmanager
    def _get_conn(self):
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
        finally:
            conn.close()

    def _init_db(self):
        with self._get_conn() as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS work_orders (
                    id TEXT PRIMARY KEY,
                    prescription_id TEXT NOT NULL,
                    patient_id TEXT NOT NULL,
                    drugs TEXT NOT NULL,
                    trigger_type TEXT NOT NULL,
                    trigger_conditions TEXT NOT NULL,
                    severity TEXT NOT NULL,
                    ai_suggestion TEXT NOT NULL,
                    status TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    assigned_to TEXT,
                    resolved_at TEXT,
                    resolution_note TEXT
                )
            """)
            conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_work_orders_status
                ON work_orders(status)
            """)
            conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_work_orders_created_at
                ON work_orders(created_at)
            """)
            conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_work_orders_trigger_type
                ON work_orders(trigger_type)
            """)
            conn.commit()

    def _row_to_work_order(self, row: sqlite3.Row) -> WorkOrder:
        return WorkOrder(
            id=row["id"],
            prescription_id=row["prescription_id"],
            patient_id=row["patient_id"],
            drugs=row["drugs"].split("|") if row["drugs"] else [],
            trigger_type=TriggerType(row["trigger_type"]),
            trigger_conditions=row["trigger_conditions"].split("|"),
            severity=SeverityLevel(row["severity"]),
            ai_suggestion=row["ai_suggestion"],
            status=WorkOrderStatus(row["status"]),
            created_at=datetime.fromisoformat(row["created_at"]),
            updated_at=datetime.fromisoformat(row["updated_at"]),
            assigned_to=row["assigned_to"],
            resolved_at=datetime.fromisoformat(row["resolved_at"]) if row["resolved_at"] else None,
            resolution_note=row["resolution_note"],
        )

    def get_work_order(self, order_id: str) -> Optional[WorkOrder]:
        with self._get_conn() as conn:
            row = conn.execute(
                "SELECT * FROM work_orders WHERE id = ?", (order_id,)
            ).fetchone()
            if row is None:
                return None
            return self._row_to_work_order(row)

    def list_work_orders(
        self,
        status: Optional[WorkOrderStatus] = None,
        trigger_type: Optional[TriggerType] = None,
        assigned_to: Optional[str] = None,
        from_date: Optional[datetime] = None,
        to_date: Optional[datetime] = None,
        limit: int = 100,
        offset: int = 0,
    ) -> List[WorkOrder]:
        conditions = []
        params = []

        if status is not None:
            conditions.append("status = ?")
            params.append(status.value)

        if trigger_type is not None:
            conditions.append("trigger_type = ?")
            params.append(trigger_type.value)

        if assigned_to is not None:
            conditions.append("assigned_to = ?")
            params.append(assigned_to)

        if from_date is not None:
            conditions.append("created_at >= ?")
            params.append(from_date.isoformat())

        if to_date is not None:
            conditions.append("created_at <= ?")
            params.append(to_date.isoformat())

        where_clause = " AND ".join(conditions) if conditions else "1=1"

        query = f"""
            SELECT * FROM work_orders
            WHERE {where_clause}
            ORDER BY created_at DESC
            LIMIT ? OFFSET ?
        """
        params.extend([limit, offset])

        with self._get_conn() as conn:
            rows = conn.execute(query, params).fetchall()
            return [self._row_to_work_order(row) for row in rows]

    def save_work_order(self, work_order: WorkOrder) -> None:
        with self._get_conn() as conn:
            conn.execute("""
                INSERT OR REPLACE INTO work_orders (
                    id, prescription_id, patient_id, drugs, trigger_type,
                    trigger_conditions, severity, ai_suggestion, status,
                    created_at, updated_at, assigned_to, resolved_at, resolution_note
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                work_order.id,
                work_order.prescription_id,
                work_order.patient_id,
                "|".join(work_order.drugs),
                work_order.trigger_type.value,
                "|".join(work_order.trigger_conditions),
                work_order.severity.value,
                work_order.ai_suggestion,
                work_order.status.value,
                work_order.created_at.isoformat(),
                work_order.updated_at.isoformat(),
                work_order.assigned_to,
                work_order.resolved_at.isoformat() if work_order.resolved_at else None,
                work_order.resolution_note,
            ))
            conn.commit()

    def update_work_order_status(
        self,
        order_id: str,
        new_status: WorkOrderStatus,
        operator: str,
        resolution_note: Optional[str] = None,
    ) -> Optional[WorkOrder]:
        with self._get_conn() as conn:
            row = conn.execute(
                "SELECT * FROM work_orders WHERE id = ?", (order_id,)
            ).fetchone()
            if row is None:
                return None

            work_order = self._row_to_work_order(row)

            work_order.status = new_status
            work_order.updated_at = datetime.now()

            if new_status == WorkOrderStatus.RESOLVED:
                work_order.resolved_at = datetime.now()
                if resolution_note:
                    work_order.resolution_note = resolution_note

            conn.execute("""
                UPDATE work_orders
                SET status = ?, updated_at = ?, resolved_at = ?, resolution_note = ?
                WHERE id = ?
            """, (
                new_status.value,
                work_order.updated_at.isoformat(),
                work_order.resolved_at.isoformat() if work_order.resolved_at else None,
                work_order.resolution_note,
                order_id,
            ))
            conn.commit()

            return work_order

    def get_timed_out_work_orders(
        self,
        timeout_hours: int = 24,
    ) -> List[WorkOrder]:
        cutoff = datetime.now() - timedelta(hours=timeout_hours)
        with self._get_conn() as conn:
            rows = conn.execute("""
                SELECT * FROM work_orders
                WHERE status IN ('created', 'assigned', 'processing')
                AND created_at < ?
                ORDER BY created_at ASC
            """, (cutoff.isoformat(),)).fetchall()
            return [self._row_to_work_order(row) for row in rows]

    def get_work_order_stats(self) -> Dict[str, Any]:
        with self._get_conn() as conn:
            total = conn.execute("SELECT COUNT(*) as cnt FROM work_orders").fetchone()["cnt"]
            by_status = {}
            for row in conn.execute("SELECT status, COUNT(*) as cnt FROM work_orders GROUP BY status"):
                by_status[row["status"]] = row["cnt"]
            by_trigger = {}
            for row in conn.execute("SELECT trigger_type, COUNT(*) as cnt FROM work_orders GROUP BY trigger_type"):
                by_trigger[row["trigger_type"]] = row["cnt"]

            return {
                "total": total,
                "by_status": by_status,
                "by_trigger_type": by_trigger,
            }