from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from stem_tutor.learning import bkt
from stem_tutor.learning.fsrs import (
    DEFAULT_WEIGHTS,
    Card,
    Rating,
    Scheduler,
    rating_for,
    retrievability,
)
from stem_tutor.learning.models import QuestionKind

NOW = datetime(2026, 12, 1, 12, tzinfo=timezone.utc)


class TestBKT:
    def test_correct_raises_and_wrong_lowers(self) -> None:
        assert bkt.update(0.5, True) > 0.5
        assert bkt.update(0.5, False) < 0.5

    def test_stays_a_probability(self) -> None:
        for p in (0.0, 0.01, 0.5, 0.99, 1.0):
            for correct in (True, False):
                assert 0 <= bkt.update(p, correct) <= 1

    def test_hard_to_guess_answers_are_stronger_evidence(self) -> None:
        mc = bkt.update(0.3, True, bkt.PARAMS_BY_KIND["multiple_choice"])
        numeric = bkt.update(0.3, True, bkt.PARAMS_BY_KIND["numeric"])
        assert numeric > mc

    def test_reaches_mastery_after_a_run_of_correct_answers(self) -> None:
        p = bkt.DEFAULT.p_init
        streak = 0
        while p < bkt.MASTERY_THRESHOLD:
            p = bkt.update(p, True)
            streak += 1
        assert 3 <= streak <= 6

    @pytest.mark.parametrize("kind", ["multiple_choice", "numeric", "short_answer"])
    def test_mastery_needs_at_least_three_correct_answers(self, kind: QuestionKind) -> None:
        params = bkt.PARAMS_BY_KIND[kind]
        p = bkt.DEFAULT.p_init
        for _ in range(2):
            p = bkt.update(p, True, params)
        assert p < bkt.MASTERY_THRESHOLD
        for _ in range(3):
            p = bkt.update(p, True, params)
        assert p >= bkt.MASTERY_THRESHOLD

    def test_learning_term_means_a_wrong_answer_never_reaches_zero(self) -> None:
        assert bkt.update(0.01, False) >= bkt.DEFAULT.p_learn

    def test_p_correct(self) -> None:
        assert bkt.p_correct(1.0) == pytest.approx(1 - bkt.DEFAULT.p_slip)
        assert bkt.p_correct(0.0) == pytest.approx(bkt.DEFAULT.p_guess)


class TestFSRS:
    def test_retrievability_is_90_percent_after_stability_days(self) -> None:
        assert retrievability(10, 10) == pytest.approx(0.9)
        assert retrievability(0, 10) == 1
        assert retrievability(30, 10) < retrievability(10, 10)

    def test_interval_equals_stability_at_90_percent_retention(self) -> None:
        assert Scheduler().interval_days(10) == 10
        assert Scheduler(desired_retention=0.95).interval_days(10) < 10

    @pytest.mark.parametrize(
        ("rating", "days"),
        [(Rating.AGAIN, 1), (Rating.HARD, 1), (Rating.GOOD, 4), (Rating.EASY, 14)],
    )
    def test_first_review(self, rating: Rating, days: int) -> None:
        card = Scheduler().review(Card(), rating, NOW)
        assert card.stability == pytest.approx(DEFAULT_WEIGHTS[rating - 1])
        assert card.reps == 1
        assert card.due == NOW + timedelta(days=days)
        assert card.lapses == (1 if rating == Rating.AGAIN else 0)

    def test_success_grows_stability_and_failure_shrinks_it(self) -> None:
        s = Scheduler()
        card = s.review(Card(), Rating.GOOD, NOW)
        later = card.due
        assert later is not None
        good = s.review(card, Rating.GOOD, later)
        again = s.review(card, Rating.AGAIN, later)
        assert good.stability > card.stability
        assert again.stability < card.stability
        assert again.lapses == 1
        assert good.due is not None
        assert again.due is not None
        assert good.due > again.due

    def test_reviews_space_out_with_repeated_success(self) -> None:
        s = Scheduler()
        card = s.review(Card(), Rating.GOOD, NOW)
        intervals = []
        for _ in range(4):
            assert card.due is not None
            assert card.last_review is not None
            intervals.append((card.due - card.last_review).days)
            card = s.review(card, Rating.GOOD, card.due)
        assert intervals == sorted(intervals)
        assert intervals[-1] > intervals[0] * 3

    def test_difficulty_moves_with_ratings(self) -> None:
        s = Scheduler()
        card = s.review(Card(), Rating.GOOD, NOW)
        later = NOW + timedelta(days=4)
        assert s.review(card, Rating.AGAIN, later).difficulty > card.difficulty
        assert s.review(card, Rating.EASY, later).difficulty < card.difficulty
        assert 1 <= s.review(card, Rating.EASY, later).difficulty <= 10

    def test_reviewing_early_barely_changes_stability(self) -> None:
        s = Scheduler()
        card = s.review(Card(), Rating.GOOD, NOW)
        same_day = s.review(card, Rating.GOOD, NOW + timedelta(minutes=5))
        assert same_day.stability == pytest.approx(card.stability, rel=0.01)

    def test_rating_for(self) -> None:
        assert rating_for(False, 0) == Rating.AGAIN
        assert rating_for(True, 0.7) == Rating.HARD
        assert rating_for(True, 1.0) == Rating.GOOD

    def test_rejects_bad_configuration(self) -> None:
        with pytest.raises(ValueError, match="17 weights"):
            Scheduler(weights=(1.0,))
        with pytest.raises(ValueError, match="desired_retention"):
            Scheduler(desired_retention=1.5)
