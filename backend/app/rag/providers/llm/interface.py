from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol


class IncompleteCompletion(ValueError):
    """The provider answered without a complete JSON document."""


class LLMProvider(Protocol):
    model_id: str

    def complete(self, messages: list[dict], *, schema: dict, timeout: float) -> str: ...


@dataclass(frozen=True, slots=True)
class GenerationSettings:
    provider: LLMProvider
    timeout: float


GenerationLoader = Callable[[], GenerationSettings | None]
