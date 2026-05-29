"""
Unit tests for LLM Gateway
测试LLM接口适配层的各项功能
"""

import pytest
import json
from unittest.mock import patch, MagicMock
from src.llm_judgement import (
    LLMGateway,
    LLMDegradedMode,
    StructuredReviewResult,
    BoundaryTag,
    to_structured_review,
    boundary_tag_from_llm
)


class TestLLMGateway:
    """LLMGateway单元测试"""

    def test_gateway_initialization(self):
        """测试网关初始化"""
        gateway = LLMGateway(
            api_key="test_key",
            api_base="https://test.api.com",
            model="test-model",
            timeout=15
        )
        assert gateway.api_key == "test_key"
        assert gateway.api_base == "https://test.api.com"
        assert gateway.model == "test-model"
        assert gateway.timeout == 15
        assert gateway.degraded_mode is not None

    def test_gateway_initialization_from_env(self):
        """测试从环境变量初始化"""
        with patch.dict('os.environ', {
            'OPENAI_API_KEY': 'env_key',
            'OPENAI_API_BASE': 'https://env.api.com',
            'OPENAI_API_MODEL': 'env-model'
        }):
            gateway = LLMGateway()
            assert gateway.api_key == "env_key"
            assert gateway.api_base == "https://env.api.com"
            assert gateway.model == "env-model"

    def test_degraded_mode_configuration(self):
        """测试降级模式配置"""
        degraded_config = LLMDegradedMode(
            enabled=True,
            fallback_to_rules=True,
            retry_count=5,
            retry_delay=2.0,
            timeout=60
        )
        gateway = LLMGateway(degraded_mode=degraded_config)
        assert gateway.degraded_mode.enabled is True
        assert gateway.degraded_mode.retry_count == 5
        assert gateway.degraded_mode.timeout == 60

    @patch('httpx.Client')
    def test_call_openai_api_success(self, mock_client_class):
        """测试成功调用OpenAI API"""
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "choices": [{
                "message": {
                    "content": '{"boundary_type": "ddi", "severity": "severe", "description": "测试DDI", "confidence": 0.9, "reasoning": "测试推理"}'
                }
            }]
        }

        mock_client = MagicMock()
        mock_client.post.return_value = mock_response
        mock_client.__enter__.return_value = mock_client
        mock_client.__exit__.return_value = None
        mock_client_class.return_value = mock_client

        gateway = LLMGateway(api_key="test_key")
        result = gateway._call_openai_api("test prompt")

        assert result["status"] == "success"
        assert "content" in result

    @patch('httpx.Client')
    def test_call_openai_api_timeout(self, mock_client_class):
        """测试API超时"""
        import httpx

        mock_client = MagicMock()
        mock_client.post.side_effect = httpx.TimeoutException("Request timeout")
        mock_client.__enter__.return_value = mock_client
        mock_client.__exit__.return_value = None
        mock_client_class.return_value = mock_client

        gateway = LLMGateway(api_key="test_key")
        result = gateway._call_openai_api("test prompt", max_retries=2)

        assert result["status"] == "error"
        assert "timeout" in result["error"].lower()

    @patch('httpx.Client')
    def test_call_openai_api_rate_limit(self, mock_client_class):
        """测试API限流"""
        mock_response = MagicMock()
        mock_response.status_code = 429

        mock_client = MagicMock()
        mock_client.post.return_value = mock_response
        mock_client.__enter__.return_value = mock_client
        mock_client.__exit__.return_value = None
        mock_client_class.return_value = mock_client

        gateway = LLMGateway(api_key="test_key")
        result = gateway._call_openai_api("test prompt", max_retries=2)

        assert result["status"] == "error"
        assert "429" in result["error"] or "rate limit" in result["error"].lower()

    @patch('httpx.Client')
    def test_call_openai_api_server_error(self, mock_client_class):
        """测试服务器错误"""
        mock_response = MagicMock()
        mock_response.status_code = 500

        mock_client = MagicMock()
        mock_client.post.return_value = mock_response
        mock_client.__enter__.return_value = mock_client
        mock_client.__exit__.return_value = None
        mock_client_class.return_value = mock_client

        gateway = LLMGateway(api_key="test_key")
        result = gateway._call_openai_api("test prompt", max_retries=2)

        assert result["status"] == "error"
        assert "500" in result["error"]

    @patch('httpx.Client')
    def test_to_structured_review_success(self, mock_client_class):
        """测试结构化审方成功"""
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "choices": [{
                "message": {
                    "content": '{"boundary_type": "contraindication", "severity": "critical", "description": "青霉素过敏", "confidence": 0.95, "reasoning": "患者有青霉素过敏史"}'
                }
            }]
        }

        mock_client = MagicMock()
        mock_client.post.return_value = mock_response
        mock_client.__enter__.return_value = mock_client
        mock_client.__exit__.return_value = None
        mock_client_class.return_value = mock_client

        gateway = LLMGateway(api_key="test_key")
        result = gateway.to_structured_review("患者有青霉素过敏史，现开具阿莫西林")

        assert result.status == "ok"
        assert result.llm_used is True
        assert len(result.boundary_tags) == 1
        assert result.boundary_tags[0].boundary_type == "contraindication"
        assert result.boundary_tags[0].severity == "critical"

    @patch('httpx.Client')
    def test_to_structured_review_json_fallback(self, mock_client_class):
        """测试JSON解析失败时的文本提取"""
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "choices": [{
                "message": {
                    "content": "这是一个测试结果，未发现边界触发"
                }
            }]
        }

        mock_client = MagicMock()
        mock_client.post.return_value = mock_response
        mock_client.__enter__.return_value = mock_client
        mock_client.__exit__.return_value = None
        mock_client_class.return_value = mock_client

        gateway = LLMGateway(api_key="test_key")
        result = gateway.to_structured_review("测试文本")

        assert result.status == "ok"
        assert result.llm_used is True

    @patch('httpx.Client')
    def test_to_structured_review_degraded_mode(self, mock_client_class):
        """测试降级模式触发"""
        import httpx

        mock_client = MagicMock()
        mock_client.post.side_effect = httpx.TimeoutException("timeout")
        mock_client.__enter__.return_value = mock_client
        mock_client.__exit__.return_value = None
        mock_client_class.return_value = mock_client

        gateway = LLMGateway(api_key="test_key")

        # 触发降级模式（连续失败）
        for _ in range(3):
            gateway.to_structured_review("测试文本")

        result = gateway.to_structured_review("测试文本")

        assert result.status == "degraded"
        assert result.llm_used is False
        assert result.rules_applied is True
        assert result.degraded_reason is not None

    def test_parse_llm_json_output(self):
        """测试解析LLM JSON输出"""
        gateway = LLMGateway(api_key="test_key")

        parsed = {
            "boundary_type": "ddi",
            "severity": "severe",
            "description": "药物相互作用",
            "confidence": 0.85,
            "reasoning": "两药联用有相互作用"
        }

        tag = gateway._parse_llm_json_output(parsed)

        assert tag.boundary_type == "ddi"
        assert tag.severity == "severe"
        assert tag.description == "药物相互作用"
        assert tag.confidence == 0.85
        assert tag.reasoning == "两药联用有相互作用"

    def test_extract_boundary_tag_from_text(self):
        """测试从文本提取边界标签"""
        gateway = LLMGateway(api_key="test_key")

        # 测试禁忌症关键词
        tag = gateway._extract_boundary_tag_from_text("发现禁忌症情况")
        assert tag.boundary_type == "contraindication"

        # 测试DDI关键词
        tag = gateway._extract_boundary_tag_from_text("存在药物相互作用")
        assert tag.boundary_type == "ddi"

        # 测试严重程度
        tag = gateway._extract_boundary_tag_from_text("严重问题")
        assert tag.severity == "severe"

    def test_boundary_tag_from_llm(self):
        """测试从LLM输出提取边界标签"""
        gateway = LLMGateway(api_key="test_key")

        raw_output = '{"boundary_type": "cumulative", "severity": "moderate", "description": "累计用量超标", "confidence": 0.8, "reasoning": "7天内累计用量超过阈值"}'
        tag = gateway.boundary_tag_from_llm(raw_output)

        assert tag.boundary_type == "cumulative"
        assert tag.severity == "moderate"
        assert tag.confidence == 0.8

    def test_get_status(self):
        """测试获取网关状态"""
        gateway = LLMGateway(api_key="test_key")
        status = gateway.get_status()

        assert "status" in status
        assert "consecutive_failures" in status
        assert "model" in status
        assert "api_base" in status

    def test_check_health_success(self):
        """测试健康检查成功"""
        gateway = LLMGateway(api_key="test_key")

        with patch.object(gateway, 'to_structured_review') as mock_review:
            mock_review.return_value = StructuredReviewResult(
                status="ok",
                llm_used=True,
                rules_applied=False,
                boundary_tags=[]
            )
            assert gateway.check_health() is True

    def test_check_health_failure(self):
        """测试健康检查失败"""
        gateway = LLMGateway(api_key="test_key")

        with patch.object(gateway, 'to_structured_review') as mock_review:
            mock_review.side_effect = Exception("Service error")
            assert gateway.check_health() is False


class TestStructuredReviewResult:
    """StructuredReviewResult数据类测试"""

    def test_result_creation(self):
        """测试结果创建"""
        tag = BoundaryTag(
            boundary_type="ddi",
            severity="severe",
            description="测试",
            confidence=0.9,
            reasoning="测试推理"
        )
        result = StructuredReviewResult(
            status="ok",
            llm_used=True,
            rules_applied=False,
            boundary_tags=[tag]
        )

        assert result.status == "ok"
        assert result.llm_used is True
        assert len(result.boundary_tags) == 1

    def test_degraded_result(self):
        """测试降级结果"""
        result = StructuredReviewResult(
            status="degraded",
            llm_used=False,
            rules_applied=True,
            boundary_tags=[],
            degraded_reason="API timeout"
        )

        assert result.status == "degraded"
        assert result.llm_used is False
        assert result.rules_applied is True
        assert result.degraded_reason == "API timeout"


class TestBoundaryTag:
    """BoundaryTag数据类测试"""

    def test_tag_creation(self):
        """测试标签创建"""
        tag = BoundaryTag(
            boundary_type="contraindication",
            severity="critical",
            description="过敏反应",
            confidence=0.99,
            reasoning="患者对青霉素过敏"
        )

        assert tag.boundary_type == "contraindication"
        assert tag.severity == "critical"
        assert tag.confidence == 0.99


class TestConvenienceFunctions:
    """便捷函数测试"""

    def test_to_structured_review_with_existing_gateway(self):
        """测试便捷函数使用已存在的gateway"""
        gateway = LLMGateway(api_key="test_key")
        clinical_text = "患者有青霉素过敏史"

        # Mock the gateway
        with patch.object(gateway, 'to_structured_review') as mock_review:
            mock_review.return_value = StructuredReviewResult(
                status="ok",
                llm_used=True,
                rules_applied=False,
                boundary_tags=[]
            )

            result = to_structured_review(clinical_text, gateway)
            mock_review.assert_called_once_with(clinical_text)

    def test_boundary_tag_from_llm_with_gateway(self):
        """测试带gateway参数的边界标签提取"""
        gateway = LLMGateway(api_key="test_key")
        raw_output = '{"boundary_type": "indication", "severity": "mild", "description": "适应症不符", "confidence": 0.7, "reasoning": "无适应症"}'

        tag = boundary_tag_from_llm(raw_output, gateway)

        assert tag.boundary_type == "indication"
        assert tag.severity == "mild"


class TestDegradedMode:
    """降级模式测试"""

    def test_degraded_mode_object(self):
        """测试降级模式对象"""
        mode = LLMDegradedMode(
            enabled=True,
            fallback_to_rules=True,
            retry_count=5,
            retry_delay=2.0,
            timeout=60
        )

        assert mode.enabled is True
        assert mode.fallback_to_rules is True
        assert mode.retry_count == 5

    def test_enter_degraded_mode(self):
        """测试进入降级模式"""
        gateway = LLMGateway(api_key="test_key")
        gateway._status = gateway._status.__class__.NORMAL

        gateway._enter_degraded_mode("Test reason")

        assert gateway._status.value == "degraded"
        assert gateway._consecutive_failures >= 1

    def test_exit_degraded_mode(self):
        """测试退出降级模式"""
        gateway = LLMGateway(api_key="test_key")
        gateway._status = gateway._status.__class__.DEGRADED

        gateway._exit_degraded_mode()

        assert gateway._status.value == "normal"
        assert gateway._consecutive_failures == 0


if __name__ == "__main__":
    pytest.main([__file__, "-v"])