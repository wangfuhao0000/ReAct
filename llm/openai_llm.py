from typing import Generator

from openai import OpenAI

from llm.base import BaseLLM


class OpenAILlm(BaseLLM):
    def __init__(self, model: str, api_key: str, base_url: str | None = None):
        kwargs = {"api_key": api_key or "sk-placeholder"}
        if base_url:
            kwargs["base_url"] = base_url
        self._client_kwargs = kwargs
        self.model = model
        self._client = None

    @property
    def client(self):
        if self._client is None:
            self._client = OpenAI(**self._client_kwargs)
        return self._client

    def chat(
        self,
        messages: list[dict],
        tools: list[dict] | None = None,
        stream: bool = True,
    ) -> Generator[dict, None, None]:
        kwargs = {
            "model": self.model,
            "messages": messages,
            "stream": stream,
        }
        if tools:
            kwargs["tools"] = [
                {
                    "type": "function",
                    "function": {
                        "name": t["name"],
                        "description": t["description"],
                        "parameters": t.get("parameters", {}),
                    },
                }
                for t in tools
            ]
            kwargs["tool_choice"] = "auto"

        response = self.client.chat.completions.create(**kwargs)

        if stream:
            for chunk in response:
                delta = chunk.choices[0].delta if chunk.choices else None
                if not delta:
                    continue
                yield {
                    "content": delta.content,
                    "tool_calls": _parse_tool_call_delta(chunk),
                    "finish_reason": chunk.choices[0].finish_reason,
                }
        else:
            choice = response.choices[0]
            tool_calls = []
            if choice.message.tool_calls:
                for tc in choice.message.tool_calls:
                    tool_calls.append({
                        "id": tc.id,
                        "name": tc.function.name,
                        "arguments": tc.function.arguments,
                    })
            yield {
                "content": choice.message.content,
                "tool_calls": tool_calls,
                "finish_reason": choice.finish_reason,
            }

    def generate(self, prompt: str) -> str:
        response = self.client.chat.completions.create(
            model=self.model,
            messages=[{"role": "user", "content": prompt}],
            stream=False,
        )
        return response.choices[0].message.content or ""


def _parse_tool_call_delta(chunk) -> list[dict]:
    delta = chunk.choices[0].delta if chunk.choices else None
    if not delta or not delta.tool_calls:
        return []
    result = []
    for tc in delta.tool_calls:
        result.append({
            "index": tc.index,
            "id": tc.id,
            "name": tc.function.name if tc.function else None,
            "arguments": tc.function.arguments if tc.function else None,
        })
    return result
