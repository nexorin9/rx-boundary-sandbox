"""
test_hot_reload.py - 热更新模块单元测试
"""

import pytest
import time
import tempfile
import hashlib
import threading
from pathlib import Path
from datetime import datetime
from unittest.mock import Mock, patch, MagicMock
import yaml

# 导入被测试模块
import sys
sys.path.insert(0, str(Path(__file__).parent.parent))
from src.boundary_engine.hot_reload import (
    HotReloadWatcher,
    VersionComparator,
    RuleChange,
    RuleUpdateLog,
    create_update_log_entry
)


class TestHotReloadWatcher:
    """HotReloadWatcher 测试类"""

    @pytest.fixture
    def temp_config_file(self, tmp_path):
        """创建临时配置文件"""
        config = {
            'version': '1.0.0',
            'effective_date': '2024-01-01',
            'description': '测试规则配置',
            'contraindications': [
                {
                    'id': 'CI001',
                    'drug_code': 'D001',
                    'drug_name': '测试药品A',
                    'severity': 'severe',
                    'description': '测试禁忌症'
                }
            ],
            'ddi_rules': [],
            'cumulative_rules': [],
            'indication_rules': []
        }
        config_path = tmp_path / 'boundaries.yaml'
        with open(config_path, 'w', encoding='utf-8') as f:
            yaml.dump(config, f)
        return config_path

    @pytest.fixture
    def modified_config_file(self, temp_config_file):
        """修改后的配置文件"""
        config = {
            'version': '1.1.0',
            'effective_date': '2024-01-01',
            'description': '测试规则配置',
            'contraindications': [
                {
                    'id': 'CI001',
                    'drug_code': 'D001',
                    'drug_name': '测试药品A',
                    'severity': 'severe',
                    'description': '测试禁忌症'
                },
                {
                    'id': 'CI002',
                    'drug_code': 'D002',
                    'drug_name': '测试药品B',
                    'severity': 'moderate',
                    'description': '新增禁忌症'
                }
            ],
            'ddi_rules': [],
            'cumulative_rules': [],
            'indication_rules': []
        }
        with open(temp_config_file, 'w', encoding='utf-8') as f:
            yaml.dump(config, f)
        return temp_config_file

    def test_init_and_hash_computation(self, temp_config_file):
        """测试初始化和哈希计算"""
        watcher = HotReloadWatcher(str(temp_config_file))
        assert watcher.boundaries_yaml_path == temp_config_file
        assert watcher.current_hash != ""
        assert len(watcher.current_hash) == 16

    def test_has_changed_false(self, temp_config_file):
        """测试配置未变化时has_changed返回False"""
        watcher = HotReloadWatcher(str(temp_config_file))
        assert not watcher.has_changed()

    def test_has_changed_true(self, temp_config_file):
        """测试配置变化时has_changed返回True"""
        watcher = HotReloadWatcher(str(temp_config_file))

        # 修改配置文件
        time.sleep(0.1)  # 确保文件修改时间不同
        with open(temp_config_file, 'a', encoding='utf-8') as f:
            f.write('\n# 注释')  # 轻微修改

        assert watcher.has_changed()

    def test_check_and_reload_no_change(self, temp_config_file):
        """测试无变化时不执行重载"""
        watcher = HotReloadWatcher(str(temp_config_file))
        result = watcher.check_and_reload()
        assert result is False
        assert len(watcher.get_update_logs()) == 0

    def test_check_and_reload_with_change(self, temp_config_file):
        """测试有变化时执行热更新"""
        watcher = HotReloadWatcher(str(temp_config_file))

        # 读取旧配置
        with open(temp_config_file, 'r', encoding='utf-8') as f:
            old_config = yaml.safe_load(f)

        # 修改配置
        time.sleep(0.1)
        with open(temp_config_file, 'w', encoding='utf-8') as f:
            new_config = old_config.copy()
            new_config['version'] = '1.1.0'
            yaml.dump(new_config, f)

        # 读取新配置
        with open(temp_config_file, 'r', encoding='utf-8') as f:
            new_config = yaml.safe_load(f)

        result = watcher.check_and_reload(old_config)
        assert result is True
        assert len(watcher.get_update_logs()) == 1

        log = watcher.get_latest_update()
        assert log.new_version == '1.1.0'

    def test_callback_registration(self, temp_config_file):
        """测试回调函数注册"""
        callback_called = []

        def my_callback(update_log):
            callback_called.append(update_log)

        watcher = HotReloadWatcher(str(temp_config_file))
        watcher.register_callback(my_callback)

        # 触发回调
        watcher._callbacks[0](RuleUpdateLog(
            old_version='1.0',
            new_version='1.1',
            old_hash='old',
            new_hash='new'
        ))

        assert len(callback_called) == 1

    def test_watch_start_stop(self, temp_config_file):
        """测试后台监控启动和停止"""
        watcher = HotReloadWatcher(str(temp_config_file), check_interval=0.1)
        watcher.start_watching()
        assert watcher._running is True

        time.sleep(0.3)
        watcher.stop_watching()
        assert watcher._running is False

    def test_version_computation(self, temp_config_file):
        """测试版本号读取"""
        watcher = HotReloadWatcher(str(temp_config_file))
        assert watcher.current_version == '1.0.0'

    def test_update_logs_tracking(self, temp_config_file):
        """测试更新日志跟踪"""
        watcher = HotReloadWatcher(str(temp_config_file))

        # 创建模拟更新日志
        log1 = create_update_log_entry('1.0.0', '1.1.0', 'hash1', 'hash2')
        log2 = create_update_log_entry('1.1.0', '1.2.0', 'hash2', 'hash3')

        watcher._update_logs.append(log1)
        watcher._update_logs.append(log2)

        assert len(watcher.get_update_logs()) == 2
        assert watcher.get_latest_update() == log2

    def test_on_reload_callback(self, temp_config_file):
        """测试on_reload回调函数"""
        callback_received = []

        def on_reload(watcher):
            callback_received.append(watcher)

        watcher = HotReloadWatcher(str(temp_config_file), on_reload=on_reload)
        watcher.on_reload(watcher)

        assert len(callback_received) == 1
        assert callback_received[0] == watcher


class TestVersionComparator:
    """VersionComparator 测试类"""

    def test_compare_added_rules(self):
        """测试新增规则检测"""
        old_config = {
            'version': '1.0.0',
            'contraindications': [
                {'id': 'CI001', 'drug_code': 'D001', 'drug_name': '药品A', 'severity': 'severe', 'description': '测试'}
            ]
        }
        new_config = {
            'version': '1.1.0',
            'contraindications': [
                {'id': 'CI001', 'drug_code': 'D001', 'drug_name': '药品A', 'severity': 'severe', 'description': '测试'},
                {'id': 'CI002', 'drug_code': 'D002', 'drug_name': '药品B', 'severity': 'moderate', 'description': '新测试'}
            ]
        }

        result = VersionComparator.compare(old_config, new_config)
        assert result['summary']['added'] == 1
        assert result['summary']['deleted'] == 0
        assert result['summary']['modified'] == 0

    def test_compare_deleted_rules(self):
        """测试删除规则检测"""
        old_config = {
            'version': '1.0.0',
            'contraindications': [
                {'id': 'CI001', 'drug_code': 'D001', 'drug_name': '药品A', 'severity': 'severe', 'description': '测试'},
                {'id': 'CI002', 'drug_code': 'D002', 'drug_name': '药品B', 'severity': 'moderate', 'description': '测试2'}
            ]
        }
        new_config = {
            'version': '1.1.0',
            'contraindications': [
                {'id': 'CI001', 'drug_code': 'D001', 'drug_name': '药品A', 'severity': 'severe', 'description': '测试'}
            ]
        }

        result = VersionComparator.compare(old_config, new_config)
        assert result['summary']['added'] == 0
        assert result['summary']['deleted'] == 1
        assert result['summary']['modified'] == 0

    def test_compare_modified_rules(self):
        """测试修改规则检测"""
        old_config = {
            'version': '1.0.0',
            'contraindications': [
                {'id': 'CI001', 'drug_code': 'D001', 'drug_name': '药品A', 'severity': 'severe', 'description': '旧描述'}
            ]
        }
        new_config = {
            'version': '1.1.0',
            'contraindications': [
                {'id': 'CI001', 'drug_code': 'D001', 'drug_name': '药品A', 'severity': 'severe', 'description': '新描述'}
            ]
        }

        result = VersionComparator.compare(old_config, new_config)
        assert result['summary']['added'] == 0
        assert result['summary']['deleted'] == 0
        assert result['summary']['modified'] == 1

    def test_compare_multiple_rule_types(self):
        """测试多类型规则同时变更"""
        old_config = {
            'version': '1.0.0',
            'contraindications': [],
            'ddi_rules': [
                {'id': 'DDI001', 'drug_pair': ['D001', 'D002']}
            ],
            'cumulative_rules': [],
            'indication_rules': []
        }
        new_config = {
            'version': '1.1.0',
            'contraindications': [
                {'id': 'CI001', 'drug_code': 'D001', 'drug_name': '药品A', 'severity': 'severe', 'description': '新增'}
            ],
            'ddi_rules': [],
            'cumulative_rules': [],
            'indication_rules': []
        }

        result = VersionComparator.compare(old_config, new_config)
        assert result['summary']['added'] == 1
        assert result['summary']['deleted'] == 1
        assert result['summary']['modified'] == 0


class TestRuleChange:
    """RuleChange 数据类测试"""

    def test_rule_change_creation(self):
        """测试RuleChange创建"""
        change = RuleChange(
            change_type='added',
            rule_type='contraindication',
            rule_id='CI001',
            description='新增禁忌症规则',
            timestamp=datetime.now()
        )
        assert change.change_type == 'added'
        assert change.rule_type == 'contraindication'
        assert change.rule_id == 'CI001'


class TestRuleUpdateLog:
    """RuleUpdateLog 数据类测试"""

    def test_rule_update_log_creation(self):
        """测试RuleUpdateLog创建"""
        changes = [
            RuleChange('added', 'contraindication', 'CI001', '新增规则', datetime.now())
        ]
        log = RuleUpdateLog(
            old_version='1.0.0',
            new_version='1.1.0',
            old_hash='hash1',
            new_hash='hash2',
            changes=changes
        )
        assert log.old_version == '1.0.0'
        assert log.new_version == '1.1.0'
        assert len(log.changes) == 1


class TestEdgeCases:
    """边界情况测试"""

    @pytest.fixture
    def edge_temp_config_file(self, tmp_path):
        """创建临时配置文件"""
        config = {
            'version': '1.0.0',
            'effective_date': '2024-01-01',
            'description': '测试规则配置',
            'contraindications': [
                {
                    'id': 'CI001',
                    'drug_code': 'D001',
                    'drug_name': '测试药品A',
                    'severity': 'severe',
                    'description': '测试禁忌症'
                }
            ],
            'ddi_rules': [],
            'cumulative_rules': [],
            'indication_rules': []
        }
        config_path = tmp_path / 'boundaries.yaml'
        with open(config_path, 'w', encoding='utf-8') as f:
            yaml.dump(config, f)
        return config_path

    def test_nonexistent_file(self, tmp_path):
        """测试配置文件不存在"""
        nonexistent_path = tmp_path / 'nonexistent.yaml'
        watcher = HotReloadWatcher(str(nonexistent_path))
        assert watcher.current_hash == ""

    def test_empty_config(self, tmp_path):
        """测试空配置文件"""
        config_path = tmp_path / 'empty.yaml'
        with open(config_path, 'w', encoding='utf-8') as f:
            yaml.dump({}, f)

        watcher = HotReloadWatcher(str(config_path))
        assert watcher.current_version == 'unknown'

    def test_invalid_yaml(self, tmp_path):
        """测试无效YAML"""
        config_path = tmp_path / 'invalid.yaml'
        with open(config_path, 'w', encoding='utf-8') as f:
            f.write("invalid: yaml: content:")

        watcher = HotReloadWatcher(str(config_path))
        # 应该不会崩溃，只是版本为unknown
        assert watcher.current_version == 'unknown'

    def test_concurrent_modifications(self, edge_temp_config_file):
        """测试并发修改"""
        watcher = HotReloadWatcher(str(edge_temp_config_file))

        def modify_config():
            for _ in range(3):
                time.sleep(0.05)
                with open(edge_temp_config_file, 'a', encoding='utf-8') as f:
                    f.write(f"\n# Modification at {time.time()}")

        # 启动修改线程
        thread = threading.Thread(target=modify_config)
        thread.start()

        # 主线程检查
        has_changes_detected = False
        for _ in range(10):
            if watcher.has_changed():
                has_changes_detected = True
                break
            time.sleep(0.05)

        thread.join()

        # 如果修改够快，可能检测到
        assert watcher.has_changed()  # 最后应该检测到变化

    def test_thread_safety(self, edge_temp_config_file):
        """测试线程安全"""
        watcher = HotReloadWatcher(str(edge_temp_config_file))

        results = []

        def check_hash():
            for _ in range(10):
                results.append(watcher.current_hash)

        threads = [threading.Thread(target=check_hash) for _ in range(3)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        # 所有线程应该得到一致的结果
        assert len(set(results)) == 1


if __name__ == '__main__':
    pytest.main([__file__, '-v'])