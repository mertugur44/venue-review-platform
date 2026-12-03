from collections.abc import Sequence
from decimal import ROUND_HALF_UP, Decimal
from typing import Literal


ScoreDimension = Literal["taste_score", "price_score", "atmosphere_score", "location_score"]
SCORE_DIMENSIONS: tuple[ScoreDimension, ...] = ("taste_score", "price_score", "atmosphere_score", "location_score")
VALID_SCORES = tuple(Decimal(half_steps) / 2 for half_steps in range(2, 11))


def round_rating(average: Decimal) -> Decimal:
    return (average * 2).quantize(Decimal(1), rounding=ROUND_HALF_UP) / 2


def derive_rating(scores: Sequence[Decimal]) -> Decimal:
    return round_rating(sum(scores) / len(scores))
