"""
LLMGateway - LLM接口适配层
封装OpenAI API调用（含重试、超时、降级）
将非结构化临床文本转为结构化边界判断
"""

import json
import os
import time
import threading
import httpx
from typing import Dict, List, Optional, Any, Callable
from dataclasses import dataclass, field
from enum import Enum
import logging
import atexit

logger = logging.getLogger(__name__)


class LLMStatus(Enum):
    """LLM服务状态"""
    NORMAL = "normal"
    DEGRADED = "degraded"
    UNAVAILABLE = "unavailable"


@dataclass
class BoundaryTag:
    """边界触发标记"""
    boundary_type: str  # contraindication, ddi, cumulative, indication, unknown
    severity: str  # mild, moderate, severe, critical
    description: str
    confidence: float  # 0.0 - 1.0
    reasoning: str  # 推理理由


@dataclass
class StructuredReviewResult:
    """结构化审方结果"""
    status: str  # ok, degraded, error
    llm_used: bool
    rules_applied: bool
    boundary_tags: List[BoundaryTag]
    raw_output: Optional[str] = None
    error_message: Optional[str] = None
    degraded_reason: Optional[str] = None


@dataclass
class LLMDegradedMode:
    """LLM降级模式配置"""
    enabled: bool = True
    fallback_to_rules: bool = True
    retry_count: int = 3
    retry_delay: float = 1.0
    timeout: int = 30


class LLMGateway:
    """LLM接口适配层"""

    def __init__(
        self,
        api_key: Optional[str] = None,
        api_base: Optional[str] = None,
        model: Optional[str] = None,
        timeout: int = 30,
        degraded_mode: Optional[LLMDegradedMode] = None
    ):
        self.api_key = api_key or os.getenv("OPENAI_API_KEY", "dummy_key_for_testing")
        self.api_base = api_base or os.getenv("OPENAI_API_BASE", "https://api.openai.com/v1")
        self.model = model or os.getenv("OPENAI_API_MODEL", "gpt-4o-mini")
        self.timeout = timeout

        if degraded_mode is None:
            degraded_mode = LLMDegradedMode()
        self.degraded_mode = degraded_mode

        self._status = LLMStatus.NORMAL
        self._consecutive_failures = 0
        self._last_success_time: Optional[float] = None

        # Recovery polling thread for degraded mode
        self._recovery_thread: Optional[threading.Thread] = None
        self._recovery_interval = 30  # seconds between recovery probes
        self._stop_recovery_thread = threading.Event()
        atexit.register(self._stop_recovery_polling)

        # Prompt template for structured prescription review
        self._review_prompt_template = """你是一个AI处方审核助手。请分析以下临床文本，判断是否存在边界触发情况。

临床文本：
{clinical_text}

请以JSON格式输出结构化判断结果：
{{
  "boundary_type": "contraindication|ddi|cumulative|indication|unknown",
  "severity": "mild|moderate|severe|critical",
  "description": "具体描述",
  "confidence": 0.0-1.0,
  "reasoning": "推理理由"
}}

如果不存在边界触发，返回：
{{
  "boundary_type": "pass",
  "severity": "none",
  "description": "无边界触发",
  "confidence": 1.0,
  "reasoning": "未发现禁忌症、药物相互作用、累计用量超标或适应症不符的情况"
}}"""

    def _call_openai_api(self, prompt: str, max_retries: int = 3) -> Dict[str, Any]:
        """
        调用OpenAI API
        包含重试、超时处理逻辑
        """
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json"
        }

        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": "你是一个专业的医疗AI助手，负责审核处方的安全性。"},
                {"role": "user", "content": prompt}
            ],
            "temperature": 0.1,
            "max_tokens": 500
        }

        last_error = None

        for attempt in range(max_retries):
            try:
                with httpx.Client(timeout=self.timeout) as client:
                    response = client.post(
                        f"{self.api_base}/chat/completions",
                        headers=headers,
                        json=payload
                    )

                    if response.status_code == 200:
                        result = response.json()
                        return {
                            "status": "success",
                            "content": result["choices"][0]["message"]["content"]
                        }
                    elif response.status_code == 429:
                        # Rate limit - retry with backoff
                        wait_time = (attempt + 1) * 2.0
                        logger.warning(f"Rate limit hit, waiting {wait_time}s before retry")
                        time.sleep(wait_time)
                        last_error = f"Rate limit (429)"
                    elif response.status_code >= 500:
                        # Server error - retry
                        wait_time = (attempt + 1) * 1.0
                        logger.warning(f"Server error {response.status_code}, retry {attempt + 1}/{max_retries}")
                        time.sleep(wait_time)
                        last_error = f"Server error ({response.status_code})"
                    else:
                        last_error = f"HTTP {response.status_code}"
                        break

            except httpx.TimeoutException:
                last_error = "Request timeout"
                logger.warning(f"Request timeout, attempt {attempt + 1}/{max_retries}")
                time.sleep(1.0)
            except Exception as e:
                last_error = str(e)
                logger.error(f"Unexpected error calling LLM API: {e}")
                break

        return {
            "status": "error",
            "error": last_error
        }

    def _detect_degraded_mode(self) -> bool:
        """检测是否应进入降级模式"""
        if self._consecutive_failures >= 3:
            return True

        # 检查是否LLM服务已恢复
        if self._status == LLMStatus.DEGRADED and self._last_success_time:
            time_since_success = time.time() - self._last_success_time
            if time_since_success > 60:  # 60秒内无成功调用，考虑恢复
                return False  # 尝试恢复正常模式

        return self._status == LLMStatus.DEGRADED

    def _enter_degraded_mode(self, reason: str):
        """进入降级模式"""
        self._status = LLMStatus.DEGRADED
        self._consecutive_failures += 1
        logger.warning(f"LLM Gateway entering degraded mode: {reason}")
        # Start recovery polling to detect when LLM comes back
        self._start_recovery_polling()

    def _exit_degraded_mode(self):
        """退出降级模式，恢复正常"""
        self._status = LLMStatus.NORMAL
        self._consecutive_failures = 0
        logger.info("LLM Gateway recovered to normal mode")
        self._stop_recovery_polling()

    def _start_recovery_polling(self):
        """启动恢复探测线程"""
        if self._recovery_thread is not None and self._recovery_thread.is_alive():
            return  # Already polling

        self._stop_recovery_thread.clear()
        self._recovery_thread = threading.Thread(
            target=self._recovery_polling_loop,
            daemon=True,
            name="llm-recovery-poller"
        )
        self._recovery_thread.start()
        logger.info("LLM recovery polling thread started")

    def _stop_recovery_polling(self):
        """停止恢复探测线程"""
        self._stop_recovery_thread.set()
        if self._recovery_thread is not None:
            self._recovery_thread.join(timeout=5)
            self._recovery_thread = None
        logger.info("LLM recovery polling thread stopped")

    def _recovery_polling_loop(self):
        """恢复探测循环"""
        while not self._stop_recovery_thread.is_set():
            time.sleep(self._recovery_interval)

            if self._stop_recovery_thread.is_set():
                break

            # Probe LLM health
            if self._probe_llm_health():
                logger.info("LLM service recovered, exiting degraded mode")
                self._exit_degraded_mode()
                return  # Exit the polling loop after recovery
            # If probe fails, continue looping to retry

    def _probe_llm_health(self) -> bool:
        """探测LLM服务是否恢复"""
        try:
            c = httpx.Client(timeout=10)
            resp = c.post(
                f"{self.api_base}/chat/completions",
                headers={"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"},
                json={"model": self.model, "messages": [{"role": "system", "content": "You are a helpful assistant."}, {"role": "user", "content": "ping"}], "max_tokens": 5}
            )
            c.close()
            return resp.status_code == 200
        except Exception as exc:
            logger.debug(f"LLM health probe failed: {exc}")
            return False

    def to_structured_review(self, clinical_text: str) -> StructuredReviewResult:
        """
        将临床文本转为结构化边界判断

        Args:
            clinical_text: 非结构化临床文本（诊断、处方、过敏史等）

        Returns:
            StructuredReviewResult: 结构化审方结果
        """
        # 检查是否处于降级模式
        if self._detect_degraded_mode():
            return self._generate_degraded_result("LLM service in degraded mode")

        try:
            prompt = self._review_prompt_template.format(clinical_text=clinical_text)
            api_result = self._call_openai_api(prompt)

            if api_result["status"] == "success":
                self._consecutive_failures = 0
                self._last_success_time = time.time()

                # 解析LLM输出
                raw_output = api_result["content"]
                try:
                    # 尝试解析JSON
                    parsed = json.loads(raw_output)
                    boundary_tag = self._parse_llm_json_output(parsed)
                    return StructuredReviewResult(
                        status="ok",
                        llm_used=True,
                        rules_applied=False,
                        boundary_tags=[boundary_tag],
                        raw_output=raw_output
                    )
                except json.JSONDecodeError:
                    # JSON解析失败，尝试提取
                    boundary_tag = self._extract_boundary_tag_from_text(raw_output)
                    return StructuredReviewResult(
                        status="ok",
                        llm_used=True,
                        rules_applied=False,
                        boundary_tags=[boundary_tag],
                        raw_output=raw_output
                    )
            else:
                # API调用失败
                self._enter_degraded_mode(api_result.get("error", "Unknown error"))
                return self._generate_degraded_result(api_result.get("error", "API call failed"))

        except Exception as e:
            logger.error(f"Error in to_structured_review: {e}")
            self._enter_degraded_mode(str(e))
            return self._generate_degraded_result(str(e))

    def _parse_llm_json_output(self, parsed: Dict[str, Any]) -> BoundaryTag:
        """解析LLM的JSON输出"""
        return BoundaryTag(
            boundary_type=parsed.get("boundary_type", "unknown"),
            severity=parsed.get("severity", "mild"),
            description=parsed.get("description", ""),
            confidence=float(parsed.get("confidence", 0.5)),
            reasoning=parsed.get("reasoning", "")
        )

    def _extract_boundary_tag_from_text(self, text: str) -> BoundaryTag:
        """从非结构化文本中提取边界标签"""
        text_lower = text.lower()

        # 简单关键词匹配
        if "contraindication" in text_lower or "禁忌" in text_lower:
            boundary_type = "contraindication"
        elif "ddi" in text_lower or "相互作用" in text_lower:
            boundary_type = "ddi"
        elif "cumulative" in text_lower or "累计" in text_lower:
            boundary_type = "cumulative"
        elif "indication" in text_lower or "适应症" in text_lower:
            boundary_type = "indication"
        else:
            boundary_type = "unknown"

        if "critical" in text_lower or "危急" in text_lower:
            severity = "critical"
        elif "severe" in text_lower or "严重" in text_lower:
            severity = "severe"
        elif "moderate" in text_lower or "中等" in text_lower:
            severity = "moderate"
        elif "mild" in text_lower or "轻微" in text_lower:
            severity = "mild"
        else:
            severity = "mild"

        return BoundaryTag(
            boundary_type=boundary_type,
            severity=severity,
            description=text.strip(),
            confidence=0.5,
            reasoning="Extracted from text fallback"
        )

    def _generate_degraded_result(self, reason: str) -> StructuredReviewResult:
        """生成降级模式结果"""
        return StructuredReviewResult(
            status="degraded",
            llm_used=False,
            rules_applied=True,
            boundary_tags=[
                BoundaryTag(
                    boundary_type="unknown",
                    severity="mild",
                    description="建议人工复核",
                    confidence=0.0,
                    reasoning=f"LLM不可用: {reason}"
                )
            ],
            degraded_reason=reason
        )

    def boundary_tag_from_llm(self, raw_output: str) -> BoundaryTag:
        """
        从LLM原始输出中提取边界触发标记

        Args:
            raw_output: LLM原始输出文本

        Returns:
            BoundaryTag: 边界触发标记
        """
        try:
            parsed = json.loads(raw_output)
            return self._parse_llm_json_output(parsed)
        except json.JSONDecodeError:
            return self._extract_boundary_tag_from_text(raw_output)

    def get_status(self) -> Dict[str, Any]:
        """获取LLM网关状态"""
        return {
            "status": self._status.value,
            "consecutive_failures": self._consecutive_failures,
            "last_success_time": self._last_success_time,
            "model": self.model,
            "api_base": self.api_base
        }

    def check_health(self) -> bool:
        """健康检查，检测LLM是否可用"""
        try:
            test_result = self.to_structured_review("测试文本")
            return test_result.status == "ok"
        except Exception:
            return False


def to_structured_review(clinical_text: str, gateway: Optional[LLMGateway] = None) -> StructuredReviewResult:
    """
    将临床文本转为结构化边界判断（便捷函数）

    Args:
        clinical_text: 临床文本
        gateway: LLMGateway实例，若为None则创建默认实例

    Returns:
        StructuredReviewResult: 结构化审方结果
    """
    if gateway is None:
        gateway = _default_gateway

    return gateway.to_structured_review(clinical_text)


def boundary_tag_from_llm(raw_output: str, gateway: Optional[LLMGateway] = None) -> BoundaryTag:
    """
    从LLM原始输出中提取边界触发标记（便捷函数）

    Args:
        raw_output: LLM原始输出
        gateway: LLMGateway实例

    Returns:
        BoundaryTag: 边界触发标记
    """
    if gateway is None:
        gateway = _default_gateway

    return gateway.boundary_tag_from_llm(raw_output)


# 全局默认gateway实例
_default_gateway: Optional[LLMGateway] = None


def init_default_gateway(
    api_key: Optional[str] = None,
    api_base: Optional[str] = None,
    model: Optional[str] = None,
    timeout: int = 30
) -> LLMGateway:
    """初始化默认LLMGateway实例"""
    global _default_gateway
    _default_gateway = LLMGateway(api_key, api_base, model, timeout)
    return _default_gateway