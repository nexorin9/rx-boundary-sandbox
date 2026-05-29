"""
AuditChain - 审计链生成器
生成「AI建议—医师确认」完整操作链哈希，防篡改

主要组件：
- AuditChainBuilder: HMAC-SHA256链式哈希构建器
- SignatureAnchor: 多方签名锚定与完整性验证
"""

from typing import Dict, List, Optional, Any
from dataclasses import dataclass, field
from datetime import datetime
import hashlib
import hmac
import json


@dataclass
class AuditEntry:
    """审计条目"""
    prescription_id: str
    action: str
    actor: str
    timestamp: str
    data: Dict[str, Any]
    entry_hash: str = ""
    previous_hash: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "prescription_id": self.prescription_id,
            "action": self.action,
            "actor": self.actor,
            "timestamp": self.timestamp,
            "data": self.data,
            "entry_hash": self.entry_hash,
            "previous_hash": self.previous_hash
        }


class AuditChainBuilder:
    """审计链构建器 - HMAC-SHA256链式哈希"""

    def __init__(self, secret_key: str = "default_secret_key"):
        """
        初始化审计链构建器

        Args:
            secret_key: HMAC签名密钥
        """
        self.secret_key = secret_key
        self._chains: Dict[str, List[AuditEntry]] = {}  # prescription_id -> audit entries
        self._head_hashes: Dict[str, str] = {}  # prescription_id -> latest hash

    def add_audit_entry(
        self,
        prescription_id: str,
        action: str,
        actor: str,
        timestamp: Optional[str] = None,
        data: Optional[Dict[str, Any]] = None
    ) -> AuditEntry:
        """
        添加审计条目

        Args:
            prescription_id: 处方ID
            action: 操作类型（如 "ai_review", "doctor_confirm", "pharmacist_check"）
            actor: 操作者（如 "system_ai", "dr_chen", "pharmacist_li"）
            timestamp: 时间戳（若为None则使用当前时间）
            data: 附加数据

        Returns:
            AuditEntry: 新增的审计条目（含哈希）
        """
        if timestamp is None:
            timestamp = datetime.now().isoformat()
        if data is None:
            data = {}

        # 获取前一个哈希
        previous_hash = self._head_hashes.get(prescription_id, "GENESIS")

        # 创建审计条目
        entry = AuditEntry(
            prescription_id=prescription_id,
            action=action,
            actor=actor,
            timestamp=timestamp,
            data=data,
            previous_hash=previous_hash
        )

        # 计算当前条目的哈希
        entry.entry_hash = self._compute_hash(entry)

        # 更新链
        if prescription_id not in self._chains:
            self._chains[prescription_id] = []
        self._chains[prescription_id].append(entry)

        # 更新头哈希
        self._head_hashes[prescription_id] = entry.entry_hash

        return entry

    def _compute_hash(self, entry: AuditEntry) -> str:
        """计算审计条目的哈希"""
        content = f"{entry.prescription_id}|{entry.action}|{entry.actor}|{entry.timestamp}|{json.dumps(entry.data, sort_keys=True)}|{entry.previous_hash}"
        return hmac.new(
            self.secret_key.encode(),
            content.encode(),
            hashlib.sha256
        ).hexdigest()

    def verify_chain(self, prescription_id: str) -> bool:
        """
        验证指定处方的哈希链完整性

        Args:
            prescription_id: 处方ID

        Returns:
            bool: 链是否完整
        """
        if prescription_id not in self._chains:
            return False

        entries = self._chains[prescription_id]
        if not entries:
            return True

        # 验证每个条目
        expected_previous = "GENESIS"
        for entry in entries:
            # 检查 previous_hash
            if entry.previous_hash != expected_previous:
                return False

            # 重新计算哈希验证
            computed = self._compute_hash(entry)
            if computed != entry.entry_hash:
                return False

            expected_previous = entry.entry_hash

        return True

    def get_chain(self, prescription_id: str) -> List[Dict[str, Any]]:
        """
        获取指定处方的完整审计链

        Args:
            prescription_id: 处方ID

        Returns:
            审计链条目列表
        """
        if prescription_id not in self._chains:
            return []
        return [entry.to_dict() for entry in self._chains[prescription_id]]

    def export_bundle(self, prescription_id: str) -> Optional[Dict[str, Any]]:
        """
        导出完整审计包（JSON格式）

        Args:
            prescription_id: 处方ID

        Returns:
            审计包字典，若不存在则返回None
        """
        if prescription_id not in self._chains:
            return None

        return {
            "prescription_id": prescription_id,
            "entries": self.get_chain(prescription_id),
            "chain_valid": self.verify_chain(prescription_id),
            "entry_count": len(self._chains[prescription_id]),
            "head_hash": self._head_hashes.get(prescription_id, "")
        }

    def verify_batch(self, prescription_ids: List[str]) -> Dict[str, bool]:
        """
        批量完整性验证

        Args:
            prescription_ids: 处方ID列表

        Returns:
            每个处方ID的验证结果
        """
        return {
            pid: self.verify_chain(pid)
            for pid in prescription_ids
        }


# 导入子模块
from .signature_anchor import SignatureAnchor, SignatureRecord

__all__ = [
    'AuditChainBuilder',
    'AuditEntry',
    'SignatureAnchor',
    'SignatureRecord',
]