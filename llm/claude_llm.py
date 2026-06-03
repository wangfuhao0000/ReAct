from typing import Generator

import anthropic

from llm.base import BaseLLM


class ClaudeLlm(BaseLLM):
    def __init__(self, model: str, api_key: str):
        self._api_key = api_key or "sk-ant-placeholder"
        self._client = None
        self.model = model

    @property
    def client(self):
        if self._client is None:
            self._client = anthropic.Anthropic(api_key=self._api_key)
        return self._client

    def chat(
        self,
        messages: list[dict],
        tools: list[dict] | None = None,
        stream: bool = True,
    ) -> Generator[dict, None, None]:
        system, converted = _convert_messages(messages)

        kwargs = {
            "model": self.model,
            "max_tokens": 4096,
            "messages": converted,
        }
        if system:
            kwargs["system"] = system

        if tools:
            kwargs["tools"] = [
                {
                    "name": t["name"],
                    "description": t["description"],
                    "input_schema": t.get("parameters", {
                        "type": "object",
                        "properties": {},
                    }),
                }
                for t in tools
            ]

        if stream:
            with self.client.messages.stream(**kwargs) as stream_ctx:
                for event in stream_ctx:
                    yield _convert_stream_event(event)
        else:
            response = self.client.messages.create(**kwargs)
            yield _convert_response(response)

    def generate(self, prompt: str) -> str:
        system, converted = _convert_messages(
            [{"role": "user", "content": prompt}]
        )
        response = self.client.messages.create(
            model=self.model,
            max_tokens=4096,
            system=system,
            messages=converted,
        )
        for block in response.content:
            if block.type == "text":
                return block.text
        return ""


def _convert_messages(messages: list[dict]) -> tuple[str, list[dict]]:
    system_parts = []
    converted = []
    pending_tool_results: list[dict] = []

    for msg in messages:
        role = msg.get("role", "")

        if role == "system":
            system_parts.append(msg["content"])
            continue

        if pending_tool_results and role != "tool":
            converted.append({
                "role": "user",
                "content": pending_tool_results,
            })
            pending_tool_results = []

        if role == "tool":
            pending_tool_results.append({
                "type": "tool_result",
                "tool_use_id": msg.get("tool_call_id", ""),
                "content": msg.get("content", ""),
            })
        elif role == "assistant":
            content = []
            if msg.get("content"):
                content.append({"type": "text", "text": msg["content"]})
            for tc in msg.get("tool_calls", []):
                fn = tc.get("function", {})
                arguments = fn.get("arguments", "{}")
                if isinstance(arguments, dict):
                    import json
                    arguments = json.dumps(arguments)
                elif isinstance(arguments, str):
                    pass
                else:
                    import json
                    arguments = json.dumps(arguments)
                content.append({
                    "type": "tool_use",
                    "id": tc.get("id", ""),
                    "name": fn.get("name", ""),
                    "input": _parse_json(arguments),
                })
            converted.append({"role": "assistant", "content": content})
        elif role == "user":
            converted.append({"role": "user", "content": msg["content"]})
        else:
            converted.append({"role": "user", "content": str(msg.get("content", ""))})

    if pending_tool_results:
        converted.append({
            "role": "user",
            "content": pending_tool_results,
        })

    return "\n".join(system_parts), converted


def _parse_json(s: str) -> dict:
    import json
    try:
        return json.loads(s)
    except (json.JSONDecodeError, TypeError):
        return {}


def _convert_stream_event(event) -> dict:
    result = {"content": None, "tool_calls": [], "finish_reason": None}
    if event.type == "content_block_delta":
        if event.delta.type == "text_delta":
            result["content"] = event.delta.text
        elif event.delta.type == "input_json_delta":
            result["content"] = event.delta.partial_json
    elif event.type == "content_block_start":
        if event.content_block.type == "tool_use":
            result["tool_calls"] = [{
                "index": event.index,
                "id": event.content_block.id,
                "name": event.content_block.name,
                "arguments": "",
            }]
    elif event.type == "content_block_stop":
        pass
    elif event.type == "message_delta":
        if hasattr(event.delta, "stop_reason") and event.delta.stop_reason:
            result["finish_reason"] = event.delta.stop_reason
    elif event.type == "message_stop":
        result["finish_reason"] = "stop"
    return result


def _convert_response(response) -> dict:
    result = {"content": "", "tool_calls": [], "finish_reason": response.stop_reason or "stop"}
    for block in response.content:
        if block.type == "text":
            result["content"] += block.text
        elif block.type == "tool_use":
            result["tool_calls"].append({
                "id": block.id,
                "name": block.name,
                "arguments": block.input if isinstance(block.input, dict) else "{}",
            })
    return result
