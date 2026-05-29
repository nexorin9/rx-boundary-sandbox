"""
Unit tests for LLM degraded mode recovery
测试LLM不可用时的降级路径与恢复机制
"""

import pytest
import json
import time
from unittest.mock import patch, MagicMock
from src.llm_judgement import (
    LLMGateway,
    LLMDegradedMode,
    StructuredReviewResult,
    BoundaryTag,
)


class TestLLMDegradedModeRecovery:
    """LLM降级模式与恢复测试"""

    def test_enter_degraded_mode_starts_recovery_polling(self):
        """测试进入降级模式时启动恢复探测"""
        gateway = LLMGateway(api_key="test_key")

        # Ensure no recovery thread running
        assert gateway._recovery_thread is None or not gateway._recovery_thread.is_alive()

        gateway._enter_degraded_mode("Test reason")

        # Recovery thread should be started
        assert gateway._recovery_thread is not None
        assert gateway._recovery_thread.is_alive()

        # Cleanup
        gateway._stop_recovery_polling()

    def test_exit_degraded_mode_stops_recovery_polling(self):
        """测试退出降级模式时停止恢复探测"""
        gateway = LLMGateway(api_key="test_key")
        gateway._status = gateway._status.__class__.DEGRADED

        # Start recovery polling first
        gateway._start_recovery_polling()
        assert gateway._recovery_thread is not None

        gateway._exit_degraded_mode()

        # Recovery thread should be stopped
        # Note: after exit_degraded_mode, _recovery_thread is set to None
        assert gateway._recovery_thread is None

    def test_recovery_polling_loop_probes_health(self):
        """测试恢复探测循环会探测LLM健康状态"""
        gateway = LLMGateway(api_key="test_key")
        gateway._status = gateway._status.__class__.DEGRADED
        gateway._stop_recovery_thread.clear()

        with patch.object(gateway, '_probe_llm_health') as mock_probe:
            mock_probe.return_value = True  # Simulate LLM recovered

            # Run one iteration of polling loop
            gateway._recovery_polling_loop()

            mock_probe.assert_called_once()

    def test_recovery_polling_loop_continues_when_not_recovered(self):
        """测试LLM未恢复时继续探测"""
        gateway = LLMGateway(api_key="test_key")
        gateway._status = gateway._status.__class__.DEGRADED
        gateway._recovery_interval = 0.01  # Short interval for fast test

        # Track how many times probe was called
        probe_call_count = [0]

        original_probe = gateway._probe_llm_health

        def counting_probe():
            probe_call_count[0] += 1
            return False  # LLM still down

        # Patch the method directly on the instance
        gateway._probe_llm_health = counting_probe

        sleep_calls = [0]
        original_sleep = time.sleep

        def mock_sleep(seconds):
            sleep_calls[0] += 1
            if sleep_calls[0] >= 2:
                gateway._stop_recovery_thread.set()
            else:
                original_sleep(0.001)

        with patch.object(time, 'sleep', mock_sleep):
            gateway._recovery_polling_loop()

        # Should have probed at least once before stopping
        assert probe_call_count[0] >= 1

    def test_probe_llm_health_success(self):
        """测试LLM健康探测成功"""
        gateway = LLMGateway(api_key="test_key")

        mock_response = MagicMock()
        mock_response.status_code = 200

        with patch('httpx.Client') as mock_client_class:
            mock_client = MagicMock()
            mock_client.post.return_value = mock_response
            mock_client.__enter__.return_value = mock_client
            mock_client.__exit__.return_value = None
            mock_client_class.return_value = mock_client

            result = gateway._probe_llm_health()

            assert result is True

    def test_probe_llm_health_failure(self):
        """测试LLM健康探测失败"""
        gateway = LLMGateway(api_key="test_key")

        with patch('httpx.Client') as mock_client_class:
            mock_client = MagicMock()
            mock_client.post.side_effect = Exception("Connection failed")
            mock_client.__enter__.return_value = mock_client
            mock_client.__exit__.return_value = None
            mock_client_class.return_value = mock_client

            result = gateway._probe_llm_health()

            assert result is False

    def test_stop_recovery_polling_sets_event(self):
        """测试停止恢复探测设置事件标志"""
        gateway = LLMGateway(api_key="test_key")
        gateway._start_recovery_polling()

        assert gateway._stop_recovery_thread.is_set() is False

        gateway._stop_recovery_polling()

        assert gateway._stop_recovery_thread.is_set() is True

    def test_degraded_result_structure(self):
        """测试降级结果结构"""
        gateway = LLMGateway(api_key="test_key")

        result = gateway._generate_degraded_result("API timeout")

        assert result.status == "degraded"
        assert result.llm_used is False
        assert result.rules_applied is True
        assert result.degraded_reason == "API timeout"
        assert len(result.boundary_tags) == 1
        assert result.boundary_tags[0].boundary_type == "unknown"
        assert result.boundary_tags[0].description == "建议人工复核"

    def test_consecutive_failures_triggers_degraded(self):
        """测试连续失败触发降级模式"""
        gateway = LLMGateway(api_key="test_key")

        # Simulate 3 consecutive failures
        for _ in range(3):
            gateway._enter_degraded_mode("Test failure")

        assert gateway._status.value == "degraded"

        # Cleanup
        gateway._stop_recovery_polling()

    def test_recovery_polling_respects_interval(self):
        """测试恢复探测遵循间隔时间"""
        gateway = LLMGateway(api_key="test_key")
        gateway._recovery_interval = 0.1  # Short interval for test
        gateway._status = gateway._status.__class__.DEGRADED

        sleep_times = []
        original_sleep = time.sleep

        def mock_sleep(seconds):
            sleep_times.append(seconds)
            gateway._stop_recovery_thread.set()  # Stop after first sleep

        with patch.object(time, 'sleep', mock_sleep):
            with patch.object(gateway, '_probe_llm_health', return_value=False):
                gateway._recovery_polling_loop()

        # Should have slept once with our interval
        assert len(sleep_times) == 1
        assert abs(sleep_times[0] - 0.1) < 0.01

    def test_atexit_handler_cleanup(self):
        """测试atexit处理器清理"""
        gateway = LLMGateway(api_key="test_key")
        gateway._start_recovery_polling()

        # Call the stop method directly (atexit would call this)
        gateway._stop_recovery_polling()

        assert gateway._stop_recovery_thread.is_set()
        assert gateway._recovery_thread is None


class TestLLMDegradedResultLogging:
    """降级结果日志测试"""

    def test_degraded_result_contains_reason(self):
        """测试降级结果包含原因"""
        gateway = LLMGateway(api_key="test_key")

        result = gateway._generate_degraded_result("Rate limit exceeded")

        assert "Rate limit" in result.degraded_reason
        assert result.boundary_tags[0].reasoning == "LLM不可用: Rate limit exceeded"

    def test_multiple_degraded_results_preserve_history(self):
        """测试多次降级保留历史"""
        gateway = LLMGateway(api_key="test_key")

        gateway._enter_degraded_mode("First failure")
        assert gateway._consecutive_failures == 1

        gateway._enter_degraded_mode("Second failure")
        assert gateway._consecutive_failures == 2

        # Cleanup
        gateway._stop_recovery_polling()


class TestDegradedModeIntegration:
    """降级模式集成测试"""

    def test_to_structured_review_in_degraded_mode_returns_degraded_result(self):
        """测试在降级模式下to_structured_review返回降级结果"""
        gateway = LLMGateway(api_key="test_key")
        gateway._status = gateway._status.__class__.DEGRADED
        gateway._consecutive_failures = 3

        result = gateway.to_structured_review("Patient has allergy")

        assert result.status == "degraded"
        assert result.llm_used is False
        assert result.rules_applied is True

    def test_successful_call_after_degraded_exits_mode(self):
        """测试降级后成功调用退出降级模式"""
        gateway = LLMGateway(api_key="test_key")
        gateway._enter_degraded_mode("Initial failure")

        # Simulate successful API call by calling _exit_degraded_mode
        gateway._exit_degraded_mode()

        # Detection should now return False (no longer degraded)
        is_degraded = gateway._detect_degraded_mode()
        assert is_degraded is False

        # Cleanup
        gateway._stop_recovery_polling()

        # Cleanup
        gateway._stop_recovery_polling()


if __name__ == "__main__":
    pytest.main([__file__, "-v"])