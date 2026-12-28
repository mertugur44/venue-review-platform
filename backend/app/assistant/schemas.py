from typing import Annotated, Literal

from pydantic import (
    AfterValidator, BaseModel, ConfigDict, Field, StringConstraints, field_validator,
    model_serializer, model_validator,
)
from pydantic.json_schema import SkipJsonSchema

from app.rag.repository import MAX_SNIPPET_LENGTH
from app.venue_scores import ScoreDimension, VALID_SCORES


def _message_without_nul(value: str) -> str:
    if "\x00" in value:
        raise ValueError("Invalid message character")
    return value


MessageText = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500),
    AfterValidator(_message_without_nul),
]
DistrictText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
CategoryText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
VenueId = Annotated[int, Field(ge=1, le=2_147_483_647)]
VenueKey = Annotated[int, Field(ge=-2_147_483_647, le=2_147_483_647)]
FilterType = Literal["district", "category"]


def _validate_score_minimum(value: float) -> float:
    if value not in VALID_SCORES:
        raise ValueError("Score minimum must be between 1 and 5 in steps of 0.5")
    return value


ScoreMinimum = Annotated[
    float, Field(strict=True, ge=1, le=5, multiple_of=0.5), AfterValidator(_validate_score_minimum),
]
ScoreFilters = dict[ScoreDimension, ScoreMinimum]
MAX_SOURCES = 3
MAX_SEEN_VENUES = 500
MAX_SEARCH_TEXT = 1000
MAX_TURNS = 6
MAX_TURN_TEXT = 240
MAX_ANSWER_LENGTH = 1200


class RequestModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class HistoryFilters(RequestModel):
    district: DistrictText | SkipJsonSchema[None] = None
    category: CategoryText | SkipJsonSchema[None] = None

    @field_validator("district", "category")
    @classmethod
    def reject_null(cls, value):
        if value is None:
            raise ValueError("Omit unused filters")
        if any(ord(char) < 32 or ord(char) == 127 for char in value):
            raise ValueError("Invalid filter characters")
        return value


class HistoryTurn(RequestModel):
    user_message: MessageText
    filters: HistoryFilters = Field(default_factory=HistoryFilters)
    score_filters: ScoreFilters | None = None
    exact_scores: Annotated[list[ScoreDimension], Field(max_length=4)] | None = None
    venue_ids: list[VenueId] = Field(default_factory=list, max_length=MAX_SOURCES)

    @field_validator("venue_ids")
    @classmethod
    def unique_ids(cls, values):
        if len(values) != len(set(values)):
            raise ValueError("Venue IDs must be unique")
        return values


class ActiveSearch(RequestModel):
    query: Annotated[str, StringConstraints(max_length=MAX_SEARCH_TEXT), AfterValidator(_message_without_nul)] = ""
    district: DistrictText | None = None
    category: CategoryText | None = None
    score_filters: ScoreFilters = Field(default_factory=dict)
    exact_scores: Annotated[list[ScoreDimension], Field(max_length=4)] = Field(default_factory=list)
    min_rating: Annotated[float, Field(ge=1, le=5)] | None = None
    excluded_categories: Annotated[list[CategoryText], Field(max_length=32)] = Field(default_factory=list)
    excluded_districts: Annotated[list[DistrictText], Field(max_length=32)] = Field(default_factory=list)
    confirmed_scores: bool = False
    awaiting_preference: bool = False
    venue_ids: list[VenueId] = Field(default_factory=list, max_length=MAX_SOURCES)


ScoreField = Literal["rating"] | ScoreDimension
FilterTexts = Annotated[list[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]], Field(max_length=32)]


class ScoreCondition(RequestModel):
    field: ScoreField
    op: Literal[">=", ">", "=", "<=", "<"]
    value: Annotated[float, Field(ge=0, le=10)]


class Filters(RequestModel):
    """Every condition in force after a turn. The server applies them, never the model."""

    districts: FilterTexts = Field(default_factory=list)
    exclude_districts: FilterTexts = Field(default_factory=list)
    categories: FilterTexts = Field(default_factory=list)
    exclude_categories: FilterTexts = Field(default_factory=list)
    address: Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)] = ""
    scores: Annotated[list[ScoreCondition], Field(max_length=10)] = Field(default_factory=list)


class ConversationTurn(RequestModel):
    user: Annotated[str, StringConstraints(min_length=1, max_length=MAX_TURN_TEXT), AfterValidator(_message_without_nul)]
    action: Annotated[str, StringConstraints(max_length=20)] = ""
    venue_ids: list[VenueId] = Field(default_factory=list, max_length=MAX_SOURCES)


class ConversationState(RequestModel):
    # Sent by browser tabs opened before turns and filters existed. Never returned.
    search: ActiveSearch | None = None
    recommendation: ActiveSearch | None = None
    turns: list[ConversationTurn] = Field(default_factory=list, max_length=MAX_TURNS)
    filters: Filters = Field(default_factory=Filters)
    reference_ids: list[VenueId] = Field(default_factory=list, max_length=MAX_SOURCES)
    seen_venue_keys: list[VenueKey] = Field(default_factory=list, max_length=MAX_SEEN_VENUES)
    seen_limit_reached: bool = False


class ChatRequest(RequestModel):
    message: MessageText
    history: list[HistoryTurn] = Field(default_factory=list, max_length=3)
    conversation: ConversationState | None = None


class AppliedFilter(BaseModel):
    type: FilterType
    label: Literal["İlçe", "Kategori"]
    value: str


class SourceCard(BaseModel):
    venue_id: VenueId
    name: str
    url: str
    rating: float
    category: str
    district: str
    cover_photo_url: str | None
    source_type: Literal["short_review", "historical_review", "venue_metadata"]
    snippet: Annotated[str, Field(max_length=MAX_SNIPPET_LENGTH)]

    @model_validator(mode="after")
    def validate_snippet_source(self):
        if (self.source_type == "venue_metadata") != (self.snippet == ""):
            raise ValueError("Only venue metadata cards have an empty excerpt")
        return self


class Result(BaseModel):
    conversation: ConversationState | None = None
    score_filters: ScoreFilters | None = None
    exact_scores: list[ScoreDimension] | None = None
    answer: Annotated[str, Field(min_length=1, max_length=MAX_ANSWER_LENGTH)]
    applied_filters: list[AppliedFilter] = Field(max_length=2)

    @model_serializer(mode="wrap")
    def serialize(self, handler):
        result = handler(self)
        if self.conversation is None:
            result.pop("conversation", None)
        return result


class Retrieved(Result):
    status: Literal["retrieval_only", "success"]
    sources: list[SourceCard] = Field(min_length=1, max_length=MAX_SOURCES)


class NoEvidence(Result):
    status: Literal["insufficient_evidence", "no_matching_venue"]
    sources: list[SourceCard] = Field(default_factory=list, max_length=0)


ChatResult = Annotated[Retrieved | NoEvidence, Field(discriminator="status")]


class ChatError(BaseModel):
    code: Literal[
        "validation_error", "payload_too_large", "unsupported_media_type", "rate_limited", "assistant_unavailable",
        "internal_error",
    ]
    message: str


class ChatErrorResponse(BaseModel):
    status: Literal["error"] = "error"
    error: ChatError
