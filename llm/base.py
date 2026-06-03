from abc import ABC, abstractmethod
from typing import Generator


class BaseLLM(ABC):
    @abstractmethod
    def chat(
        self,
        messages: list[dict],
        tools: list[dict] | None = None,
        stream: bool = True,
    ) -> Generator[dict, None, None]:
        yield {}

    @abstractmethod
    def generate(self, prompt: str) -> str:
        return ""
