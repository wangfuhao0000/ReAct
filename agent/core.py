import json
import logging
from typing import Generator

from llm.base import BaseLLM
from tools.registry import ToolRegistry

logger = logging.getLogger(__name__)


class Agent:
    def __init__(
        self,
        llm: BaseLLM,
        registry: ToolRegistry,
        max_steps: int = 10,
        dangerous_tools: bool = False,
    ):
        self.llm = llm
        self.registry = registry
        self.max_steps = max_steps
        self.dangerous_tools = dangerous_tools

    def run(
        self,
        question: str,
        history: list[dict] | None = None,
    ) -> Generator[dict, None, None]:
        tools = self.registry.get_tools_schema(include_dangerous=self.dangerous_tools)
        tool_map = {t["name"]: t for t in tools}

        messages = history or []
        system_prompt = _build_system_prompt(self.registry, include_dangerous=self.dangerous_tools)
        if not messages or messages[0].get("role") != "system":
            messages.insert(0, {"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": question})

        for step in range(self.max_steps):
            accumulated = ""
            tool_calls_acc: dict[int, dict] = {}
            finish_reason = None

            for event in self.llm.chat(messages, tools=tools or None, stream=True):
                content = event.get("content")
                if content:
                    accumulated += content
                    yield {"type": "thought_delta", "content": content}

                raw_tool_calls = event.get("tool_calls", [])
                for tc in raw_tool_calls:
                    idx = tc.get("index", 0)
                    if idx not in tool_calls_acc:
                        tool_calls_acc[idx] = {"id": "", "name": "", "arguments": ""}
                    if tc.get("id"):
                        tool_calls_acc[idx]["id"] = tc["id"]
                    if tc.get("name"):
                        tool_calls_acc[idx]["name"] = tc["name"]
                    if tc.get("arguments"):
                        tool_calls_acc[idx]["arguments"] += tc["arguments"]

                finish_reason = event.get("finish_reason")

            if tool_calls_acc:
                for tc in sorted(tool_calls_acc.values(), key=lambda x: x.get("id", "")):
                    tool_name = tc["name"]
                    tool_input = tc["arguments"]
                    yield {
                        "type": "action",
                        "tool": tool_name,
                        "input": tool_input,
                    }

                    observation = self.registry.execute(tool_name, tool_input)
                    yield {"type": "observation", "content": observation}

                    assistant_msg = {
                        "role": "assistant",
                        "content": accumulated or None,
                        "tool_calls": [
                            {
                                "id": tc["id"],
                                "type": "function",
                                "function": {
                                    "name": tool_name,
                                    "arguments": tool_input,
                                },
                            }
                        ],
                    }
                    tool_msg = {
                        "role": "tool",
                        "tool_call_id": tc["id"],
                        "content": observation,
                    }
                    messages.append(assistant_msg)
                    messages.append(tool_msg)
                continue

            messages.append({"role": "assistant", "content": accumulated})
            yield {"type": "final_answer", "content": accumulated}
            return

        yield {
            "type": "error",
            "content": f"Reached maximum steps ({self.max_steps}) without final answer",
        }


def _build_system_prompt(registry: ToolRegistry, include_dangerous: bool = False) -> str:
    tools_desc = registry.get_tools_prompt(include_dangerous=include_dangerous)
    return f"""You are a helpful assistant that can use tools to answer questions.

When you need information or need to perform calculations, use the available tools. After receiving tool results, continue reasoning to provide the final answer. Always provide a clear, complete final answer.

Available tools:
{tools_desc}"""
