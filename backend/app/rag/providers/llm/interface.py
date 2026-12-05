from collections.abc import Callable
from dataclasses import dataclass
from typing import Annotated, Literal, Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict, StringConstraints, field_validator


class LLMProvider(Protocol):
    model_id: str

    def complete(self, *, instructions: str, data: str, schema: dict) -> str: ...


class ToolFunction(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    name: Annotated[str, StringConstraints(min_length=1, max_length=64)]
    arguments: Annotated[str, StringConstraints(min_length=1, max_length=2048)]


class ToolCall(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    id: Annotated[str, StringConstraints(min_length=1, max_length=128)]
    type: Literal["function"]
    function: ToolFunction

    @field_validator("id")
    @classmethod
    def validate_id(cls, value: str) -> str:
        if not value.isprintable() or any(char.isspace() for char in value):
            raise ValueError("Tool call ID must be printable and contain no whitespace")
        return value


@runtime_checkable
class NativeToolProvider(Protocol):
    def tool_turn(
        self, messages: list[dict], *, tools: list[dict] | None, schema: dict, timeout: float,
    ) -> ToolCall | str: ...


@dataclass(frozen=True, slots=True)
class GenerationSettings:
    provider: LLMProvider
    timeout: float


GenerationLoader = Callable[[], GenerationSettings | None]
