"""Spaced-repetition scheduling with FSRS (Free Spaced Repetition Scheduler).

This implements the FSRS-4.5 memory model with its published default
parameters. Each skill has a *stability* S (days until recall probability falls
to 90%) and a *difficulty* D (1–10). A review rated Again, Hard, Good or Easy
updates both, and the next review is scheduled for when predicted recall drops
to the desired retention.

Reference: https://github.com/open-spaced-repetition/fsrs4anki/wiki/The-Algorithm
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from enum import IntEnum

# FSRS-4.5 default weights w0..w16.
DEFAULT_WEIGHTS: tuple[float, ...] = (
    0.4872, 1.4003, 3.7145, 13.8206, 5.1618, 1.2298, 0.8975, 0.031, 1.6474,
    0.1367, 1.0461, 2.1072, 0.0793, 0.3246, 1.587, 0.2272, 2.8755,
)  # fmt: skip

DECAY = -0.5
FACTOR = 19 / 81  # chosen so that R(S, S) = 0.9
MAX_INTERVAL_DAYS = 365


class Rating(IntEnum):
    AGAIN = 1
    HARD = 2
    GOOD = 3
    EASY = 4


@dataclass(frozen=True)
class Card:
    """Memory state for one skill. A card with ``reps == 0`` has never been reviewed."""

    stability: float = 0.0
    difficulty: float = 0.0
    reps: int = 0
    lapses: int = 0
    last_review: datetime | None = None
    due: datetime | None = None


def retrievability(elapsed_days: float, stability: float) -> float:
    """Probability of recall after ``elapsed_days`` with the given stability."""
    if stability <= 0:
        return 0.0
    return float((1 + FACTOR * max(elapsed_days, 0.0) / stability) ** DECAY)


class Scheduler:
    def __init__(
        self, weights: tuple[float, ...] = DEFAULT_WEIGHTS, desired_retention: float = 0.9
    ) -> None:
        if len(weights) != 17:
            raise ValueError("FSRS-4.5 needs 17 weights")
        if not 0 < desired_retention < 1:
            raise ValueError("desired_retention must be between 0 and 1")
        self.w = weights
        self.retention = desired_retention

    # -- model ---------------------------------------------------------------
    def _init_difficulty(self, rating: Rating) -> float:
        return _clamp(self.w[4] - (rating - 3) * self.w[5], 1, 10)

    def _next_difficulty(self, d: float, rating: Rating) -> float:
        d = d - self.w[6] * (rating - 3)
        d = self.w[7] * self._init_difficulty(Rating.GOOD) + (1 - self.w[7]) * d  # mean reversion
        return _clamp(d, 1, 10)

    def _recall_stability(self, d: float, s: float, r: float, rating: Rating) -> float:
        w = self.w
        hard = w[15] if rating == Rating.HARD else 1.0
        easy = w[16] if rating == Rating.EASY else 1.0
        growth = math.exp(w[8]) * (11 - d) * s ** -w[9] * (math.exp(w[10] * (1 - r)) - 1)
        return float(s * (1 + growth * hard * easy))

    def _forget_stability(self, d: float, s: float, r: float) -> float:
        w = self.w
        new = w[11] * d ** -w[12] * ((s + 1) ** w[13] - 1) * math.exp(w[14] * (1 - r))
        return min(new, s)

    def interval_days(self, stability: float) -> int:
        days = stability / FACTOR * (self.retention ** (1 / DECAY) - 1)
        return int(_clamp(round(days), 1, MAX_INTERVAL_DAYS))

    # -- public --------------------------------------------------------------
    def review(self, card: Card, rating: Rating, now: datetime) -> Card:
        """Return the card's state after a review at ``now``."""
        if card.reps == 0 or card.last_review is None:
            s = self.w[rating - 1]
            d = self._init_difficulty(rating)
            lapses = 1 if rating == Rating.AGAIN else 0
        else:
            elapsed = (now - card.last_review).total_seconds() / 86400
            r = retrievability(elapsed, card.stability)
            d = self._next_difficulty(card.difficulty, rating)
            if rating == Rating.AGAIN:
                s = self._forget_stability(card.difficulty, card.stability, r)
                lapses = card.lapses + 1
            else:
                s = self._recall_stability(card.difficulty, card.stability, r, rating)
                lapses = card.lapses
        s = max(s, 0.01)
        due = now + timedelta(days=self.interval_days(s))
        return replace(
            card, stability=s, difficulty=d, reps=card.reps + 1, lapses=lapses,
            last_review=now, due=due,
        )  # fmt: skip


def rating_for(correct: bool, score: float) -> Rating:
    """Map a graded answer to an FSRS rating: wrong → Again, partial → Hard, right → Good."""
    if not correct:
        return Rating.AGAIN
    return Rating.GOOD if score >= 1 else Rating.HARD


def _clamp(x: float, lo: float, hi: float) -> float:
    return min(max(x, lo), hi)
