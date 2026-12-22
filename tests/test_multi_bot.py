import json
import tempfile
import unittest
from pathlib import Path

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
        self.assertEqual(config["total_virtual_capital_eur"], 300)

    def test_profile_application_sets_distinct_parameters(self):
        config = multi_bot_runner.load_config()
        profiles = {item["id"]: item for item in config["bots"]}
        multi_bot_runner.apply_profile(profiles["BOT2"])
        self.assertEqual(bot.BOT_ID, "BOT2")
        self.assertEqual(bot.EMA_FAST, 5)
        self.assertEqual(bot.EMA_SLOW, 13)
        self.assertEqual(bot.STARTING_BALANCE_EUR, 100)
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
                bot.STARTING_BALANCE_EUR = 100
                state2 = bot.load_state()
                state2["balance_eur"] = 91.25
                bot.save_state(state2)
                bot.STATE_PATH = str(second)
                state3 = bot.load_state()
                self.assertEqual(state3["balance_eur"], 100)
                self.assertEqual(json.loads(first.read_text())["balance_eur"], 91.25)
            finally:
                bot.STATE_PATH = original_path
                bot.STARTING_BALANCE_EUR = original_start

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
