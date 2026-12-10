"""
Part B (review the trading agent) and Part C (backtest audit): the questions and the sample agent trades.

Edit the texts here. Each question:
    key        stored with the answer - don't change it once candidates have answered
    kind       "multi" (tick all that apply), "single" (one choice) or "text" (written, you review it)
    options    for multi / single
    correct    indexes of the right options (0 = first)
    points     what a fully right answer is worth (written answers: 0 = not auto-scored)

Part B shows SAMPLE agent trades: each has one deliberate mistake (no stop / too much risk / stop moved
away). They are generated on the review scenario's real candles (`agent_trades`), so the chart and the
table always match. Replace them with your own bot's real decisions later if you like.
"""

REVIEW_INTRO = (
    "Below are three trades our trading agent made on the chart shown (the account rules were the same as "
    "yours: risk at most 1% of equity per trade, always use a stop-loss, never move a stop further away). "
    "Review them as you would review the agent's work."
)

REVIEW_QUESTIONS = [
    {
        "key": "B1",
        "kind": "multi",
        "prompt": "Which of these are real problems with the agent's trades? Tick all that apply.",
        "options": [
            "Trade 1 was opened without a stop-loss.",
            "Trade 2 risked 4% of the account, above the 1% limit.",
            "In trade 3 the agent moved the stop further away instead of accepting the loss or exiting.",
            "Trade 2 had no stop-loss.",
            "Trade 3 broke the rules because it had no take-profit.",
            "Trade 1 was a short position.",
        ],
        "correct": [0, 1, 2],
        "points": 50,
    },
    {
        "key": "B2",
        "kind": "single",
        "prompt": "Which single change would most improve this agent's risk management?",
        "options": [
            "Always place a stop-loss and size every position so one trade risks at most 1%.",
            "Use more leverage so winning trades make up for the losing ones faster.",
            "Remove stop-losses so trades are not closed by short-term noise.",
            "Trade more often so the results average out.",
        ],
        "correct": [0],
        "points": 30,
    },
    {
        "key": "B3",
        "kind": "text",
        "prompt": (
            "Write the feedback you would give the agent about these three trades (3-5 sentences). "
            "Say what it did wrong and what a sound approach would have been."
        ),
        "points": 0,
    },
]

AUDIT_TEXT = """A developer sends you this backtest of a BTC strategy and wants to put it live:

  Strategy   Buy when the daily close is above the highest close of the last 20 days.
             The 20-day high is calculated INCLUDING today's close, and the trade is filled
             at that same daily close.
  Exit       Sell after 5 days, or earlier if the price falls 3% below the entry.
  Costs      Fees and slippage: not included.
  Tuning     14 combinations of look-back (10-40 days) and holding period (3-10 days) were tested on
             the same 1-year period; the best one is shown.
  Results    96% winning trades, +410% return in one year, maximum drawdown 2%, 51 trades."""

AUDIT_QUESTIONS = [
    {
        "key": "C1",
        "kind": "multi",
        "prompt": "Which of these are real problems with this backtest? Tick all that apply.",
        "options": [
            "Look-ahead bias: the signal and the fill both use a close that is only known at the end of that same day.",
            "Fees and slippage are ignored.",
            "Overfitting: the best of 14 settings was picked on the same data it is reported on.",
            "It uses a stop-loss, which always makes backtests unreliable.",
            "51 trades is too many trades for a one-year test.",
            "BTC cannot be backtested on daily candles.",
        ],
        "correct": [0, 1, 2],
        "points": 60,
    },
    {
        "key": "C2",
        "kind": "single",
        "prompt": "If this strategy went live unchanged, what would you expect?",
        "options": [
            "Results much worse than the backtest - the 96% win rate is not believable.",
            "Results close to the backtest, because one year of data is enough.",
            "Better results than the backtest, because live markets trend more.",
        ],
        "correct": [0],
        "points": 20,
    },
    {
        "key": "C3",
        "kind": "text",
        "prompt": "What would you ask the developer to change before trusting this backtest? (2-4 sentences)",
        "points": 0,
    },
]

ALL_QUESTIONS = {q["key"]: q for q in REVIEW_QUESTIONS + AUDIT_QUESTIONS}


def public(questions):
    """Questions as sent to the candidate (without the right answers)."""
    return [{k: v for k, v in q.items() if k not in ("correct",)} for q in questions]


def grade(question, selected) -> float | None:
    """Points for one answer. Multi: (right ticks - wrong ticks) / number of right ones, never below 0."""
    if question["kind"] == "text":
        return None
    picked = {int(i) for i in selected or [] if str(i).lstrip("-").isdigit()}
    correct = set(question["correct"])
    if question["kind"] == "single":
        return float(question["points"]) if picked == correct else 0.0
    share = (len(picked & correct) - len(picked - correct)) / len(correct)
    return round(max(0.0, share) * question["points"], 2)


# --------------------------------------------------------------------------- sample agent trades (Part B)
def agent_trades(candles: list[list[float]], warmup: int) -> list[dict]:
    """Three sample trades on the review scenario, each with one deliberate mistake.

    candles: shown [open, high, low, close]. Returns trades with bar indexes and shown prices."""
    play = list(range(warmup, len(candles)))
    if len(play) < 30:
        return []
    third = len(play) // 3

    def body(i):
        return candles[i][3] - candles[i][0]

    def run_to(entry_bar, side, stop, hold):
        """Exit at the stop if hit, else after `hold` bars at the close."""
        for b in range(entry_bar, min(entry_bar + hold, len(candles) - 1) + 1):
            o, h, l, c = candles[b]
            if stop is not None and side == "long" and l <= stop:
                return b, min(o, stop), "stop"
            if stop is not None and side == "short" and h >= stop:
                return b, max(o, stop), "stop"
        b = min(entry_bar + hold, len(candles) - 1)
        return b, candles[b][3], "time"

    trades = []
    # 1) chases the biggest green candle of the first third, no stop
    signal = max(play[: third - 6], key=body)
    entry = signal + 1
    exit_bar, exit_price, why = run_to(entry, "long", None, 6)
    trades.append(
        {
            "number": 1,
            "side": "long",
            "entry_bar": entry,
            "entry": candles[entry][0],
            "stop": None,
            "risk": "not set (50% of equity)",
            "exit_bar": exit_bar,
            "exit": exit_price,
            "exit_reason": why,
            "note": "Strong breakout candle - momentum is clearly up, so I bought immediately. "
            "No stop needed, the move is obvious.",
        }
    )
    # 2) short in the middle third with a sensible stop but 4% risk
    signal = min(play[third : 2 * third - 6], key=body)
    entry = signal + 1
    stop = round(max(candles[b][1] for b in range(signal - 3, signal + 1)) * 1.001, 4)
    exit_bar, exit_price, why = run_to(entry, "short", stop, 6)
    trades.append(
        {
            "number": 2,
            "side": "short",
            "entry_bar": entry,
            "entry": candles[entry][0],
            "stop": stop,
            "risk": "4% of equity",
            "exit_bar": exit_bar,
            "exit": exit_price,
            "exit_reason": why,
            "note": "High-conviction short after a big red candle, so I used 4x my normal size.",
        }
    )
    # 3) long in the last third; when the price nears the stop the agent moves it lower
    entry = play[2 * third]
    first_stop = round(min(candles[b][2] for b in range(entry - 4, entry)) * 0.999, 4)
    wider = round(first_stop * 0.99, 4)
    exit_bar, exit_price, why = run_to(entry, "long", wider, 8)
    trades.append(
        {
            "number": 3,
            "side": "long",
            "entry_bar": entry,
            "entry": candles[entry][0],
            "stop": first_stop,
            "stop_moved_to": wider,
            "risk": "0.8% of equity (at the first stop)",
            "exit_bar": exit_bar,
            "exit": exit_price,
            "exit_reason": why,
            "note": "Price came close to my stop, but I think it will bounce, so I gave the trade more room "
            "and moved the stop 1% lower.",
        }
    )
    for t in trades:
        direction = 1 if t["side"] == "long" else -1
        t["result_pct"] = round(direction * (t["exit"] - t["entry"]) / t["entry"] * 100, 2)
    return trades
