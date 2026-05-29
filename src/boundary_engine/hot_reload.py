"""
HotReloadWatcher - 边界规则热更新监控器
监控 config/boundaries.yaml 变化，支持运行时重载规则配置
"""

import time
import hashlib
import json
import threading
import logging
from pathlib import Path
from typing import Optional, Callable, Dict, Any, List
from dataclasses import dataclass, field
from datetime import datetime

logger = logging.getLogger(__name__)


@dataclass
class RuleChange:
    """规则变更记录"""
    change_type: str  # 'added', 'modified', 'deleted'
    rule_type: str  # 'contraindication', 'ddi', 'cumulative', 'indication'
    rule_id: str
    description: str
    timestamp: datetime


@dataclass
class RuleUpdateLog:
    """规则更新日志"""
    old_version: str
    new_version: str
    old_hash: str
    new_hash: str
    changes: List[RuleChange] = field(default_factory=list)
    timestamp: datetime = field(default_factory=datetime.now)


class HotReloadWatcher:
    """
    边界规则热更新监控器
    监控配置文件变化，支持增量更新和热生效
    """

    def __init__(
        self,
        boundaries_yaml_path: str,
        on_reload: Optional[Callable[['HotReloadWatcher'], None]] = None,
        check_interval: float = 2.0
    ):
        self.boundaries_yaml_path = Path(boundaries_yaml_path)
        self.on_reload = on_reload
        self.check_interval = check_interval
        self._current_hash: Optional[str] = None
        self._current_version: Optional[str] = None
        self._running = False
        self._watcher_thread: Optional[threading.Thread] = None
        self._update_logs: List[RuleUpdateLog] = []
        self._callbacks: List[Callable[[RuleUpdateLog], None]] = []

        # 初始化时计算当前hash
        self._compute_current_hash()

    def _compute_current_hash(self) -> str:
        """计算当前配置文件的哈希"""
        try:
            with open(self.boundaries_yaml_path, 'r', encoding='utf-8') as f:
                content = f.read()
            self._current_hash = hashlib.sha256(content.encode('utf-8')).hexdigest()[:16]
            return self._current_hash
        except Exception as e:
            logger.warning(f"无法读取配置文件计算哈希: {e}")
            self._current_hash = None
            return ""

    def _compute_version(self) -> str:
        """从配置文件读取版本信息"""
        import yaml
        try:
            with open(self.boundaries_yaml_path, 'r', encoding='utf-8') as f:
                config = yaml.safe_load(f)
            return config.get('version', 'unknown') if config else 'unknown'
        except Exception as e:
            logger.warning(f"无法读取配置文件版本: {e}")
            return 'unknown'

    def has_changed(self) -> bool:
        """检查配置文件是否已变更"""
        try:
            with open(self.boundaries_yaml_path, 'r', encoding='utf-8') as f:
                content = f.read()
            new_hash = hashlib.sha256(content.encode('utf-8')).hexdigest()[:16]
            changed = new_hash != self._current_hash
            if changed:
                logger.info(f"检测到配置变更: {self._current_hash} -> {new_hash}")
            return changed
        except Exception as e:
            logger.error(f"检查配置变更失败: {e}")
            return False

    def _detect_changes(self, old_config: Dict, new_config: Dict) -> List[RuleChange]:
        """检测两个配置版本之间的变更"""
        changes: List[RuleChange] = []

        rule_types = [
            ('contraindications', 'contraindication'),
            ('ddi_rules', 'ddi'),
            ('cumulative_rules', 'cumulative'),
            ('indication_rules', 'indication')
        ]

        for yaml_key, rule_type in rule_types:
            old_rules = {r.get('id'): r for r in old_config.get(yaml_key, [])}
            new_rules = {r.get('id'): r for r in new_config.get(yaml_key, [])}

            # 检测新增
            for rule_id in set(new_rules.keys()) - set(old_rules.keys()):
                changes.append(RuleChange(
                    change_type='added',
                    rule_type=rule_type,
                    rule_id=rule_id,
                    description=f'新增{rule_type}规则: {rule_id}'
                ))

            # 检测删除
            for rule_id in set(old_rules.keys()) - set(new_rules.keys()):
                changes.append(RuleChange(
                    change_type='deleted',
                    rule_type=rule_type,
                    rule_id=rule_id,
                    description=f'删除{rule_type}规则: {rule_id}'
                ))

            # 检测修改
            for rule_id in set(new_rules.keys()) & set(old_rules.keys()):
                if old_rules[rule_id] != new_rules[rule_id]:
                    changes.append(RuleChange(
                        change_type='modified',
                        rule_type=rule_type,
                        rule_id=rule_id,
                        description=f'修改{rule_type}规则: {rule_id}'
                    ))

        return changes

    def check_and_reload(self, old_config: Optional[Dict] = None) -> bool:
        """
        检查配置变更并执行热更新
        返回True表示发生了热更新
        """
        if not self.has_changed():
            return False

        old_version = self._current_version or self._compute_version()
        old_hash = self._current_hash or ""

        # 读取新配置
        import yaml
        try:
            with open(self.boundaries_yaml_path, 'r', encoding='utf-8') as f:
                new_config = yaml.safe_load(f)
        except Exception as e:
            logger.error(f"读取新配置失败: {e}")
            return False

        # 检测变更
        if old_config:
            changes = self._detect_changes(old_config, new_config)
        else:
            changes = []

        # 更新版本和哈希
        new_version = new_config.get('version', 'unknown') if new_config else 'unknown'
        new_hash = self._compute_current_hash()

        # 记录更新日志
        update_log = RuleUpdateLog(
            old_version=old_version,
            new_version=new_version,
            old_hash=old_hash,
            new_hash=new_hash,
            changes=changes
        )
        self._update_logs.append(update_log)

        # 更新当前状态
        self._current_version = new_version
        self._current_hash = new_hash

        logger.info(
            f"规则热更新: {old_version}({old_hash}) -> {new_version}({new_hash}), "
            f"变更 {len(changes)} 条"
        )

        # 执行回调
        for callback in self._callbacks:
            try:
                callback(update_log)
            except Exception as e:
                logger.error(f"热更新回调执行失败: {e}")

        # 执行on_reload回调
        if self.on_reload:
            try:
                self.on_reload(self)
            except Exception as e:
                logger.error(f"热更新回调函数执行失败: {e}")

        return True

    def start_watching(self) -> None:
        """启动后台监控线程"""
        if self._running:
            logger.warning("热更新监控已在运行中")
            return

        self._running = True
        self._watcher_thread = threading.Thread(target=self._watch_loop, daemon=True)
        self._watcher_thread.start()
        logger.info("热更新监控已启动")

    def stop_watching(self) -> None:
        """停止后台监控线程"""
        self._running = False
        if self._watcher_thread:
            self._watcher_thread.join(timeout=5.0)
            self._watcher_thread = None
        logger.info("热更新监控已停止")

    def _watch_loop(self) -> None:
        """监控循环"""
        while self._running:
            try:
                self.check_and_reload()
            except Exception as e:
                logger.error(f"热更新检查失败: {e}")
            time.sleep(self.check_interval)

    def register_callback(self, callback: Callable[[RuleUpdateLog], None]) -> None:
        """注册热更新回调函数"""
        self._callbacks.append(callback)

    def get_update_logs(self) -> List[RuleUpdateLog]:
        """获取所有更新日志"""
        return self._update_logs.copy()

    def get_latest_update(self) -> Optional[RuleUpdateLog]:
        """获取最新的更新日志"""
        return self._update_logs[-1] if self._update_logs else None

    @property
    def current_hash(self) -> str:
        """获取当前配置哈希"""
        return self._current_hash or ""

    @property
    def current_version(self) -> str:
        """获取当前版本"""
        return self._current_version or self._compute_version()

    def diff_versions(self, old_version: str, new_version: str) -> Dict[str, Any]:
        """
        计算两个版本之间的差异
        需要传入旧配置和新配置内容
        """
        import yaml

        # 读取配置文件（这里简化处理，实际需要外部传入或从文件历史读取）
        try:
            with open(self.boundaries_yaml_path, 'r', encoding='utf-8') as f:
                new_config = yaml.safe_load(f)
        except Exception as e:
            logger.error(f"读取配置失败: {e}")
            return {'error': str(e)}

        # 生成版本对比报告
        return {
            'old_version': old_version,
            'new_version': new_version,
            'version_changed': old_version != new_version,
            'current_hash': self._current_hash,
            'config_path': str(self.boundaries_yaml_path),
            'timestamp': datetime.now().isoformat()
        }


class VersionComparator:
    """规则版本比对工具"""

    @staticmethod
    def compare(old_config: Dict, new_config: Dict) -> Dict[str, Any]:
        """
        比对两个配置版本的差异
        返回详细的差异报告
        """
        changes: List[Dict[str, Any]] = []

        rule_types = [
            ('contraindications', '禁忌症'),
            ('ddi_rules', '药物相互作用'),
            ('cumulative_rules', '累计用量'),
            ('indication_rules', '适应症')
        ]

        for yaml_key, type_name in rule_types:
            old_rules = {r.get('id'): r for r in old_config.get(yaml_key, [])}
            new_rules = {r.get('id'): r for r in new_config.get(yaml_key, [])}

            # 新增规则
            for rule_id in sorted(set(new_rules.keys()) - set(old_rules.keys())):
                changes.append({
                    'type': 'added',
                    'rule_type': type_name,
                    'rule_id': rule_id,
                    'details': new_rules[rule_id]
                })

            # 删除规则
            for rule_id in sorted(set(old_rules.keys()) - set(new_rules.keys())):
                changes.append({
                    'type': 'deleted',
                    'rule_type': type_name,
                    'rule_id': rule_id,
                    'details': old_rules[rule_id]
                })

            # 修改的规则
            for rule_id in sorted(set(new_rules.keys()) & set(old_rules.keys())):
                if old_rules[rule_id] != new_rules[rule_id]:
                    changes.append({
                        'type': 'modified',
                        'rule_type': type_name,
                        'rule_id': rule_id,
                        'old_details': old_rules[rule_id],
                        'new_details': new_rules[rule_id]
                    })

        return {
            'old_version': old_config.get('version', 'unknown'),
            'new_version': new_config.get('version', 'unknown'),
            'total_changes': len(changes),
            'changes': changes,
            'summary': {
                'added': len([c for c in changes if c['type'] == 'added']),
                'deleted': len([c for c in changes if c['type'] == 'deleted']),
                'modified': len([c for c in changes if c['type'] == 'modified'])
            }
        }


def create_update_log_entry(
    old_version: str,
    new_version: str,
    old_hash: str,
    new_hash: str,
    changes: Optional[List[RuleChange]] = None
) -> RuleUpdateLog:
    """创建规则更新日志条目"""
    return RuleUpdateLog(
        old_version=old_version,
        new_version=new_version,
        old_hash=old_hash,
        new_hash=new_hash,
        changes=changes or [],
        timestamp=datetime.now()
    )