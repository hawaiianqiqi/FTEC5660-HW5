#!/usr/bin/env python3
"""FTEC5660 HW5 starter: a self-improving analyst for an equity research desk.

How this file works
-------------------
Step 1. You run:  python3 hw5.py --desk public_desk
Step 2. The provided code loads the desk's three files:
          learn.json  last quarter's questions WITH the desk's answers
          check.json  more answered questions, to test a new version
          test.json   new questions (used only at the end, to score you)
Step 3. improve() (YOUR CODE) starts from INITIAL_INSTRUCTIONS, finds the
        analyst's mistakes on learn.json, asks an LLM to rewrite the
        instructions, keeps a new version only if it is better, and repeats.
Step 4. The provided code answers test.json with your best instructions,
        writes best_instructions.txt, history.csv and results.csv, and
        prints your score.

You write the part marked ### YOUR CODE HERE. You may also change
INITIAL_INSTRUCTIONS and answer(). Everything below the line
"Everything below is provided" is ready to use: read it to see what the
helpers do.

Grading: we run YOUR improve() on a DIFFERENT desk whose house style is not
the same as this desk's. Rules you copy from this desk's answers will not
help there: only a loop that really learns will.
"""

from __future__ import annotations

import argparse
import ast
import csv
import json
import operator
import os
import random
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

MODEL_NAME = "deepseek-v4-flash"
MAX_ROUNDS = 5      # improve() may rewrite the instructions at most this often
MAX_CALLS = 1500    # model calls improve() may make (about US$0.40)
WORKERS = 16        # questions answered at the same time

# The analyst's first instructions. You may change them, but remember: we
# grade on another desk, so do not write this desk's house style here.
# These say HOW to read a table; they say nothing about the desk's house
# style (amount vs percentage, total vs per year), which the loop must learn.
INITIAL_INSTRUCTIONS = (
    "You are an analyst at an equity research desk. You answer questions "
    "about a company's annual report, using the table and its notes.\n\n"
    "Work in this order:\n"
    "1. Find the row the question names. Use the exact row label. If the same "
    "label appears more than once (e.g. a gross row and a net row), use the "
    "row the question implies and say which one you used.\n"
    "2. Read the value for each year the question mentions, taking the year "
    "from the header above that column. Columns are not always in "
    "chronological order, and a number in parentheses is negative.\n"
    "3. Compute from those values, and write the computation as a formula "
    "built from the numbers you read, so that the arithmetic can be checked "
    "exactly.\n"
    "4. If the question asks about a share, a ratio or a change, use the row "
    "the question names as the numerator and the row that it is measured "
    "against as the denominator."
)

# The reply format is added after the instructions on every call.
ANSWER_FORMAT = """
Reply with JSON only: {"formula": "<arithmetic expression>", "answer": <a number>}
"formula" must be a plain arithmetic expression built only from numbers that
appear in the table (digits, + - * / ( ) and nothing else; no words, no %, no
"="), for example "(1363 - 1202) / 1202 * 100".
"answer" must be the value of that formula: an amount in the units of the
table (no $ or commas) or a percentage written as a number (12.5 means
12.5%). Do not round to fewer than 4 decimals."""

# --- loop constants (my design choices; see README "Homework 5 solution") ---
KEEP_MARGIN = 1.0      # a rewrite must beat the current best by >= 1 question
MAX_MINUTES = 20.0     # wall-clock guard: the runner allows 30 minutes
CALL_RESERVE = 40      # calls kept in hand so no score() runs past the limit
MAX_INFLIGHT = 8       # concurrent requests; more gets "429 Too many requests"
RETRY_PAUSES = (1.5, 4.0, 9.0)

_INFLIGHT = threading.Semaphore(MAX_INFLIGHT)


def call_llm(llm: Any, system: str, user: str) -> str:
    """One model call: throttled to MAX_INFLIGHT at a time, retried on failure.

    score() answers 16 questions at a time; the request cap is reached long
    before that, and a dropped call would be scored as a wrong answer. So the
    in-flight requests are capped here and a failed or empty reply is retried.
    """
    error = "no attempt"
    for pause in RETRY_PAUSES + (None,):
        text = ""
        with _INFLIGHT:
            try:
                reply = llm.invoke([("system", system), ("user", user)])
                text = str(getattr(reply, "content", reply) or "")
                if not text.strip():
                    error = "empty reply"
            except Exception as exc:                # rate limit, timeout, ...
                error = str(exc)[:110]
        if text.strip():
            return text
        if pause is None:
            break
        time.sleep(pause + random.random())
    print(f"  (call dropped: {error})")
    return ""


def answer(llm: Any, instructions: str, item: dict) -> float | None:
    """Answer ONE question with the given instructions; return a number.

    One model call per question. The reply carries the arithmetic as a formula;
    the formula is evaluated with calc() so a slip in long division cannot
    change the answer. If the formula and the stated answer disagree by a
    factor of 100 (a fraction written against a percentage), the stated
    answer wins; otherwise the exactly evaluated formula wins.
    """
    reply = call_llm(llm, instructions + "\n" + ANSWER_FORMAT,
                     item["report"] + "\n\nQUESTION: " + item["question"])
    data = parse_json(reply)
    value = to_float(data.get("answer"))
    formula = str(data.get("formula") or "").strip()
    exact = calc(formula) if formula else None
    if exact is None:
        return value
    if value is None:
        return exact
    if abs(exact - value) <= 0.01 * max(abs(value), 1e-9):
        return exact                      # formula and answer agree: use it
    if (abs(exact * 100 - value) <= 0.005 * abs(value)
            or abs(exact / 100 - value) <= 0.005 * abs(value)):
        return value                      # only a % / fraction scale mismatch
    return exact                          # trust the exact arithmetic


# ---------------------------------------------------------------------------
# Helpers for the loop (question kinds, mistake picking, optimizer prompt)
# ---------------------------------------------------------------------------

def question_kind(question: str) -> str:
    """The kind of a question, from its wording only (no desk knowledge)."""
    q = " " + " ".join(question.lower().split()) + " "
    if "as a share of" in q:
        return "share"
    if "growth" in q:
        return "growth"
    if "average" in q:
        return "average"
    if "ratio of" in q:
        return "ratio"
    if "how much" in q:
        return "by how much"
    if "change" in q:
        return "change"
    return "other"


def kind_stats(rows: list[dict]) -> dict[str, dict]:
    """Per-kind counts, plus a few (desk answer, analyst answer) pairs."""
    stats: dict[str, dict] = {}
    for row in rows:
        kind = question_kind(row["question"])
        entry = stats.setdefault(kind, {"n": 0, "right": 0, "wrong_pairs": []})
        entry["n"] += 1
        entry["right"] += int(row["correct"])
        if not row["correct"] and len(entry["wrong_pairs"]) < 3:
            entry["wrong_pairs"].append((row["correct_answer"], row["model_answer"]))
    return stats


def pick_mistakes(rows: list[dict], per_kind: int = 2,
                  max_total: int = 8) -> list[dict]:
    """Mistakes of different kinds, not ten of the same kind.

    Each kind that is failing contributes at most ``per_kind`` mistakes, and
    kinds with more failures are shown first. Mistakes from the same table are
    avoided while there is a choice, so the optimizer sees variety.
    """
    wrong: dict[str, list[dict]] = {}
    for row in rows:
        if not row["correct"]:
            wrong.setdefault(question_kind(row["question"]), []).append(row)
    picked: list[dict] = []
    used_reports: set[str] = set()
    order = sorted(wrong, key=lambda k: (-len(wrong[k]), k))
    for kind in order:
        taken = 0
        for row in wrong[kind]:
            if taken >= per_kind or len(picked) >= max_total:
                break
            stamp = row["report"][:300]
            if stamp in used_reports:
                continue
            used_reports.add(stamp)
            picked.append(row)
            taken += 1
    return picked


OPTIMIZER_SYSTEM = (
    "You are the head of research at an equity research desk. You write the "
    "standing instructions your analysts follow, and you keep them short and "
    "explicit.\n\n"
    "The desk has an unwritten house style. It decides, for each kind of "
    "question, the formula the desk wants:\n"
    "  change     - is 'the change in X from Y1 to Y2' an amount, or a "
    "percentage, and if a percentage, which year is the base?\n"
    "  growth     - is 'the growth over several years' the total change, the "
    "average change per year, or a compound (CAGR) rate?\n"
    "  share      - is the change in a share expressed in percentage points "
    "or in percent of the old share?\n"
    "  by how much- an amount, or a percentage?\n"
    "  average    - a simple mean of the years named, or something else?\n"
    "  ratio      - a decimal (0.25) or a percentage (25)?\n"
    "The desk's own answers are the ground truth for that style; they show it "
    "in the numbers even though nobody wrote it down.\n\n"
    "Your job each time: read the analyst's mistakes, work out which formula "
    "the desk actually uses for each kind, and rewrite the instructions so "
    "that the analyst reproduces the desk's answers. To find the formula, "
    "compare the desk's number with the analyst's number for the same "
    "question: a constant ratio between them, or a constant offset, or an "
    "amount that matches one year's value, identifies the rule. Then check "
    "the rule on the other mistakes of that kind before you believe it.\n\n"
    "Rules for your rewrite:\n"
    "- Write general rules for kinds of questions. Never mention a company, a "
    "table, a year pair or a question id, and never add a rule that only fits "
    "the mistakes you were shown.\n"
    "- Give the formula for each kind explicitly, with the sign convention "
    "(which year is subtracted from which), the units of the answer, and "
    "whether the result is an amount, a percentage or a ratio.\n"
    "- Keep what already works. Change a kind only when the mistakes prove it "
    "wrong.\n"
    "- Never tell the analyst to round the final answer.\n"
    "- At most 350 words. Plain text, no markdown headings.\n\n"
    'Reply with JSON only: {"diagnosis": "<one sentence per kind you changed>", '
    '"instructions": "<the complete new instructions>"}'
)


def optimizer_prompt(instructions: str, rows: list[dict], round_no: int,
                     total: int) -> str:
    """The user message for the optimizer: scores, style hints and mistakes."""
    stats = kind_stats(rows)
    accuracy = 100 * sum(r["correct"] for r in rows) / max(len(rows), 1)
    lines = [f"Round {round_no}. The analyst scored {accuracy:.1f}% on the "
             f"desk's {total} answered questions. By kind of question:"]
    for kind, entry in sorted(stats.items(),
                              key=lambda kv: (kv[1]["right"] / kv[1]["n"], kv[0])):
        if entry["n"] == 0:
            continue
        line = f"  {kind:<11} {entry['right']:>2}/{entry['n']:<2} correct"
        pairs = [f"desk {d:g} / analyst {a:g}" if isinstance(a, float)
                 else f"desk {d:g} / analyst {a}"
                 for d, a in entry["wrong_pairs"]]
        if pairs:
            line += "   e.g. " + "; ".join(pairs)
        lines.append(line)

    mistakes = pick_mistakes(rows)
    body = "\n\n".join(mistake_text(row) for row in mistakes)

    return (
        "The desk answered these questions with the numbers below. Each "
        "mistake shows the table, the question, the number the analyst gave "
        "and the number the desk gave.\n\n"
        f"SCORES\n{chr(10).join(lines)}\n\n"
        f"CURRENT INSTRUCTIONS\n{instructions}\n\n"
        f"MISTAKES ({len(mistakes)} of {sum(1 for r in rows if not r['correct'])} "
        f"wrong answers)\n{body}\n\n"
        "TASK\nWork out the desk's house style from these numbers and write "
        "the complete instructions again. Answer each kind of question with "
        "one explicit formula, so that a careful analyst who follows your "
        "instructions reproduces the desk's numbers on tables you have not "
        "seen. The desk accepts an answer within 0.5% of its number, so exact "
        "arithmetic matters."
    )


def _strip_rounding(text: str) -> str:
    """Drop a line that tells the analyst to round (the classic bad rewrite)."""
    kept = []
    for line in text.splitlines():
        low = line.lower()
        if (re.search(r"\bround(?:ed|ing|s)?\b", low)
                and not re.search(r"\b(not|never|no|avoid|without|don't)\b", low)):
            continue
        kept.append(line)
    cleaned = "\n".join(kept).strip()
    return cleaned or text.strip()


def read_instructions(reply: str) -> str:
    """The optimizer's reply -> instruction text ('' if it gave nothing)."""
    data = parse_json(reply)
    text = str(data.get("instructions") or "").strip()
    if not text:
        text = re.sub(r"^```[a-zA-Z]*|```$", "", reply.strip()).strip()
    if len(text) < 80:          # too short to be a full instruction set
        return ""
    return _strip_rounding(text)


def improve(llm: Any, llm_creative: Any, learn: list[dict], check: list[dict],
            max_rounds: int = MAX_ROUNDS) -> tuple[str, list[dict]]:
    """Your self-improving loop. Return (best instructions, history).

    Design (details in the README):
      * start: score INITIAL_INSTRUCTIONS on learn (to find mistakes) and on
        check (the baseline the loop must beat);
      * each round: show the optimizer a per-kind score summary plus up to 8
        wrong answers of different kinds, and ask for a full rewrite;
      * keep a rewrite only if check improves by KEEP_MARGIN (>= 1 question):
        hill climbing with a margin, so one lucky question is not enough;
      * stop after max_rounds, or after three rounds in a row with nothing
        kept, or when the call/time budget runs low.
    """
    history: list[dict] = []
    start = time.time()

    def affordable(calls: int) -> bool:
        return (llm.calls() + calls <= MAX_CALLS - CALL_RESERVE
                and (time.time() - start) / 60 < MAX_MINUTES)

    best = INITIAL_INSTRUCTIONS
    best_check, _ = score(llm, best, check)
    learn_acc, learn_rows = score(llm, best, learn)
    history.append({"round": 0, "learn_score": round(learn_acc, 1),
                    "check_score": round(best_check, 1),
                    "best_check_score": round(best_check, 1),
                    "kept": True, "instructions": best})
    print(f"  round 0: check {best_check:.1f}  learn {learn_acc:.1f}")

    stale = 0
    for round_no in range(1, max_rounds + 1):
        # a round needs: len(check) per candidate + len(learn) if kept + slack
        if not affordable(len(check) + len(learn) + 20) or stale >= 3:
            break
        if best_check >= 97.0:
            break

        prompt = optimizer_prompt(best, learn_rows, round_no, len(learn_rows))
        # two independent rewrites in round 1 (the big jump), one afterwards
        candidates = 2 if round_no == 1 and affordable(3 * len(check)) else 1

        proposals: list[str] = []
        for _ in range(candidates):
            text = read_instructions(call_llm(llm_creative, OPTIMIZER_SYSTEM,
                                              prompt))
            if text and text.strip() != best.strip() and text not in proposals:
                proposals.append(text)

        best_proposal, best_proposal_score = "", -1.0
        for text in proposals:
            if not affordable(len(check)):
                break
            cand_score, _ = score(llm, text, check)
            print(f"  round {round_no}: candidate check {cand_score:.1f} "
                  f"(best {best_check:.1f})")
            if cand_score > best_proposal_score:
                best_proposal, best_proposal_score = text, cand_score

        kept = bool(best_proposal) and best_proposal_score >= best_check + KEEP_MARGIN
        if kept:
            best, best_check = best_proposal, best_proposal_score
            if affordable(len(learn)):
                learn_acc, learn_rows = score(llm, best, learn)
            stale = 0
        else:
            stale += 1

        history.append({"round": round_no,
                        "learn_score": round(learn_acc, 1),
                        "check_score": round(best_proposal_score, 1)
                        if best_proposal else None,
                        "best_check_score": round(best_check, 1),
                        "kept": kept,
                        "instructions": best_proposal or best})
        print(f"  round {round_no}: kept={kept}  best check {best_check:.1f} "
              f"({llm.calls()} calls, {(time.time() - start) / 60:.1f} min)")

    return best, history


# Everything below is provided. No edits are needed.


def load_env_file(path: Path = Path(".env")) -> None:
    """Load the simple KEY=VALUE entries used by this homework."""
    if not path.is_file():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip("\"'"))


class LimitedLLM:
    """A DeepSeek model that counts its calls and tokens.

    After ``limit`` calls it stops calling DeepSeek and returns an empty
    reply, so a loop that runs too long cannot cost a lot of money.
    Use it like the usual model: llm.invoke(messages) or
    llm.with_structured_output(MyClass).invoke(messages).
    """

    def __init__(self, model: Any, limit: int, counter: dict | None = None,
                 structured: bool = False):
        from langchain_core.callbacks import UsageMetadataCallbackHandler

        self._model = model
        self._structured = structured
        self.limit = limit
        self.counter = counter if counter is not None else {
            "calls": 0, "lock": threading.Lock(),
            "usage": UsageMetadataCallbackHandler()}

    def invoke(self, messages: Any, config: dict | None = None, **kwargs: Any):
        from langchain_core.messages import AIMessage

        with self.counter["lock"]:
            self.counter["calls"] += 1
            over = self.counter["calls"] > self.limit
        if over:
            return None if self._structured else AIMessage(content="")
        config = dict(config or {})
        config["callbacks"] = list(config.get("callbacks") or []) + [
            self.counter["usage"]]
        return self._model.invoke(messages, config=config, **kwargs)

    def with_structured_output(self, schema: Any, **kwargs: Any) -> "LimitedLLM":
        inner = self._model.with_structured_output(schema, **kwargs)
        return LimitedLLM(inner, self.limit, self.counter, structured=True)

    def calls(self) -> int:
        return min(self.counter["calls"], self.limit)

    def tokens(self) -> tuple[int, int]:
        meta = self.counter["usage"].usage_metadata.values()
        return (sum(m.get("input_tokens", 0) for m in meta),
                sum(m.get("output_tokens", 0) for m in meta))


def make_llms(limit: int) -> tuple[LimitedLLM, LimitedLLM]:
    """llm (temperature 0) does the work; llm_creative (0.8) rewrites.

    Both share one call counter and one limit.
    """
    from langchain_deepseek import ChatDeepSeek

    kw: dict[str, Any] = dict(model=os.environ.get("HW5_MODEL", MODEL_NAME),
                              timeout=60, max_retries=2)
    if os.environ.get("DEEPSEEK_API_BASE"):
        kw["api_base"] = os.environ["DEEPSEEK_API_BASE"]
    llm = LimitedLLM(ChatDeepSeek(temperature=0, **kw), limit)
    creative = LimitedLLM(ChatDeepSeek(temperature=0.8, **kw), limit, llm.counter)
    return llm, creative


def ask(llm: Any, system: str, user: str) -> str:
    """One call: a system message and a user message; returns the reply text."""
    try:
        reply = llm.invoke([("system", system), ("user", user)])
    except Exception as exc:  # a failed call counts as an empty reply
        print(f"  (model call failed: {str(exc)[:80]})")
        return ""
    return str(getattr(reply, "content", reply) or "")


def parse_json(text: str) -> dict:
    """The first {...} in the text as a dictionary ({} if there is none)."""
    match = re.search(r"\{.*\}", str(text), re.S)
    if not match:
        return {}
    try:
        value = json.loads(match.group(0))
    except json.JSONDecodeError:
        return {}
    return value if isinstance(value, dict) else {}


def to_float(value: Any) -> float | None:
    """12.5, '12.5', '12.5%', '$1,452.4', '(135)' -> a float; else None."""
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip().replace(",", "").replace("$", "").replace("%", "")
    negative = text.startswith("(") and text.endswith(")")
    try:
        number = float(text.strip("()"))
    except ValueError:
        return None
    return -number if negative else number


_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
        ast.Div: operator.truediv, ast.Pow: operator.pow,
        ast.USub: operator.neg, ast.UAdd: operator.pos}


def calc(formula: str) -> float | None:
    """A safe calculator: + - * / ** ( ), round() and abs() on numbers.

    calc("(1496.5 - 1202.9) / 1202.9 * 100") -> 24.408...
    Returns None if the formula is not valid.
    """

    def ev(node: ast.AST) -> float:
        if isinstance(node, ast.Expression):
            return ev(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return node.value
        if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
            right = ev(node.right)
            if isinstance(node.op, ast.Pow) and abs(right) > 100:
                raise ValueError("power too large")
            return _OPS[type(node.op)](ev(node.left), right)
        if isinstance(node, ast.UnaryOp) and type(node.op) in _OPS:
            return _OPS[type(node.op)](ev(node.operand))
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                and node.func.id in ("round", "abs") and not node.keywords):
            return {"round": round, "abs": abs}[node.func.id](*map(ev, node.args))
        raise ValueError("not allowed")

    try:
        text = re.sub(r"(?<=\d),(?=\d{3})", "", str(formula))  # 1,452.4 -> 1452.4
        return float(ev(ast.parse(text, mode="eval")))
    except Exception:
        return None


def is_correct(model_answer: float | None, correct_answer: float) -> int:
    """1 if within 0.5% of the correct number (or within 0.01), else 0."""
    if model_answer is None:
        return 0
    tolerance = max(0.005 * abs(correct_answer), 0.01)
    return int(abs(model_answer - correct_answer) <= tolerance)


def question_only(item: dict) -> dict:
    """The item without its answer: what answer() is allowed to see."""
    return {"id": item["id"], "report": item["report"], "question": item["question"]}


def score(llm: Any, instructions: str, items: list[dict],
          answer_fn: Any = None) -> tuple[float, list[dict]]:
    """Answer every item (WORKERS at a time); return (accuracy %, rows)."""
    answer_fn = answer_fn or answer

    def one(item: dict) -> float | None:
        try:
            return answer_fn(llm, instructions, question_only(item))
        except Exception as exc:
            print(f"  (answer() failed on {item['id']}: {str(exc)[:80]})")
            return None

    with ThreadPoolExecutor(WORKERS) as pool:
        answers = list(pool.map(one, items))
    rows = []
    for item, model_answer in zip(items, answers):
        rows.append({"id": item["id"], "question": item["question"],
                     "report": item["report"], "model_answer": model_answer,
                     "correct_answer": item["answer"],
                     "correct": is_correct(model_answer, item["answer"])})
    accuracy = 100 * sum(r["correct"] for r in rows) / max(len(rows), 1)
    return accuracy, rows


def mistake_text(row: dict) -> str:
    """One wrong answer as text, ready to paste into an optimizer prompt."""
    return (f"--- {row['id']}\n{row['report']}\n\nQUESTION: {row['question']}\n"
            f"ANALYST ANSWERED: {row['model_answer']}\n"
            f"CORRECT ANSWER: {row['correct_answer']}")


def load_desk(folder: Path) -> dict[str, Any]:
    """The desk's name and its learn, check and test questions."""
    desk = json.loads((folder / "desk.json").read_text(encoding="utf-8"))
    for name in ("learn", "check", "test"):
        desk[name] = json.loads((folder / f"{name}.json").read_text(encoding="utf-8"))
    return desk


def write_history(history: Any, path: Path) -> None:
    rows = [h for h in (history or []) if isinstance(h, dict)]
    keys = sorted({k for h in rows for k in h}, key=lambda k: (k == "instructions", k))
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=keys or ["round"])
        writer.writeheader()
        writer.writerows(rows)


def write_results(rows: list[dict], path: Path) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["id", "question", "model_answer", "correct_answer", "correct"])
        for r in rows:
            writer.writerow([r["id"], r["question"], r["model_answer"],
                             r["correct_answer"], r["correct"]])


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run FTEC5660 HW5 on one desk")
    parser.add_argument("--desk", required=True, type=Path,
                        help="folder with desk.json, learn.json, check.json, test.json")
    parser.add_argument("--rounds", type=int, default=MAX_ROUNDS,
                        help=f"rounds for improve() (at most {MAX_ROUNDS})")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    load_env_file()                                        # read the API key
    desk = load_desk(args.desk)                            # Step 2
    print(f"Desk: {desk['desk']}  learn {len(desk['learn'])}, "
          f"check {len(desk['check'])}, test {len(desk['test'])}")
    start = time.time()

    llm, creative = make_llms(MAX_CALLS)                   # Step 3: your loop
    instructions, history = improve(llm, creative, desk["learn"], desk["check"],
                                    min(args.rounds, MAX_ROUNDS))
    if not isinstance(instructions, str) or not instructions.strip():
        raise SystemExit("improve() must return the instructions as text")
    t_in, t_out = llm.tokens()
    print(f"improve(): {llm.calls()} model calls, {t_in:,} / {t_out:,} tokens"
          + ("  (call limit reached!)" if llm.calls() >= MAX_CALLS else ""))
    Path("best_instructions.txt").write_text(instructions, encoding="utf-8")
    write_history(history, Path("history.csv"))

    test_llm, _ = make_llms(5 * len(desk["test"]))         # Step 4: the test
    accuracy, rows = score(test_llm, instructions, desk["test"])
    write_results(rows, Path("results.csv"))
    minutes = (time.time() - start) / 60
    print(f"Wrote best_instructions.txt, history.csv, results.csv ({minutes:.1f} min).")
    print(f"Test score: {sum(r['correct'] for r in rows)}/{len(rows)} "
          f"({accuracy:.1f}%)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
