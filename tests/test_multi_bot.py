import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import bot
import multi_bot_runner


class MultiBotConfigurationTests(unittest.TestCase):
    def test_three_profiles_have_independent_ledgers_and_capital(self):
        config = multi_bot_runner.load_config()
        self.assertEqual(len(config["bots"]), 3)
        self.assertEqual(len({item["id"] for item in config["bots"]}), 3)
        self.assertEqual(len({item["state_path"] for item in config["bots"]}), 3)
        self.assertEqual(
            sum(item["starting_balance_eur"] for item in config["bots"]),
            config["total_virtual_capital_eur"],
        )
        self.assertEqual(config["total_virtual_capital_eur"], 3000)
        self.assertTrue(all(item["starting_balance_eur"] == 1000 for item in config["bots"]))

    def test_profile_application_sets_distinct_parameters(self):
        config = multi_bot_runner.load_config()
        profiles = {item["id"]: item for item in config["bots"]}
        multi_bot_runner.apply_profile(profiles["BOT2"])
        self.assertEqual(bot.BOT_ID, "BOT2")
        self.assertEqual(bot.EMA_FAST, 5)
        self.assertEqual(bot.EMA_SLOW, 13)
        self.assertEqual(bot.STARTING_BALANCE_EUR, 1000)
        multi_bot_runner.apply_profile(profiles["BOT3"])
        self.assertEqual(bot.BOT_ID, "BOT3")
        self.assertEqual(bot.MAX_HOLD_HOURS, 18)
        self.assertEqual(bot.STATE_PATH, "data/bot3_state.json")

    def test_ledgers_load_independently(self):
        with tempfile.TemporaryDirectory() as folder:
            original_path = bot.STATE_PATH
            original_start = bot.STARTING_BALANCE_EUR
            try:
                first = Path(folder) / "bot2.json"
                second = Path(folder) / "bot3.json"
                bot.STATE_PATH = str(first)
                bot.STARTING_BALANCE_EUR = 1000
                state2 = bot.load_state()
                state2["balance_eur"] = 991.25
                bot.save_state(state2)
                bot.STATE_PATH = str(second)
                state3 = bot.load_state()
                self.assertEqual(state3["balance_eur"], 1000)
                self.assertEqual(json.loads(first.read_text())["balance_eur"], 991.25)
            finally:
                bot.STATE_PATH = original_path
                bot.STARTING_BALANCE_EUR = original_start

    def test_open_alert_has_bot_prefix_and_real_line_breaks(self):
        bot.BOT_ID = "BOT2"
        bot.POSITION_FRACTION = 0.25
        bot.STOP_PCT = 0.015
        bot.TARGET_PCT = 0.03
        state = {"balance_eur": 1000.0, "positions": {}, "next_trade_id": 1}
        signal = {
            "price": 100.0,
            "rsi": 60.0,
            "trade_flow": {"buy_volume_eur": 50, "sell_volume_eur": 25,
                           "trade_count": 5, "sample_minutes": 60,
                           "buy_share_pct": 66.7},
        }
        with patch.object(bot, "send_telegram"), patch.object(bot, "send_telegram_bot_image"):
            bot.open_position(state, "BTC", signal)
        message = None
        # The detailed text is sent separately after the image.
        with patch.object(bot, "send_telegram") as send, patch.object(bot, "send_telegram_bot_image"):
            bot.open_position(state, "BTC", signal)
            message = send.call_args.args[0]
        self.assertIn("BOT2-001", message)
        self.assertIn("\n", message)
        self.assertNotIn("\\n", message)
        self.assertIn("SIMULATION ONLY", message)
        self.assertIn("COIN: BTC/EUR", message)

    def test_close_accounting_and_bot_prefixed_id(self):
        bot.BOT_ID = "BOT3"
        bot.FEE_RATE = 0.001
        position = {
            "trade_id": 1, "symbol": "BTC", "entry_price": 100.0,
            "quantity": 0.1, "stake_eur": 10.0, "stop_price": 98.0,
            "target_price": 104.0, "opened_at": bot.iso_now(), "entry_rsi": 60.0,
        }
        state = {"balance_eur": 1000.0, "positions": {"BTC": position}, "trades": []}
        with patch.object(bot, "send_telegram") as send, patch.object(bot, "send_telegram_bot_image"):
            bot.close_position(state, "BTC", position, 110.0, "Target reference reached")
        self.assertAlmostEqual(state["balance_eur"], 1000.979, places=3)
        self.assertEqual(len(state["trades"]), 1)
        self.assertNotIn("BTC", state["positions"])
        self.assertIn("BOT3-001", send.call_args.args[0])

    def test_no_live_order_api_or_private_exchange_endpoint(self):
        source = Path("bot.py").read_text(encoding="utf-8").lower()
        runner = Path("multi_bot_runner.py").read_text(encoding="utf-8").lower()
        forbidden = ("addorder", "private/", "createorder", "place_order")
        for marker in forbidden:
            self.assertNotIn(marker, source)
            self.assertNotIn(marker, runner)
        self.assertIn("simulation_only", runner)


if __name__ == "__main__":
    unittest.main()
