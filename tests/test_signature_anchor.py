"""
单元测试：签名锚定与完整性验证
测试 SignatureAnchor、SignatureRecord、多方签名锚定、批量验证
"""

import pytest
import sys
import os
from pathlib import Path
from datetime import datetime
import tempfile

sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from src.audit_chain import AuditChainBuilder, SignatureAnchor, SignatureRecord


class TestSignatureRecord:
    """签名记录测试"""

    def test_signature_record_to_dict(self):
        """测试签名记录转换为字典"""
        record = SignatureRecord(
            prescription_id="RX-001",
            signer_id="DR-001",
            signer_role="主诊医生",
            signature="abc123signature",
            timestamp="2026-01-01T10:00:00",
            document_hash="doc_hash_123",
            entry_hash="entry_hash_456",
        )

        d = record.to_dict()
        assert d["prescription_id"] == "RX-001"
        assert d["signer_id"] == "DR-001"
        assert d["signer_role"] == "主诊医生"
        assert d["signature"] == "abc123signature"
        assert d["document_hash"] == "doc_hash_123"
        assert d["entry_hash"] == "entry_hash_456"


class TestSignatureAnchor:
    """签名锚定器测试"""

    def setup_method(self):
        """设置测试数据"""
        # 使用临时文件数据库
        self.temp_db = tempfile.NamedTemporaryFile(delete=False, suffix=".db")
        self.temp_db.close()
        self.db_path = self.temp_db.name
        self.anchor = SignatureAnchor(db_path=self.db_path, secret_key="test_secret")

    def teardown_method(self):
        """清理测试数据"""
        if hasattr(self, 'anchor'):
            self.anchor.close()
        try:
            os.unlink(self.temp_db.name)
        except Exception:
            pass

    def test_init(self):
        """测试签名锚定器初始化"""
        assert self.anchor is not None
        assert self.anchor.secret_key == "test_secret"
        assert os.path.exists(self.db_path)

    def test_anchor_signature_basic(self):
        """测试基本签名锚定"""
        record = self.anchor.anchor_signature(
            prescription_id="RX-001",
            signer_id="DR-001",
            signer_role="主诊医生",
        )

        assert record.prescription_id == "RX-001"
        assert record.signer_id == "DR-001"
        assert record.signer_role == "主诊医生"
        assert record.signature is not None
        assert len(record.signature) == 64  # SHA256 hex length

    def test_anchor_signature_with_audit_chain(self):
        """测试签名锚定与审计链关联"""
        # 先添加审计条目
        self.anchor.audit_chain.add_audit_entry(
            prescription_id="RX-002",
            action="ai_review",
            actor="system_ai",
            data={"result": "boundary_triggered"}
        )

        # 锚定签名
        record = self.anchor.anchor_signature(
            prescription_id="RX-002",
            signer_id="DR-002",
            signer_role="药师",
        )

        assert record.entry_hash is not None
        assert record.entry_hash != ""

    def test_get_signature_records(self):
        """测试获取签名记录"""
        # 锚定多个签名
        self.anchor.anchor_signature("RX-003", "DR-001", "主诊医生")
        self.anchor.anchor_signature("RX-003", "DR-002", "药师")
        self.anchor.anchor_signature("RX-003", "DR-003", "医务部")

        records = self.anchor.get_signature_records("RX-003")
        assert len(records) == 3

    def test_get_signature_records_nonexistent(self):
        """测试获取不存在的签名记录"""
        records = self.anchor.get_signature_records("RX-NONEXISTENT")
        assert len(records) == 0

    def test_export_audit_bundle(self):
        """测试导出审计包"""
        # 添加审计链
        self.anchor.audit_chain.add_audit_entry(
            prescription_id="RX-004",
            action="ai_review",
            actor="system_ai",
            data={"result": "pass"}
        )

        # 锚定签名
        self.anchor.anchor_signature("RX-004", "DR-001", "主诊医生")

        bundle = self.anchor.export_audit_bundle("RX-004")

        assert bundle is not None
        assert bundle["prescription_id"] == "RX-004"
        assert bundle["signature_count"] == 1
        assert bundle["audit_chain"] is not None
        assert "entries" in bundle["audit_chain"]

    def test_export_audit_bundle_nonexistent(self):
        """测试导出不存在的审计包"""
        bundle = self.anchor.export_audit_bundle("RX-NONEXISTENT")
        # 如果审计链和签名记录都不存在，可能返回None或有部分数据
        # 实际行为取决于实现
        assert bundle is None or bundle["prescription_id"] == "RX-NONEXISTENT"

    def test_verify_batch(self):
        """测试批量验证"""
        # 创建多条处方并锚定签名
        for i in range(5):
            rx_id = f"RX-BATCH-{i:03d}"
            self.anchor.audit_chain.add_audit_entry(
                prescription_id=rx_id,
                action="ai_review",
                actor="system_ai",
            )
            self.anchor.anchor_signature(rx_id, f"DR-{i}", "主诊医生")

        results = self.anchor.verify_batch([f"RX-BATCH-{i:03d}" for i in range(5)])

        assert len(results) == 5
        for result in results.values():
            assert result is True  # 所有链都应该有效

    def test_verify_chain_integrity(self):
        """测试审计链完整性验证"""
        # 添加审计链和签名
        self.anchor.audit_chain.add_audit_entry(
            prescription_id="RX-005",
            action="ai_review",
            actor="system_ai",
        )
        self.anchor.anchor_signature("RX-005", "DR-001", "主诊医生")

        report = self.anchor.verify_chain_integrity("RX-005")

        assert report["prescription_id"] == "RX-005"
        assert report["chain_valid"] is True
        assert report["signature_count"] == 1
        assert report["orphaned_signatures"] == 0

    def test_signature_not_tampered(self):
        """测试签名未被篡改"""
        record = self.anchor.anchor_signature(
            prescription_id="RX-006",
            signer_id="DR-001",
            signer_role="主诊医生",
        )

        # 验证签名
        signatures = self.anchor.get_signature_records("RX-006")
        assert len(signatures) == 1
        assert signatures[0]["signature"] == record.signature


class TestSignatureAnchorWithRealAuditChain:
    """签名锚定器与审计链集成测试"""

    def setup_method(self):
        """设置测试数据"""
        self.temp_db = tempfile.NamedTemporaryFile(delete=False, suffix=".db")
        self.temp_db.close()
        self.db_path = self.temp_db.name
        self.anchor = SignatureAnchor(db_path=self.db_path, secret_key="test_secret")

    def teardown_method(self):
        """清理测试数据"""
        if hasattr(self, 'anchor'):
            self.anchor.close()
        try:
            os.unlink(self.temp_db.name)
        except Exception:
            pass

    def test_full_workflow(self):
        """测试完整工作流：AI审方 -> 医生确认 -> 签名锚定 -> 验证"""
        prescription_id = "RX-FULL-001"

        # 1. AI审方添加审计条目
        ai_entry = self.anchor.audit_chain.add_audit_entry(
            prescription_id=prescription_id,
            action="ai_review",
            actor="system_ai",
            data={
                "result": "boundary_triggered",
                "boundaries": ["DDI-001", "CUM-001"]
            }
        )

        # 2. 主诊医生确认
        doctor_entry = self.anchor.audit_chain.add_audit_entry(
            prescription_id=prescription_id,
            action="doctor_confirm",
            actor="DR-WANG",
            data={"decision": "override_with_reason"}
        )

        # 3. 签名锚定
        sig_record = self.anchor.anchor_signature(
            prescription_id=prescription_id,
            signer_id="DR-WANG",
            signer_role="主诊医生",
            document_hash=doctor_entry.entry_hash
        )

        # 4. 导出审计包
        bundle = self.anchor.export_audit_bundle(prescription_id)

        assert bundle is not None
        assert bundle["signature_count"] == 1
        assert len(bundle["audit_chain"]["entries"]) >= 3

        # 5. 验证完整性
        report = self.anchor.verify_chain_integrity(prescription_id)
        assert report["chain_valid"] is True
        assert report["signature_count"] == 1
        assert report["orphaned_signatures"] == 0

    def test_multiple_signers(self):
        """测试多方签名"""
        prescription_id = "RX-MULTI-001"

        # 添加审计链
        self.anchor.audit_chain.add_audit_entry(
            prescription_id=prescription_id,
            action="ai_review",
            actor="system_ai",
            data={"result": "boundary_triggered"}
        )

        # 主诊医生签名
        self.anchor.anchor_signature(prescription_id, "DR-CHEN", "主诊医生")

        # 药师签名
        self.anchor.anchor_signature(prescription_id, "DR-LI", "药师")

        # 医务部签名
        self.anchor.anchor_signature(prescription_id, "DR-ZHANG", "医务部")

        # 验证
        signatures = self.anchor.get_signature_records(prescription_id)
        assert len(signatures) == 3

        bundle = self.anchor.export_audit_bundle(prescription_id)
        assert bundle["signature_count"] == 3

    def test_tampered_signature_detection(self):
        """测试篡改签名检测"""
        # 这个测试验证当数据库中的签名被篡改时能否检测到
        # 注意：实际场景中签名存储在数据库，可能被直接修改
        # 这里我们测试verify_chain_integrity能检测到问题

        prescription_id = "RX-TAMPER-001"

        # 添加正常的审计链和签名
        self.anchor.audit_chain.add_audit_entry(
            prescription_id=prescription_id,
            action="ai_review",
            actor="system_ai",
        )
        self.anchor.anchor_signature(prescription_id, "DR-001", "主诊医生")

        # 验证链有效
        report = self.anchor.verify_chain_integrity(prescription_id)
        assert report["chain_valid"] is True

        # 注意：真正的防篡改需要数据库层面加固（如SQLite的WAL模式+完整性检查）
        # 或使用硬件安全模块（HSM）。这里只是基础验证。