# FTEC5660 Homework 5: A Self-Improving Analyst

An equity research desk answers questions about company annual reports in its
own **house style**. For example, it may always answer "the change in revenue"
as a percentage, or "growth over three years" as an average per year. The
house style is **not written down anywhere**. New analysts learn it by being
corrected.

In this homework your LLM analyst learns the house style the same way. You
build a **self-improving loop** (Pattern 16, Learning and Adaptation; Tutorial
11, Part 3):

```
   instructions ──► answer last quarter's questions ──► compare with the desk
        ▲                                                       │
        │ keep the new version only if it scores better         ▼
   new instructions ◄────────── an optimizer LLM reads the mistakes
```

**We grade your loop, not your instructions.** Task 1 runs your `improve()`
on a different desk (also a research desk, with the same kinds of questions)
whose house style is different. Rules you copy by hand from this desk's
answers will not help there: only a loop that really learns will.

## The data

`public_desk/` is the Harbour Equity Research desk:

| File | Questions | What it is for |
| --- | --- | --- |
| `learn.json` | 80 | last quarter's questions **with the desk's answers**: find the mistakes here |
| `check.json` | 100 | more answered questions: test a new version here before you keep it |
| `test.json` | 100 | new questions, used only at the end to print your score |

Each question is about a **real** table and its notes from a company's annual
report (from the TAT-QA dataset, see below). One item looks like this (shortened):

```json
{
  "id": "L000",
  "report": "TABLE\n | 2019 | 2018\nPackaging | 110 | 102\n...\n\nTEXT\n[1] ...",
  "question": "What was the average Packaging over 2018 and 2019?",
  "answer": 106.0
}
```

`answer` is always a number: an amount in the units of the table, or a
percentage written as a number (12.5 means 12.5%). An answer is **correct** if
it is within 0.5% of the desk's number (or within 0.01). So **do not round**:
3.0 for 3.0221 is wrong. Watch for optimizer rules like "round to one decimal".

## Setup

You need **Python 3.10 or newer** (on a Mac, the built-in `python3` may be 3.9:
install a newer Python, e.g. from python.org, and use `python3.12 -m venv .venv`).

```bash
git clone <your fork's url>
cd FTEC5660-HW5
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
echo "DEEPSEEK_API_KEY=your_key_here" > .env
python3 hw5.py --desk public_desk
```

The starter runs as it is, without learning anything. It prints the score of
`INITIAL_INSTRUCTIONS` on `test.json` and writes:

- `best_instructions.txt`: the instructions your loop kept,
- `history.csv`: one row per round of your loop,
- `results.csv`: every test question with your answer and the desk's answer.

A full run with a working loop takes about 5-15 minutes and about US$0.30-0.50
of DeepSeek credit.

## What you write

In `hw5.py`:

| Part | Must you change it? | What it is |
| --- | --- | --- |
| `improve(llm, llm_creative, learn, check, max_rounds)` | **yes** (`### YOUR CODE HERE`) | your self-improving loop; returns `(best_instructions, history)` |
| `INITIAL_INSTRUCTIONS` | optional | where the loop starts (do **not** write this desk's house style here) |
| `answer(llm, instructions, item)` | optional | how the analyst answers one question; e.g. ask for a formula and compute it with `calc()` |

`llm` (temperature 0) answers the questions. `llm_creative` (temperature 0.8)
is for your optimizer, which writes new instructions. Useful helpers, all
provided:

| Helper | What it does |
| --- | --- |
| `score(llm, instructions, items)` | answers every item, returns `(accuracy %, rows)`; each row has `id`, `question`, `report`, `model_answer`, `correct_answer`, `correct` |
| `mistake_text(row)` | one wrong row as text, ready for your optimizer prompt |
| `ask(llm, system, user)` | one model call, returns the reply text |
| `parse_json(text)`, `to_float(x)` | read the model's JSON reply / a number |
| `calc(formula)` | a safe calculator: `calc("(169.8 - 157.5) / 157.5 * 100")` |

Limits (set in `hw5.py`, the same when we grade): at most **5 rounds** and
**1,500 model calls** in `improve()`. After 1,500 calls the model returns empty
replies, so stop before that. One `score()` on `check.json` is 100 calls.

## Data source

The tables and their notes come from TAT-QA (Zhu et al., "TAT-QA: A Question
Answering Benchmark on a Hybrid of Tabular and Textual Content in Finance",
ACL 2021, <https://github.com/NExTplusplus/TAT-QA>), licence CC BY 4.0. The
questions and the desks' answers were written for this course.

## Homework 5 solution

**Result on the public desk (Harbour Equity Research):** check score 62.0 →
91.0 → 100.0 over two rounds, and **100/100 (100.0%) on `test.json`**. The loop
used 643 model calls, 674,883 input / 821,053 output tokens, and 11.8 minutes,
then stopped early because the check score reached the stop threshold.
Nothing about Harbour's style is written in the code: the six rules in
`best_instructions.txt` were all inferred from the mistakes by the optimizer.

### 1. The loop

![The self-improving loop in improve()](figures/loop.png)

The loop starts from `INITIAL_INSTRUCTIONS`, which says **how to read a
table** (find the row, take the year from the column header above it, treat
parentheses as negative, write the arithmetic as a formula) and says nothing
about the desk's style. Round 0 scores the starting instructions on `learn.json`
(80 calls) to get a pool of mistakes and on `check.json` (100 calls) to get the
baseline to beat. Each round then scores the current best on `learn.json`,
picks **at most 8 wrong answers with at most 2 per kind, from different
tables** (a small spread beats ten examples of one kind), and hands the
optimizer a prompt made of three parts: a per-kind score table with up to three
`desk answer / analyst answer` pairs per kind, the full text of the current
instructions, and the mistakes themselves with their tables
(`mistake_text`). The optimizer's system prompt tells it that the desk's
numbers are the ground truth for an unwritten style, lists the six kinds and
the choice each one forces (amount or percentage, total or per year, decimal or
percent), and tells it how to find a rule: compare the desk's number with the
analyst's number on the same question, and a constant ratio, a constant offset
or a match with one year's value identifies the formula, which must then be
checked on the other mistakes of that kind. It must answer with a complete
rewrite, general rules only, no company names, no rounding, at most 350 words.
Round 1 asks for **two independent rewrites** (temperature 0.8) and scores both;
later rounds ask for one. A rewrite is kept only if it scores **at least 1.0
point (one question) higher on `check.json`** — a plain "better" is not enough,
because one question out of 100 is luck. A kept rewrite becomes the new best
and is re-scored on `learn.json` so the next round sees the mistakes it still
makes; a rejected one leaves the best untouched. The loop stops after 5 rounds,
or after three rounds that keep nothing, or when check reaches 97%, or when the
call/time budget (1,500 calls, 20 min) runs low. `answer()` makes **one call per
question**: the analyst must return `{"formula": ..., "answer": ...}`, the
formula built only from numbers in the table, and `calc()` evaluates it, so a
slip in long division cannot change the answer. If the formula and the number
disagree by a factor of 100 (a fraction written against a percentage) the
number wins, otherwise the exactly computed formula wins.

### 2. Score per round

![Check score per round, and the final test score](figures/check_score.png)

| round | instructions scored on learn | learn accuracy | score on check | kept |
| --- | --- | --- | --- | --- |
| 0 | `INITIAL_INSTRUCTIONS` | 60.0% | 62.0% | — (baseline) |
| 1 | rewrite 1 and 2 | 97.5% | 91.0% | yes |
| 2 | rewrite 3 | 100.0% | 100.0% | yes |
| — | final instructions on `test.json` | — | **100.0%** | 100/100 |

Round 1 is the big jump, from 62 to 91. Both rewrites scored 91.0 — they found
the same two rules independently (change as a percentage with the earlier year
as the base, growth as a compound annual rate), which is a good sign that the
inference came from the numbers and not from the wording of one lucky prompt.
Round 2 scored 100% on check and on learn, and the loop stopped there
(`check >= 97%`) instead of spending the remaining 850 calls. The check curve
and the test score agree, so the hill climbing did not overfit the check set:
`test.json` is another 100 questions.

### 3. What the loop found in `best_instructions.txt`

All six parts of the harbour house style, and none of them are in my code:

| kind | what Harbour does | found by |
| --- | --- | --- |
| change | `(Y2 - Y1) / Y1 * 100`, a signed percentage with the **earlier year as the base** | round 1. Round 0 answered the amount (L008: -3,650 instead of -11.7978); the ratio between the two was a constant, so the optimizer read the formula off the numbers |
| growth | `((Y2 / Y1) ** (1 / (Y2 - Y1)) - 1) * 100`, a **compound annual** rate | round 1. The analyst gave the total (+150.18% for L002), the desk said 58.1708; 58.1708 is the square root of the ratio, not half of 150.18 |
| share | the **change in the share in percentage points**, `(n2/d2 - n1/d1) * 100` | round 1. The analyst already matched Harbour here, so no rule change was needed for share changes |
| by how much | an **amount in the table's units**, and a **positive magnitude** even when the question says "decrease" | round 2. Round 1 said "later minus earlier" and lost five test questions to a minus sign (T003, T024, T063, T078, T081), which is exactly the mistake the round-2 rewrite fixed |
| average | the **simple mean** of exactly the years named | round 1 |
| ratio | a **decimal**, not multiplied by 100 | round 1 |

Two parts of the instructions are less certain than the table suggests. The
"positive magnitude for a decrease" rule is right for every `decrease` question
in these files, but it is a rule about the **verb in the question**, not about
the numbers: if a question says "decrease" and the row actually rose, the rule
forces a positive number and is wrong, where the plain "later minus earlier" of
round 1 would have been right. And "a share level is
`(numerator / denominator) * 100`" was never tested: `learn.json` and
`check.json` contain only *changes* in shares, so that sentence is the
optimizer's own extrapolation, plausible but unverified. Both are general rules
about kinds of questions and neither mentions a company, so I kept them, but
they are the soft spots of this instruction set.

### 4. One mistake the analyst still makes

On `test.json` it makes **none** (100/100). The answers are not rounded, and the
largest disagreement with the desk is 0.027% (T018: the analyst said -0.093925,
the desk wrote -0.0939, which is the desk's own rounding) — twenty times inside
the 0.5% tolerance. The mistake it *was* still making one round earlier is the
sign convention above, and it is worth naming because it is the mistake most
likely to come back on an unseen desk:

> **T003.** "By how much did Interest income decrease from 2018 to 2019?"
> The analyst answered **-89.0**; the desk answered **89.0**. The table had
> interest income falling from a larger number to a smaller one. With the
> round-1 rule (`later - earlier`) the arithmetic was right and the number was
> negative; Harbour reports how much it fell by, as a positive amount. Five of
> the 100 test questions failed this way, and no formula error was involved —
> the sign of a "by how much" answer is a house-style choice that the number
> alone cannot settle until a mistake shows the desk's convention.

Why it survives in a milder form: the final rule now reads the direction word
in the question ("decrease" → `earlier - later`), so it is correct whenever the
question's wording matches the data. Nothing in `learn.json` shows what Harbour
does when the wording and the numbers disagree, so the loop had no evidence to
learn from, and a private desk with a different convention (e.g. a signed
amount for "decrease") would only be learnable from its own mistakes — which is
why the loop reads the errors, and keeps a rewrite only after testing it.

---

The figures are produced by `make_figures.py` from `history.csv` and
`results.csv`. The reflection for Task 3 is in [REFLECTION.md](REFLECTION.md),
also as [REFLECTION.pdf](REFLECTION.pdf) (`make_reflection_pdf.py` builds it).

