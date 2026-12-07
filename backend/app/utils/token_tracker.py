"""Token consumption tracking for LangChain and direct LLM SDK calls."""

import logging
import threading
from datetime import datetime
from typing import Any, Dict, Optional
from collections import deque, defaultdict
from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.outputs import LLMResult

logger = logging.getLogger(__name__)


class TokenTracker:
    """Thread-safe token usage tracker with per-model and per-operation breakdowns."""

    def __init__(self, max_history: int = 200):
        self._lock = threading.Lock()
        self.usage_history = deque(maxlen=max_history)
        self.total_tokens = 0
        self.total_prompt_tokens = 0
        self.total_completion_tokens = 0
        self.total_requests = 0
        self.by_model: Dict[str, Dict[str, int]] = defaultdict(
            lambda: {"requests": 0, "prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}
        )
        self.by_operation: Dict[str, Dict[str, int]] = defaultdict(
            lambda: {"requests": 0, "prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}
        )

    def log_usage(
        self,
        prompt_tokens: int,
        completion_tokens: int,
        model: str,
        operation: str = "query",
    ) -> Dict[str, Any]:
        """Log token usage for an LLM request."""
        prompt_tokens = max(0, int(prompt_tokens or 0))
        completion_tokens = max(0, int(completion_tokens or 0))
        total = prompt_tokens + completion_tokens
        model_key = model or "unknown"
        op_key = operation or "query"

        entry = {
            "timestamp": datetime.now().isoformat(),
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "total_tokens": total,
            "model": model_key,
            "operation": op_key,
        }

        with self._lock:
            self.usage_history.append(entry)
            self.total_tokens += total
            self.total_prompt_tokens += prompt_tokens
            self.total_completion_tokens += completion_tokens
            self.total_requests += 1

            m_stats = self.by_model[model_key]
            m_stats["requests"] += 1
            m_stats["prompt_tokens"] += prompt_tokens
            m_stats["completion_tokens"] += completion_tokens
            m_stats["total_tokens"] += total

            o_stats = self.by_operation[op_key]
            o_stats["requests"] += 1
            o_stats["prompt_tokens"] += prompt_tokens
            o_stats["completion_tokens"] += completion_tokens
            o_stats["total_tokens"] += total

        logger.info(
            f"📊 Token usage [{op_key} | {model_key}]: {total} tokens "
            f"({prompt_tokens} prompt, {completion_tokens} completion)"
        )

        if total > 1500:
            logger.warning(f"⚠️ High token usage: {total} tokens for operation={op_key}")

        return entry

    def get_stats(self) -> Dict[str, Any]:
        """Get aggregated token usage statistics."""
        with self._lock:
            if not self.usage_history:
                return {
                    "total_requests": 0,
                    "total_tokens": 0,
                    "total_prompt_tokens": 0,
                    "total_completion_tokens": 0,
                    "avg_total": 0,
                    "avg_prompt": 0,
                    "avg_completion": 0,
                    "max_total": 0,
                    "min_total": 0,
                    "by_model": {},
                    "by_operation": {},
                }

            totals = [e["total_tokens"] for e in self.usage_history]
            prompts = [e["prompt_tokens"] for e in self.usage_history]
            completions = [e["completion_tokens"] for e in self.usage_history]

            return {
                "total_requests": self.total_requests,
                "total_tokens": self.total_tokens,
                "total_prompt_tokens": self.total_prompt_tokens,
                "total_completion_tokens": self.total_completion_tokens,
                "avg_total": round(sum(totals) / len(totals), 2),
                "avg_prompt": round(sum(prompts) / len(prompts), 2),
                "avg_completion": round(sum(completions) / len(completions), 2),
                "max_total": max(totals),
                "min_total": min(totals),
                "by_model": {k: dict(v) for k, v in self.by_model.items()},
                "by_operation": {k: dict(v) for k, v in self.by_operation.items()},
                "last_usage": self.usage_history[-1],
            }

    def reset(self):
        """Reset tracking data."""
        with self._lock:
            self.usage_history.clear()
            self.total_tokens = 0
            self.total_prompt_tokens = 0
            self.total_completion_tokens = 0
            self.total_requests = 0
            self.by_model.clear()
            self.by_operation.clear()
        logger.info("🔄 Token tracker reset")


class LangChainTokenCallback(BaseCallbackHandler):
    """LangChain callback handler that forwards LLM token usage to TokenTracker."""

    def __init__(self, operation: str = "langchain_query", tracker: Optional[TokenTracker] = None):
        super().__init__()
        self.operation = operation
        self.tracker = tracker or token_tracker

    def on_llm_end(self, response: LLMResult, **kwargs: Any) -> None:
        """Extract token_usage or usage_metadata from LangChain LLMResult."""
        try:
            prompt_tokens = 0
            completion_tokens = 0
            model_name = "langchain"

            if response.llm_output and isinstance(response.llm_output, dict):
                usage = (
                    response.llm_output.get("token_usage")
                    or response.llm_output.get("usage")
                    or {}
                )
                prompt_tokens = usage.get("prompt_tokens", 0) or usage.get("input_tokens", 0)
                completion_tokens = usage.get("completion_tokens", 0) or usage.get("output_tokens", 0)
                model_name = response.llm_output.get("model_name", model_name)

            # Fallback: inspect generation_info / message.usage_metadata
            if (prompt_tokens == 0 and completion_tokens == 0) and response.generations:
                for gen_list in response.generations:
                    for gen in gen_list:
                        msg = getattr(gen, "message", None)
                        meta = getattr(msg, "usage_metadata", None) if msg else None
                        if isinstance(meta, dict):
                            prompt_tokens += meta.get("input_tokens", 0)
                            completion_tokens += meta.get("output_tokens", 0)
                        elif gen.generation_info and isinstance(gen.generation_info, dict):
                            u = gen.generation_info.get("usage_metadata") or gen.generation_info.get("token_usage") or {}
                            prompt_tokens += u.get("input_tokens", u.get("prompt_tokens", 0))
                            completion_tokens += u.get("output_tokens", u.get("completion_tokens", 0))

            if prompt_tokens > 0 or completion_tokens > 0:
                self.tracker.log_usage(
                    prompt_tokens=prompt_tokens,
                    completion_tokens=completion_tokens,
                    model=model_name,
                    operation=self.operation,
                )
        except Exception as e:
            logger.debug(f"LangChainTokenCallback skipped: {e}")


# Global token tracker instance
token_tracker = TokenTracker()
