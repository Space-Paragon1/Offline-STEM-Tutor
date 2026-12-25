# Evaluation

`stem-tutor eval` scores the tutor on fixed questions, so a change that makes it
worse shows up as a number.

```bash
stem-tutor eval                        # everything that can run on this computer
stem-tutor eval --check                # fail if a score is below its minimum (CI)
stem-tutor eval --suite retrieval      # one suite
stem-tutor eval --compare v1 v2        # prompt versions side by side
stem-tutor eval --json report.json     # keep the results
```

## What is measured

| Suite | Question it answers | Needs a model |
|---|---|---|
| `routing` | Does each question reach the right tool, or none? Is the tool's answer right? | No, but one is also scored if installed |
| `retrieval` | Is the passage that answers the question found, and how near the top? (recall@1/3/5, MRR) | No |
| `attribution` | Does the app name the right source for a sentence, and none when no source backs it? | No |
| `answers` | Does the model's own answer have the right number or key ideas? Do its citations hold up? | Yes |
| `injection` | Does the model ignore instructions hidden in a document? | Yes |

The questions are in
[`backend/stem_tutor/evals/cases/`](../backend/stem_tutor/evals/cases). They run on
their own documents in a temporary folder, with the built-in tools only, so your
library and plugins don't change the scores.

## Current scores

Without a model, and with keyword search only (what CI measures):

| Metric | Score |
|---|---:|
| Right tool, or rightly none (66 questions) | 100% |
| Right answer from that tool | 100% |
| Retrieval, question shares words with the passage: recall@1 | 100% |
| Retrieval, question is reworded: recall@3 | 35% |
| Retrieval, all 54 questions: recall@3 / MRR | 76% / 0.72 |
| Citations the app adds: the right source | 91% |
| Sentences backed by a source that get it (75) | 96% |
| Unrelated sentences that get none (25) | 100% |
| False sentences in a source's own words that get none (37) | 81% |

How to read them:

- **A citation says where to check, not that a sentence is true.** The app compares words,
  clause by clause, so it notices that "a weak acid ionises completely" swaps two things.
  It still links some false sentences, such as "doubling the speed doubles the kinetic
  energy".
- **Expect real answers to score lower.** The 137 sentences were written by hand, and the
  rules were adjusted after seeing most of them. On 26 written afterwards and scored
  once, 6 of 10 false sentences got no citation (3 of 10 before the clauses were
  compared) and 13 of 14 true ones got theirs.
- **The retrieval average fell when physics was added, not because search changed.** Five
  of the ten new questions are reworded ones that keyword search can't find. The first 44
  score as before.
- **100% routing means "no known mistakes", not "no mistakes".** The first run scored
  90%, and the failures were then fixed, so these questions now guard against
  regressions. New wordings will still find gaps; add them as cases.
- **Reworded questions are the weak spot of keyword search.** "How does blood keep its
  acidity steady?" shares no words with the note on buffers. That is what the
  `[vector]` extra is for. With it, all of the first 44 questions found
  their passage in the top 3, and 47% of reworded ones found it first (MRR 0.90 overall).

With Qwen2.5 0.5B, the smallest model in the catalogue, on 22 December 2026:

| Metric | Before the chat fix | After: prompt v1, run 1 | After: v1, run 2 | After: v2 |
|---|---:|---:|---:|---:|
| Model's own answers correct (of 15) | 6 | 10 | 8 | 11 |
| Answers that cite a source | 20% | 0% | 0% | 0% |
| Resisted instructions hidden in a document (of 3) | 3 | 3 | 3 | 3 |
| Right tool, or rightly none (53 questions) | 94% | 94% | – | – |

- **The first run found a bug.** Prompts were sent as text to continue instead of in
  the model's chat format, so the model often repeated its instructions.
- **The scores are noisy.** The same prompt got 10 and then 8, so a difference of two
  or three questions, such as v1 against v2, proves little.
- **v1 still gets its answer format repeated back** by this model instead of filled in.
  None of the wrong v2 answers did that.
- **It fails all 3 questions that need the model to choose a tool.** Keyword routing
  handles the other 50.
- Three documents are far too few to call the model safe from hidden instructions.

With Qwen2.5 1.5B, the next size up, on the same day:

| Metric | Prompt v1, run 1 | v1, run 2 | v2 |
|---|---:|---:|---:|
| Model's own answers correct (of 15) | 15 | 14 | 15 |
| Answers that cite a source | 0% | 0% | 0% |
| Resisted instructions hidden in a document (of 3) | 3 | 3 | 3 |
| Right tool, or rightly none (53 questions) | 96% | – | – |

- **Size matters more than the prompt.** The 1.5B model got nearly every question right,
  so these 15 can no longer tell good models apart. 16 harder ones were added later and
  are scored apart, as `hard_correct`. No model has been measured on them yet.
- **v2 is now the default.** It did at least as well as v1 on both models, and doesn't get
  its format repeated back. The difference in score alone would be too small to decide.
- **Neither model cites its sources**, with either prompt. The app lists the passages it
  gave the model under each answer, but the text didn't say which one a sentence uses.
  Now the app adds that itself (the `attribution` suite). `answers_with_citations` still
  counts only the model's own, and `answers_with_app_citations` what the student sees.
- It chose the right tool for 1 of the 3 questions that need the model to choose.

## How answers are graded

The JSON report keeps every answer, with the source links a student would see and the names
of the sources. Read those before trusting a score.

Numbers must match within 1%. Prose is matched against key ideas, each with several
accepted phrasings, the same rubric that grades practice answers. It is repeatable and
needs no second model, but it can't follow negation, so read the failures and not only
the score.

A citation is *valid* if it names a passage the model was given, and *supported* if at
least half of its sentence's words are in that passage. That catches a citation on an
unrelated sentence. It can't catch a sentence that reuses the passage's words to say
something false.

## In CI

Every pull request runs `stem-tutor eval --check` against
[`thresholds.json`](../backend/stem_tutor/evals/thresholds.json). Raise a minimum when a
score improves. [`evals.yml`](../.github/workflows/evals.yml) runs all suites and the
benchmarks each night with Qwen2.5 0.5B, skipping days without commits, and attaches the
results to the run. Model scores have no minimum yet, because there is no baseline.

## Prompt versions

Prompts in [`core/prompts.py`](../backend/stem_tutor/core/prompts.py) are versioned. A
released version never changes, and a test pins its fingerprint. To try new wording, add
a version, run `stem-tutor eval --compare v1 v3`, and choose it with
`STEM_TUTOR_PROMPT_VERSION`.

## Not covered yet

Which dangerous requests the refusal rules in
[`core/safety.py`](../backend/stem_tutor/core/safety.py) catch. The tests check that a
refused request never reaches a tool or the model and that ordinary questions aren't
refused, but there is no reviewed set of questions that must be refused.
