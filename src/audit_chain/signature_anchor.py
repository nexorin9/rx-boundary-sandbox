"""
签名锚定与完整性验证模块
多方签名锚定与完整性验证，支持导出供飞检举证
"""

from typing import Dict, List, Optional, Any
from dataclasses import dataclass, field
from datetime import datetime
import hashlib
import hmac
import json
import sqlite3
from pathlib import Path

from . import AuditChainBuilder, AuditEntry


@dataclass
class SignatureRecord:
    """签名记录"""
    prescription_id: str
    signer_id: str
    signer_role: str
    signature: str
    timestamp: str
    document_hash: str
    entry_hash: str  # 对应的审计链条目哈希

    def to_dict(self) -> Dict[str, Any]:
        return {
            "prescription_id": self.prescription_id,
            "signer_id": self.signer_id,
            "signer_role": self.signer_role,
            "signature": self.signature,
            "timestamp": self.timestamp,
            "document_hash": self.document_hash,
            "entry_hash": self.entry_hash,
        }


class SignatureAnchor:
    """签名锚定器 - 医师签字锚定（签名+时间戳写入哈希链）"""

    def __init__(self, db_path: str = ":memory:", secret_key: str = "default_secret_key"):
        """
        初始化签名锚定器

        Args:
            db_path: SQLite数据库路径
            secret_key: HMAC签名密钥（与AuditChainBuilder共用）
        """
        self.db_path = db_path
        self.secret_key = secret_key
        self._init_database()
        self.audit_chain = AuditChainBuilder(secret_key=secret_key)

    def _init_database(self) -> None:
        """初始化SQLite数据库"""
        self.conn = sqlite3.connect(self.db_path, check_same_thread=False)
        self.conn.execute("PRAGMA journal_mode=WAL")
        self._create_tables()

    def _create_tables(self) -> None:
        """创建签名和审计表"""
        self.conn.execute("""
            CREATE TABLE IF NOT EXISTS signature_anchors (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                prescription_id TEXT NOT NULL,
                signer_id TEXT NOT NULL,
                signer_role TEXT NOT NULL,
                signature TEXT NOT NULL,
                timestamp TEXT NOT NULL,
                document_hash TEXT NOT NULL,
                entry_hash TEXT NOT NULL,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
        """)

        self.conn.execute("""
            CREATE TABLE IF NOT EXISTS audit_chain_entries (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                prescription_id TEXT NOT NULL,
                action TEXT NOT NULL,
                actor TEXT NOT NULL,
                timestamp TEXT NOT NULL,
                data TEXT,
                entry_hash TEXT NOT NULL,
                previous_hash TEXT NOT NULL,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
        """)

        self.conn.execute("""
            CREATE TABLE IF NOT EXISTS chain_validation_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                prescription_id TEXT NOT NULL,
                validation_result TEXT NOT NULL,
                validated_at TEXT NOT NULL,
                details TEXT
            )
        """)

        # 创建索引
        self.conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_sig_prescription
            ON signature_anchors(prescription_id)
        """)
        self.conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_audit_prescription
            ON audit_chain_entries(prescription_id)
        """)

        self.conn.commit()

    def anchor_signature(
        self,
        prescription_id: str,
        signer_id: str,
        signer_role: str,
        document_hash: Optional[str] = None,
    ) -> SignatureRecord:
        """
        锚定医师签名到审计链

        Args:
            prescription_id: 处方ID
            signer_id: 签名者ID
            signer_role: 签名者角色（如 "主诊医生", "药师", "医务部"）
            document_hash: 文档哈希（若为None则从审计链获取）

        Returns:
            SignatureRecord: 签名记录
        """
        if document_hash is None:
            # 从审计链获取最新的哈希作为文档哈希
            chain = self.audit_chain.get_chain(prescription_id)
            if chain:
                document_hash = chain[-1].get("entry_hash", "")
            else:
                document_hash = "GENESIS"

        timestamp = datetime.now().isoformat()

        # 生成签名（实际场景中应使用更安全的签名机制）
        signature_content = f"{prescription_id}|{signer_id}|{signer_role}|{timestamp}|{document_hash}"
        signature = hmac.new(
            self.secret_key.encode(),
            signature_content.encode(),
            hashlib.sha256
        ).hexdigest()

        # 找到对应的审计链条目
        chain = self.audit_chain.get_chain(prescription_id)
        entry_hash = ""
        if chain:
            entry_hash = chain[-1].get("entry_hash", "")
        else:
            # 如果没有审计链条目，先创建一条
            entry = self.audit_chain.add_audit_entry(
                prescription_id=prescription_id,
                action="signature_anchor",
                actor=signer_id,
                data={"signer_role": signer_role}
            )
            entry_hash = entry.entry_hash

        # 创建签名记录
        record = SignatureRecord(
            prescription_id=prescription_id,
            signer_id=signer_id,
            signer_role=signer_role,
            signature=signature,
            timestamp=timestamp,
            document_hash=document_hash,
            entry_hash=entry_hash,
        )

        # 存储到数据库
        self._save_signature_record(record)

        # 同时将签名锚定写入审计链
        self.audit_chain.add_audit_entry(
            prescription_id=prescription_id,
            action="signature_anchored",
            actor=signer_id,
            data={
                "signer_role": signer_role,
                "signature": signature,
                "timestamp": timestamp,
            }
        )

        return record

    def _save_signature_record(self, record: SignatureRecord) -> None:
        """保存签名记录到数据库"""
        self.conn.execute("""
            INSERT INTO signature_anchors
            (prescription_id, signer_id, signer_role, signature, timestamp, document_hash, entry_hash)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (
            record.prescription_id,
            record.signer_id,
            record.signer_role,
            record.signature,
            record.timestamp,
            record.document_hash,
            record.entry_hash,
        ))
        self.conn.commit()

    def get_signature_records(self, prescription_id: str) -> List[Dict[str, Any]]:
        """
        获取指定处方的所有签名记录

        Args:
            prescription_id: 处方ID

        Returns:
            签名记录列表
        """
        cursor = self.conn.execute("""
            SELECT prescription_id, signer_id, signer_role, signature, timestamp, document_hash, entry_hash
            FROM signature_anchors
            WHERE prescription_id = ?
            ORDER BY timestamp ASC
        """, (prescription_id,))

        return [
            {
                "prescription_id": row[0],
                "signer_id": row[1],
                "signer_role": row[2],
                "signature": row[3],
                "timestamp": row[4],
                "document_hash": row[5],
                "entry_hash": row[6],
            }
            for row in cursor.fetchall()
        ]

    def export_audit_bundle(self, prescription_id: str) -> Optional[Dict[str, Any]]:
        """
        导出完整审计包（JSON格式）

        Args:
            prescription_id: 处方ID

        Returns:
            审计包字典，若不存在则返回None
        """
        # 获取审计链
        audit_chain_data = self.audit_chain.export_bundle(prescription_id)

        # 获取签名记录
        signature_records = self.get_signature_records(prescription_id)

        # 获取验证日志
        cursor = self.conn.execute("""
            SELECT validation_result, validated_at, details
            FROM chain_validation_log
            WHERE prescription_id = ?
            ORDER BY validated_at ASC
        """, (prescription_id,))

        validation_logs = [
            {
                "validation_result": row[0],
                "validated_at": row[1],
                "details": row[2],
            }
            for row in cursor.fetchall()
        ]

        if audit_chain_data is None and not signature_records:
            return None

        return {
            "prescription_id": prescription_id,
            "exported_at": datetime.now().isoformat(),
            "audit_chain": audit_chain_data,
            "signature_records": signature_records,
            "validation_logs": validation_logs,
            "chain_valid": self.audit_chain.verify_chain(prescription_id) if audit_chain_data else False,
            "signature_count": len(signature_records),
        }

    def verify_batch(self, prescription_ids: List[str]) -> Dict[str, bool]:
        """
        批量完整性验证

        Args:
            prescription_ids: 处方ID列表

        Returns:
            每个处方ID的验证结果
        """
        results = {}
        for pid in prescription_ids:
            chain_valid = self.audit_chain.verify_chain(pid)

            # 检查签名记录是否完整
            signatures = self.get_signature_records(pid)
            signatures_valid = True
            for sig in signatures:
                # 验证签名哈希
                expected_signature = hmac.new(
                    self.secret_key.encode(),
                    f"{sig['prescription_id']}|{sig['signer_id']}|{sig['signer_role']}|{sig['timestamp']}|{sig['document_hash']}".encode(),
                    hashlib.sha256
                ).hexdigest()
                if expected_signature != sig['signature']:
                    signatures_valid = False
                    break

            # 记录验证结果
            self._log_validation(pid, chain_valid and signatures_valid)

            results[pid] = chain_valid and signatures_valid

        return results

    def _log_validation(self, prescription_id: str, result: bool, details: Optional[str] = None) -> None:
        """记录验证结果到数据库"""
        cursor = self.conn.execute("""
            SELECT COUNT(*) FROM chain_validation_log
            WHERE prescription_id = ? AND validation_result = ?
        """, (prescription_id, "valid" if result else "invalid"))

        # 避免重复记录（每次验证只记录一次）
        if cursor.fetchone()[0] == 0:
            self.conn.execute("""
                INSERT INTO chain_validation_log (prescription_id, validation_result, validated_at, details)
                VALUES (?, ?, ?, ?)
            """, (
                prescription_id,
                "valid" if result else "invalid",
                datetime.now().isoformat(),
                details or ""
            ))
            self.conn.commit()

    def verify_chain_integrity(self, prescription_id: str) -> Dict[str, Any]:
        """
        验证审计链完整性并返回详细报告

        Args:
            prescription_id: 处方ID

        Returns:
            完整性验证报告
        """
        chain_valid = self.audit_chain.verify_chain(prescription_id)
        audit_chain = self.audit_chain.get_chain(prescription_id)
        signatures = self.get_signature_records(prescription_id)

        # 检查签名与审计链的对应关系
        signature_entry_hashes = {s['entry_hash'] for s in signatures}
        audit_entry_hashes = {e['entry_hash'] for e in audit_chain}

        orphaned_signatures = signature_entry_hashes - audit_entry_hashes

        return {
            "prescription_id": prescription_id,
            "chain_valid": chain_valid,
            "audit_entry_count": len(audit_chain),
            "signature_count": len(signatures),
            "orphaned_signatures": len(orphaned_signatures),
            "orphaned_signature_ids": list(orphaned_signatures),
            "validation_time": datetime.now().isoformat(),
        }

    def close(self) -> None:
        """关闭数据库连接"""
        if hasattr(self, 'conn'):
            self.conn.close()