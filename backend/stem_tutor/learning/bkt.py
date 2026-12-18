"""Bayesian Knowledge Tracing (Corbett & Anderson, 1994).

Each skill has a probability ``p_known`` that the student has mastered it. After
every graded answer we apply Bayes' rule, accounting for lucky guesses and
careless slips, then allow for learning from the attempt itself.
"""

from __future__ import annotations

from dataclasses import dataclass

from stem_tutor.learning.models import QuestionKind

MASTERY_THRESHOLD = 0.95


@dataclass(frozen=True)
class BKTParams:
    p_init: float = 0.2  # P(L0): known before any practice
    p_learn: float = 0.1  # P(T): learns it during one attempt
    p_slip: float = 0.1  # P(S): knows it but answers wrong
    p_guess: float = 0.2  # P(G): doesn't know it but answers right


# "Guess" covers any correct answer without real mastery: a lucky pick among four
# options, or a numeric answer reached by following a memorised recipe. Keeping it
# well above zero for every kind means mastery takes a run of correct answers
# (three or four), never a single lucky one.
PARAMS_BY_KIND: dict[QuestionKind, BKTParams] = {
    "multiple_choice": BKTParams(p_guess=0.25),
    "numeric": BKTParams(p_guess=0.15),
    "short_answer": BKTParams(p_guess=0.2),
}

DEFAULT = BKTParams()


def update(p_known: float, correct: bool, params: BKTParams = DEFAULT) -> float:
    """The new probability that the skill is known after one graded attempt."""
    s, g = params.p_slip, params.p_guess
    if correct:
        evidence = p_known * (1 - s) / (p_known * (1 - s) + (1 - p_known) * g)
    else:
        evidence = p_known * s / (p_known * s + (1 - p_known) * (1 - g))
    learned = evidence + (1 - evidence) * params.p_learn
    return min(max(learned, 0.0), 1.0)


def p_correct(p_known: float, params: BKTParams = DEFAULT) -> float:
    """Predicted chance of answering the next question correctly."""
    return p_known * (1 - params.p_slip) + (1 - p_known) * params.p_guess
