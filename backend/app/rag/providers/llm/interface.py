from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol


class LLMProvider(Protocol):
    model_id: str

    def complete(self, *, instructions: str, data: str, schema: dict) -> str: ...


@dataclass(frozen=True, slots=True)
class GenerationSettings:
    provider: LLMProvider
    timeout: float


GenerationLoader = Callable[[], GenerationSettings | None]
