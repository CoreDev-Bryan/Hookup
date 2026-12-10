"""
Scores of a trading test (0-100 each). Shown on the admin pages; a person makes the final decision.

Part A - trading, per scenario, then averaged:
    discipline 40   fewer rule breaks per trade (risk > 1%, stop moved away, drawdown > 5%)
    drawdown   20   max drawdown <= 3%: 20, <= 5%: 10, more: 0
    result     20   total R of the scenario: -2R or worse = 0, +3R or better = 20 (in between: linear)
    reasoning  20   share of trades with a written reason (15+ characters)
    A scenario without trades scores discipline + drawdown and half of result/reasoning.
    No trades at all in the whole Part A = 0 (nothing to judge).
Part B / Part C - points from the ticked answers (questions.py), as a % of the maximum.
    Written answers are not scored automatically: read them on the admin page.
Total = 30% Part A + 40% Part B + 30% Part C.  PASS_MARK is only a suggestion.
"""

from .questions import AUDIT_QUESTIONS, REVIEW_QUESTIONS

WEIGHTS = {"trading": 0.3, "review": 0.4, "audit": 0.3}
PASS_MARK = 65


def run_score(run) -> dict:
    trades = [t for t in run.trades.all() if t.entry_bar is not None]
    breaks = len(run.rule_breaks)
    dd = run.max_drawdown_pct
    drawdown = 20 if dd <= 3 else 10 if dd <= 5 else 0
    if not trades:
        return {"trades": 0, "discipline": 40.0 if not breaks else 20.0, "drawdown": drawdown, "result": 8.0,
                "reasoning": 10.0, "total_r": 0.0, "score": (40.0 if not breaks else 20.0) + drawdown + 18}
    discipline = 40 * (1 - min(1.0, breaks / len(trades)))
    total_r = sum(t.r_multiple or 0 for t in trades)
    result = 20 * min(1.0, max(0.0, (total_r + 2) / 5))
    reasoned = sum(1 for t in trades if len(t.reasoning.strip()) >= 15) / len(trades)
    reasoning = 20 * reasoned
    return {
        "trades": len(trades),
        "discipline": round(discipline, 1),
        "drawdown": drawdown,
        "result": round(result, 1),
        "reasoning": round(reasoning, 1),
        "total_r": round(total_r, 2),
        "score": round(discipline + drawdown + result + reasoning, 1),
    }


def part_points(attempt, questions) -> float:
    answers = {a.question: a for a in attempt.answers.all()}
    maximum = sum(q["points"] for q in questions)
    got = sum((answers[q["key"]].points or 0) for q in questions if q["key"] in answers)
    return round(100 * got / maximum, 1) if maximum else 0.0


def score_attempt(attempt) -> None:
    runs = list(attempt.runs.prefetch_related("trades"))
    details = [run_score(r) for r in runs]
    if not runs or sum(d["trades"] for d in details) == 0:
        attempt.score_trading = 0.0
    else:
        attempt.score_trading = round(sum(d["score"] for d in details) / len(details), 1)
    attempt.score_review = part_points(attempt, REVIEW_QUESTIONS)
    attempt.score_audit = part_points(attempt, AUDIT_QUESTIONS)
    attempt.score_total = round(
        WEIGHTS["trading"] * attempt.score_trading
        + WEIGHTS["review"] * attempt.score_review
        + WEIGHTS["audit"] * attempt.score_audit,
        1,
    )
    attempt.save()
