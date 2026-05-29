"""
测试审计链生成器 - HMAC-SHA256链式哈希
"""

import pytest
from src.audit_chain import AuditChainBuilder, AuditEntry


class TestAuditChainBuilder:
    """审计链构建器测试"""

    def test_init(self):
        """测试初始化"""
        builder = AuditChainBuilder(secret_key="test_secret")
        assert builder.secret_key == "test_secret"
        assert builder._chains == {}
        assert builder._head_hashes == {}

    def test_add_audit_entry_basic(self):
        """测试添加基本审计条目"""
        builder = AuditChainBuilder()
        entry = builder.add_audit_entry(
            prescription_id="RX001",
            action="ai_review",
            actor="system_ai",
            data={"result": "pass"}
        )

        assert entry.prescription_id == "RX001"
        assert entry.action == "ai_review"
        assert entry.actor == "system_ai"
        assert entry.previous_hash == "GENESIS"
        assert entry.entry_hash != ""
        assert len(entry.entry_hash) == 64  # SHA256 hex length

    def test_chain_growth(self):
        """测试链增长"""
        builder = AuditChainBuilder()

        # 添加第一个条目
        entry1 = builder.add_audit_entry(
            prescription_id="RX001",
            action="ai_review",
            actor="system_ai"
        )
        assert entry1.previous_hash == "GENESIS"

        # 添加第二个条目
        entry2 = builder.add_audit_entry(
            prescription_id="RX001",
            action="doctor_confirm",
            actor="dr_chen"
        )
        assert entry2.previous_hash == entry1.entry_hash

        # 添加第三个条目
        entry3 = builder.add_audit_entry(
            prescription_id="RX001",
            action="pharmacist_check",
            actor="pharmacist_li"
        )
        assert entry3.previous_hash == entry2.entry_hash

    def test_multiple_prescriptions(self):
        """测试多处方独立链"""
        builder = AuditChainBuilder()

        # 处方1的链
        builder.add_audit_entry("RX001", "ai_review", "system_ai")
        builder.add_audit_entry("RX001", "doctor_confirm", "dr_chen")

        # 处方2的链（独立）
        builder.add_audit_entry("RX002", "ai_review", "system_ai")

        assert len(builder._chains) == 2
        assert len(builder._chains["RX001"]) == 2
        assert len(builder._chains["RX002"]) == 1
        assert builder._chains["RX001"][0].entry_hash != builder._chains["RX002"][0].entry_hash

    def test_verify_chain_valid(self):
        """测试链验证通过"""
        builder = AuditChainBuilder()

        builder.add_audit_entry("RX001", "ai_review", "system_ai")
        builder.add_audit_entry("RX001", "doctor_confirm", "dr_chen")
        builder.add_audit_entry("RX001", "pharmacist_check", "pharmacist_li")

        assert builder.verify_chain("RX001") is True

    def test_verify_chain_tampered(self):
        """测试链验证失败（数据被篡改）"""
        builder = AuditChainBuilder()

        entry = builder.add_audit_entry("RX001", "ai_review", "system_ai")

        # 篡改数据
        builder._chains["RX001"][0].data = {"tampered": True}

        assert builder.verify_chain("RX001") is False

    def test_verify_chain_wrong_previous(self):
        """测试链验证失败（前一个哈希不匹配）"""
        builder = AuditChainBuilder()

        entry = builder.add_audit_entry("RX001", "ai_review", "system_ai")

        # 篡改 previous_hash
        builder._chains["RX001"][0].previous_hash = "TAMPERED_HASH"

        assert builder.verify_chain("RX001") is False

    def test_verify_nonexistent(self):
        """测试不存在的处方"""
        builder = AuditChainBuilder()
        assert builder.verify_chain("NONEXISTENT") is False

    def test_verify_empty_chain(self):
        """测试空链"""
        builder = AuditChainBuilder()
        # 从未添加过的处方
        result = builder.verify_chain("EMPTY")
        assert result is False

    def test_get_chain(self):
        """测试获取审计链"""
        builder = AuditChainBuilder()

        builder.add_audit_entry("RX001", "ai_review", "system_ai")
        builder.add_audit_entry("RX001", "doctor_confirm", "dr_chen")

        chain = builder.get_chain("RX001")
        assert len(chain) == 2
        assert chain[0]["action"] == "ai_review"
        assert chain[1]["action"] == "doctor_confirm"

    def test_get_chain_nonexistent(self):
        """测试获取不存在的审计链"""
        builder = AuditChainBuilder()
        chain = builder.get_chain("NONEXISTENT")
        assert chain == []

    def test_export_bundle(self):
        """测试导出审计包"""
        builder = AuditChainBuilder()

        builder.add_audit_entry("RX001", "ai_review", "system_ai")
        builder.add_audit_entry("RX001", "doctor_confirm", "dr_chen")

        bundle = builder.export_bundle("RX001")
        assert bundle is not None
        assert bundle["prescription_id"] == "RX001"
        assert bundle["entry_count"] == 2
        assert bundle["chain_valid"] is True
        assert "head_hash" in bundle

    def test_export_bundle_nonexistent(self):
        """测试导出不存在的审计包"""
        builder = AuditChainBuilder()
        bundle = builder.export_bundle("NONEXISTENT")
        assert bundle is None

    def test_verify_batch(self):
        """测试批量验证"""
        builder = AuditChainBuilder()

        builder.add_audit_entry("RX001", "ai_review", "system_ai")
        builder.add_audit_entry("RX002", "ai_review", "system_ai")
        builder.add_audit_entry("RX002", "doctor_confirm", "dr_chen")

        results = builder.verify_batch(["RX001", "RX002", "RX003"])
        assert results["RX001"] is True
        assert results["RX002"] is True
        assert results["RX003"] is False

    def test_hash_deterministic(self):
        """测试哈希确定性（相同输入产生相同哈希）"""
        builder = AuditChainBuilder(secret_key="test")

        entry1 = builder.add_audit_entry(
            prescription_id="RX001",
            action="ai_review",
            actor="system_ai",
            timestamp="2026-01-01T00:00:00",
            data={"result": "pass"}
        )

        # 创建新构建器用相同密钥
        builder2 = AuditChainBuilder(secret_key="test")
        entry2 = builder2.add_audit_entry(
            prescription_id="RX001",
            action="ai_review",
            actor="system_ai",
            timestamp="2026-01-01T00:00:00",
            data={"result": "pass"}
        )

        assert entry1.entry_hash == entry2.entry_hash

    def test_different_secrets_different_hashes(self):
        """测试不同密钥产生不同哈希"""
        builder1 = AuditChainBuilder(secret_key="secret1")
        builder2 = AuditChainBuilder(secret_key="secret2")

        entry1 = builder1.add_audit_entry("RX001", "ai_review", "system_ai")
        entry2 = builder2.add_audit_entry("RX001", "ai_review", "system_ai")

        assert entry1.entry_hash != entry2.entry_hash


class TestAuditEntry:
    """审计条目数据类测试"""

    def test_to_dict(self):
        """测试转换为字典"""
        entry = AuditEntry(
            prescription_id="RX001",
            action="ai_review",
            actor="system_ai",
            timestamp="2026-01-01T00:00:00",
            data={"result": "pass"},
            entry_hash="abc123",
            previous_hash="GENESIS"
        )

        d = entry.to_dict()
        assert d["prescription_id"] == "RX001"
        assert d["action"] == "ai_review"
        assert d["actor"] == "system_ai"
        assert d["entry_hash"] == "abc123"
        assert d["previous_hash"] == "GENESIS"