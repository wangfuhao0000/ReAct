from llm.base import BaseLLM
from llm.openai_llm import OpenAILlm


def create_llm(llm_type: str, config: dict) -> BaseLLM:
    if llm_type == "openai":
        return OpenAILlm(
            model=config["model"],
            api_key=config["api_key"],
            base_url=config.get("base_url"),
        )
    elif llm_type == "claude":
        from llm.claude_llm import ClaudeLlm

        return ClaudeLlm(
            model=config["model"],
            api_key=config["api_key"],
        )
    elif llm_type == "ollama":
        return OpenAILlm(
            model=config["model"],
            api_key="ollama",
            base_url=config["base_url"],
        )
    raise ValueError(f"Unsupported LLM type: {llm_type}")
