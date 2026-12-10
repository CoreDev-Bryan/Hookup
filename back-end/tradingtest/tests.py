import random
from datetime import timedelta
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from positions.models import Application, Position

from . import engine
from .management.commands import fetch_btc_scenarios as fetch
from .models import PricePool, ScenarioRun, TestAttempt
from .picking import classify, pick
from .questions import ALL_QUESTIONS, agent_trades

User = get_user_model()


def candles(n=104, start=60_000.0, drift=0.0, seed=1):
    """Synthetic candles for tests only (real ones come from fetch_btc_scenarios)."""
    rnd = random.Random(seed)
    rows, price = [], start
    for _ in range(n):
        o = price
        c = o * (1 + drift + rnd.uniform(-0.003, 0.003))
        h = max(o, c) * (1 + rnd.uniform(0, 0.002))
        l = min(o, c) * (1 - rnd.uniform(0, 0.002))
        rows.append([round(o, 2), round(h, 2), round(l, 2), round(c, 2)])
        price = c
    return rows


def flat(n=104, price=50_000.0):
    return [[price, price * 1.001, price * 0.999, price] for _ in range(n)]


def pool_rows(n, start=60_000.0, seed=1, t0=1_700_000_000):
    """[time, open, high, low, close] rows, 15 minutes apart."""
    t0 -= t0 % 900
    return [[t0 + i * 900, *row] for i, row in enumerate(candles(n, start=start, drift=0.0003, seed=seed))]


def make_pool(windows_per_kind=10, name="pool", **extra):
    """A pool whose windows are spread out so none of them overlap (30 windows = 30 * 110 candles)."""
    count = windows_per_kind * 3
    starts = [i * 110 for i in range(count)]
    windows = {kind: starts[k::3] for k, kind in enumerate(["trend", "range", "shock"])}
    return PricePool.objects.create(name=name, candles=pool_rows(count * 110 + 10), windows=windows, **extra)


def start_with(client, base):
    return client.post(base + "start/").data


class Base(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("tina@example.com", "Str0ng-pass-123", first_name="Tina")
        self.position = Position.objects.create(title="Financial AI Trainer", outline="x", test_type="trading")
        self.pool = make_pool()
        self.app = Application.objects.create(user=self.user, position=self.position, stage=2, full_name="Tina T")
        self.client = APIClient()
        self.client.force_authenticate(self.user)
        self.base = f"/api/trading-test/{self.app.pk}/"

    def attempt(self):
        return self.app.trading_attempts.order_by("-number").first()

    def start(self):
        return self.client.post(self.base + "start/").data

    def begin(self, order=1):
        return self.client.post(f"{self.base}runs/{order}/begin/").data

    def age(self, order, bars):
        """Pretend the run started `bars` candles ago."""
        run = self.attempt().runs.get(order=order)
        run.started_at = timezone.now() - timedelta(seconds=run.seconds_per_bar * bars + 0.5)
        run.save(update_fields=["started_at"])
        return run


class EngineTests(Base):
    def test_only_revealed_candles_are_sent(self):
        self.start()
        state = self.begin()
        self.assertEqual(state["revealed"], 64)
        self.assertEqual(len(state["candles"]), 64)
        self.assertEqual(state["candles"][-1][3], 100.0)  # rescaled: last warm-up close = 100
        self.age(1, 5)
        state = self.client.get(self.base + "runs/1/").data
        self.assertEqual((state["revealed"], len(state["candles"])), (69, 69))
        self.assertEqual(state["total_bars"], 104)  # the chart knows the length, not the future prices

    def test_order_fills_next_open_and_stop_closes_with_about_minus_1r(self):
        self.start()
        ScenarioRun.objects.filter(attempt=self.attempt(), order=1).update(candles=flat())
        self.begin()
        res = self.client.post(self.base + "runs/1/order/", {"side": "long", "risk_pct": 1, "stop": 99.5,
                                                              "reasoning": "Flat market test entry"}, format="json")
        self.assertEqual(res.status_code, 200, res.data)
        self.assertTrue(res.data["open_trade"]["pending"])
        # make the next candle crash through the stop
        run = self.attempt().runs.get(order=1)
        run.candles[65] = [50_000, 50_010, 49_000, 49_100]
        run.save(update_fields=["candles"])
        self.age(1, 2)
        state = self.client.get(self.base + "runs/1/").data
        trade = state["trades"][0]
        self.assertEqual(trade["entry_bar"], 64)
        self.assertEqual(trade["exit_reason"], "stop")
        # -1R plus costs: with a stop only 0.5% away, fees + slippage add about 0.2R
        self.assertTrue(-1.3 < trade["r_multiple"] < -1.0, trade["r_multiple"])
        self.assertLess(state["equity"], 10_000)

    def test_rules_are_recorded(self):
        self.start()
        self.begin()
        self.client.post(self.base + "runs/1/order/", {"side": "long", "risk_pct": 2, "stop": 98}, format="json")
        self.age(1, 1)
        self.client.get(self.base + "runs/1/")
        res = self.client.post(self.base + "runs/1/modify/", {"stop": 97}, format="json")
        breaks = res.data["rule_breaks"]
        self.assertTrue(any("risked 2%" in b for b in breaks))
        self.assertTrue(any("further away" in b for b in breaks))

    def test_bad_orders_are_refused(self):
        self.start()
        self.begin()
        url = self.base + "runs/1/order/"
        wrong = self.client.post(url, {"side": "long", "risk_pct": 1, "stop": 101}, format="json")
        self.assertIn("below the current price", wrong.data["detail"])
        tight = self.client.post(url, {"side": "short", "risk_pct": 5, "stop": 100.01}, format="json")
        self.assertIn("leverage", tight.data["detail"])
        too_much = self.client.post(url, {"side": "long", "risk_pct": 9, "stop": 99}, format="json")
        self.assertIn("at most", too_much.data["detail"])
        self.client.post(url, {"side": "long", "risk_pct": 1, "stop": 99}, format="json")
        again = self.client.post(url, {"side": "short", "risk_pct": 1, "stop": 101}, format="json")
        self.assertIn("already have", again.data["detail"])

    def test_scenarios_go_in_order(self):
        self.start()
        self.assertEqual(self.client.post(self.base + "runs/2/begin/").status_code, 403)
        self.begin()
        self.age(1, 40)
        self.assertEqual(self.client.post(self.base + "runs/2/begin/").status_code, 200)


class FlowTests(Base):
    def finish_runs(self):
        self.start()
        self.begin(1)
        self.client.post(self.base + "runs/1/order/", {"side": "long", "risk_pct": 1, "stop": 98,
                                                        "reasoning": "Uptrend, buying the pullback"}, format="json")
        self.age(1, 40)
        self.begin(2)
        self.age(2, 40)
        self.begin(3)
        self.age(3, 40)

    def submit(self, text="Sound feedback here."):
        answers = {k: {"selected": q.get("correct", []), "text": text} for k, q in ALL_QUESTIONS.items()}
        return self.client.post(self.base + "submit/", {"answers": answers}, format="json")

    def test_full_test_and_scores(self):
        self.assertEqual(self.client.get(self.base + "questions/").status_code, 400)  # not started
        self.finish_runs()
        overview = self.client.get(self.base).data
        self.assertEqual(overview["state"], "questions")
        data = self.client.get(self.base + "questions/").data
        self.assertEqual(len(data["review"]["agent_trades"]), 3)
        self.assertNotIn("correct", data["review"]["questions"][0])  # answers never sent
        res = self.submit()
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(res.data["state"], "finished")
        attempt = self.attempt()
        self.assertEqual((attempt.score_review, attempt.score_audit), (100.0, 100.0))
        self.assertGreater(attempt.score_trading, 0)
        self.app.refresh_from_db()
        self.assertTrue(self.app.test_submitted)  # "Application submitted" ticked for you
        self.assertIsNotNone(self.app.test_opened_at)
        self.assertEqual(self.submit().status_code, 403)

    def test_unanswered_questions_are_refused(self):
        self.finish_runs()
        res = self.client.post(self.base + "submit/", {"answers": {}}, format="json")
        self.assertEqual(res.status_code, 400)

    def test_partial_credit_for_multi_choice(self):
        from .questions import grade

        b1 = ALL_QUESTIONS["B1"]
        self.assertEqual(grade(b1, [0, 1]), round(2 / 3 * 50, 2))
        self.assertEqual(grade(b1, [0, 1, 2, 3]), round(2 / 3 * 50, 2))  # one wrong tick costs one right one
        self.assertEqual(grade(ALL_QUESTIONS["B2"], [1]), 0.0)
        self.assertIsNone(grade(ALL_QUESTIONS["B3"], []))


class AccessTests(Base):
    def test_only_own_application_at_the_test_step(self):
        other = APIClient()
        other.force_authenticate(User.objects.create_user("bob@example.com", "Str0ng-pass-123"))
        self.assertEqual(other.get(self.base).status_code, 404)
        Application.objects.filter(pk=self.app.pk).update(stage=3)
        self.assertEqual(self.client.get(self.base).status_code, 403)

    def test_google_form_positions_do_not_use_it(self):
        Position.objects.filter(pk=self.position.pk).update(test_type="form")
        self.assertEqual(self.client.get(self.base).status_code, 403)

    def test_position_is_open_once_price_data_exists(self):
        listed = self.client.get(f"/api/positions/{self.position.pk}/").data
        self.assertTrue(listed["is_active"])
        PricePool.objects.update(is_active=False)
        self.assertEqual(self.client.post(self.base + "start/").status_code, 409)
        self.assertFalse(self.client.get(f"/api/positions/{self.position.pk}/").data["is_active"])
        mine = self.client.get("/api/positions/applications/").data[0]
        self.assertEqual((mine["test_kind"], mine["test_form_link"]), ("trading", ""))


class ContentTests(TestCase):
    def test_agent_trades_have_one_mistake_each(self):
        shown = [[round(v / 600, 4) for v in c] for c in candles(seed=5, drift=0.0005)]
        trades = agent_trades(shown, 64)
        self.assertEqual([t["number"] for t in trades], [1, 2, 3])
        self.assertIsNone(trades[0]["stop"])  # no stop
        self.assertIn("4%", trades[1]["risk"])  # too much risk
        self.assertLess(trades[2]["stop_moved_to"], trades[2]["stop"])  # stop moved away
        for t in trades:
            self.assertGreaterEqual(t["entry_bar"], 64)


class FetchCommandTests(TestCase):
    def rows(self):
        """Ten days of synthetic 15-minute candles with a trend, a quiet chop and a crash."""
        t0, rows, price = 1_700_000_000 - 1_700_000_000 % 900, [], 40_000.0
        rnd = random.Random(7)
        for i in range(960):
            drift = 0.002 if 200 <= i < 260 else 0.0
            o = price
            c = o * (1 + drift + rnd.uniform(-0.002, 0.002))
            if i in (600, 601, 602):
                c = o * 0.97  # crash
            rows.append((t0 + i * 900, o, max(o, c) * 1.001, min(o, c) * 0.999, c))
            price = c
        return rows

    def test_stores_a_pool_with_windows_of_each_kind(self):
        rows = self.rows()
        del rows[800]  # the exchange skipped a candle
        with mock.patch.object(fetch, "fetch_coinbase", return_value=rows):
            call_command("fetch_btc_scenarios", "--days", "10", stdout=mock.MagicMock())
        pool = PricePool.objects.get()
        self.assertEqual(len(pool.candles), 959)
        self.assertTrue(all(pool.windows[k] for k in ("trend", "range", "shock")))
        size = pool.window_bars
        for index in sum(pool.windows.values(), []):
            window = pool.candles[index : index + size]
            self.assertEqual(window[-1][0] - window[0][0], (size - 1) * 900)  # never across the gap
        # the crash (candles 600-602) sits in the replay part of the strongest shock windows
        self.assertTrue(any(600 - 64 - 28 <= i <= 600 - 64 - 10 for i in pool.windows["shock"]))
        self.assertTrue(any(140 <= i <= 200 for i in pool.windows["trend"]))  # the steady climb

    def test_replace_stops_using_older_pools(self):
        with mock.patch.object(fetch, "fetch_coinbase", return_value=self.rows()):
            call_command("fetch_btc_scenarios", stdout=mock.MagicMock())
            call_command("fetch_btc_scenarios", "--replace", stdout=mock.MagicMock())
        self.assertEqual(list(PricePool.objects.values_list("is_active", flat=True)), [True, False])


class RandomDataTests(Base):
    def windows(self, attempt):
        return [(r.pool_id, r.pool_index) for r in attempt.runs.all()]

    def test_each_try_has_one_trend_range_and_shock_without_overlap(self):
        self.start()
        attempt = self.attempt()
        self.assertEqual(sorted(r.kind for r in attempt.runs.all()), ["range", "shock", "trend"])
        starts = [i for _p, i in self.windows(attempt)]
        review_index = next(i for i in range(0, len(self.pool.candles), 1)
                            if self.pool.candles[i][1:5] == attempt.review_candles[0])
        starts.append(review_index)
        self.assertEqual(len(starts), 4)
        for a in starts:
            for b in starts:
                self.assertTrue(a == b or abs(a - b) >= self.pool.window_bars)
        run = attempt.runs.first()
        self.assertEqual(run.candles, [r[1:5] for r in self.pool.candles[run.pool_index : run.pool_index + 104]])
        self.assertIsNotNone(run.source_time)

    def test_different_people_get_different_data(self):
        seen = set()
        for n in range(6):
            user = User.objects.create_user(f"p{n}@example.com", "Str0ng-pass-123")
            app = Application.objects.create(user=user, position=self.position, stage=2)
            client = APIClient()
            client.force_authenticate(user)
            start_with(client, f"/api/trading-test/{app.pk}/")
            seen.add(tuple(self.windows(app.trading_attempts.get())))
        self.assertGreater(len(seen), 1)

    def test_a_retake_never_repeats_windows_while_new_ones_exist(self):
        self.start()
        used = set(self.windows(self.attempt()))
        for _ in range(5):
            again = pick(self.user)
            for r in again["runs"]:
                for _pool, index in used:
                    self.assertGreaterEqual(abs(r["index"] - index), self.pool.window_bars)

    def test_repeats_only_when_everything_was_seen(self):
        PricePool.objects.all().delete()
        small = make_pool(windows_per_kind=2)
        self.start()
        self.assertEqual(self.attempt().runs.count(), 3)
        again = pick(self.user)
        self.assertEqual(len(again["runs"]), 3)  # still a full try, some windows repeat
        self.assertTrue(all(r["pool"] == small for r in again["runs"]))

    def test_classify_finds_clear_examples(self):
        rows = FetchCommandTests().rows()
        found = classify([list(r) for r in rows], 64, 40)
        self.assertTrue(all(found.values()))
        self.assertEqual(classify([list(r) for r in rows[:50]], 64, 40), {"trend": [], "range": [], "shock": []})


class RetakeTests(FlowTests):
    def test_retake_after_an_admin_allows_it(self):
        self.finish_runs()
        self.submit()
        first = self.attempt()
        windows = {r.pool_index for r in first.runs.all()}
        self.assertEqual(self.start()["state"], "finished")  # no second try yet
        self.assertEqual(self.app.trading_attempts.count(), 1)

        TestAttempt.objects.filter(pk=first.pk).update(retake_allowed=True)
        overview = self.client.get(self.base).data
        self.assertEqual((overview["state"], overview["attempt_number"]), ("retake", 1))
        overview = self.start()
        self.assertEqual((overview["state"], overview["attempt_number"]), ("trading", 2))
        second = self.attempt()
        self.assertEqual(second.number, 2)
        for run in second.runs.all():
            for index in windows:
                self.assertGreaterEqual(abs(run.pool_index - index), self.pool.window_bars)
        self.assertIsNotNone(TestAttempt.objects.get(pk=first.pk).score_total)  # the first try is kept
        self.assertEqual(self.start()["attempt_number"], 2)  # starting again does not make a third try

        self.app.refresh_from_db()
        self.assertEqual(self.app.test_opened_count, 2)

class AdminPageTests(FlowTests):
    def test_attempt_page_shows_answers_and_trades_to_admins(self):
        self.finish_runs()
        self.submit("My written answer")
        admin = User.objects.create_user("boss@example.com", "Admin-pass-123", is_admin=True)  # not a superuser
        web = self.client_class()
        web.force_login(admin)
        attempt = self.attempt()
        page = web.get(f"/hookup/tradingtest/testattempt/{attempt.pk}/change/").content.decode()
        self.assertIn("My written answer", page)
        self.assertIn("Part A scenarios", page)
        run = attempt.runs.get(order=1)
        run_page = web.get(f"/hookup/tradingtest/scenariorun/{run.pk}/change/").content.decode()
        self.assertIn("Uptrend, buying the pullback", run_page)
        self.assertIn("Real time (hidden)", page)
        self.assertIn(self.pool.name, web.get("/hookup/tradingtest/pricepool/").content.decode())
        res = web.post("/hookup/tradingtest/testattempt/", {"action": "allow_retake", "_selected_action": [attempt.pk]})
        self.assertEqual(res.status_code, 302)
        self.assertTrue(TestAttempt.objects.get(pk=attempt.pk).retake_allowed)


class HistoryTests(TestCase):
    """The History view: up to 6 months before the latest candle on screen, never beyond it."""

    def setUp(self):
        self.user = User.objects.create_user("hana@example.com", "Str0ng-pass-123")
        position = Position.objects.create(title="Trader", outline="x", test_type="trading")
        self.app = Application.objects.create(user=self.user, position=position, stage=2)
        # 6 months of history (17,472 candles) + room for the windows after it; two early windows per kind
        late = [17_600 + i * 110 for i in range(6)]
        self.pool = PricePool.objects.create(
            name="long",
            candles=pool_rows(17_600 + 6 * 110 + 10),
            windows={"trend": [0, late[0], late[3]], "range": [110, late[1], late[4]], "shock": [220, late[2], late[5]]},
        )
        self.client = APIClient()
        self.client.force_authenticate(self.user)
        self.base = f"/api/trading-test/{self.app.pk}/"
        self.client.post(self.base + "start/")
        self.client.post(self.base + "runs/1/begin/")

    def test_windows_with_full_history_are_preferred(self):
        indexes = [r.pool_index for r in ScenarioRun.objects.all()]
        self.assertTrue(all(i >= 17_472 for i in indexes), indexes)

    def test_history_ends_at_the_latest_candle_on_screen(self):
        state = self.client.get(self.base + "runs/1/").data
        for key, count in (("1w", 168), ("1m", 180), ("3m", 182), ("6m", 182)):
            data = self.client.get(self.base + f"runs/1/history/?range={key}").data
            self.assertEqual(len(data["candles"]), count, key)
            self.assertTrue(data["complete"])
            self.assertEqual(data["candles"][-1][3], state["candles"][-1][3])  # same last close, same scale
            self.assertIsNone(data["replay_start"])  # no replayed candle yet, only the warm-up
            self.assertNotIn("time", str(data))  # no dates
        # 5 candles later the history has moved on with the replay, and no further
        run = ScenarioRun.objects.get(attempt__application=self.app, order=1)
        run.started_at = timezone.now() - timedelta(seconds=run.seconds_per_bar * 5 + 0.5)
        run.save(update_fields=["started_at"])
        state = self.client.get(self.base + "runs/1/").data
        data = self.client.get(self.base + "runs/1/history/?range=1w").data
        self.assertEqual(data["candles"][-1][3], state["candles"][-1][3])
        self.assertEqual(data["replay_start"], len(data["candles"]) - 2)  # 5 replayed 15m candles: last 2 hours
        real_last = self.pool.candles[run.pool_index + state["revealed"] - 1][4]
        self.assertAlmostEqual(data["candles"][-1][3], round(real_last * engine.scale(run.candles, 64), 4))

    def test_bad_range_and_missing_pool(self):
        self.assertEqual(self.client.get(self.base + "runs/1/history/?range=5y").status_code, 400)
        PricePool.objects.all().delete()  # runs keep their own candles; only the history is gone
        self.assertEqual(self.client.get(self.base + "runs/1/history/").status_code, 404)
        self.assertEqual(self.client.get(self.base + "runs/1/").status_code, 200)
