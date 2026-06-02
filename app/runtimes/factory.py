from app.runtimes.base import AgentRuntime
from app.runtimes.deepseek.runtime import DeepSeekRuntime
from app.runtimes.hermes_acp.runtime import HermesACPRuntime


class RuntimeFactory:
    def create(self, runtime_name: str, model: str | None = None) -> AgentRuntime:
        normalized = (runtime_name or "").strip().lower()
        normalized_model = (model or "").strip().lower()
        if normalized in {"deepseek", "deepseek-chat", "deepseek_v4", "deepseek-v4"} or normalized_model in {
            "deepseek",
            "deepseek-chat",
            "deepseek-v4",
        }:
            return DeepSeekRuntime()
        if normalized in {"hermes", "hermes-acp", "hermes_acp"}:
            return HermesACPRuntime()
        raise ValueError(f"Unsupported AgentRuntime: {runtime_name}")
