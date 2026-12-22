"""Sequential orchestrator for three isolated Kraken paper-simulation profiles.

This module only reads public market data and writes local virtual ledgers.
It never submits exchange orders.
"""
import json
import logging
import os
import time

import bot as engine

log = logging.getLogger("cryptosignalauto.multi")


def load_config(path="config/bots.json"):
    with open(path, "r", encoding="utf-8") as handle:
        config = json.load(handle)
    if config.get("simulation_only") is not True:
        raise ValueError("Refusing to run: simulation_only must be true")
    bots = config.get("bots", [])
    if len(bots) != 3:
        raise ValueError("Expected exactly three configured paper bots")
    ids = [item["id"] for item in bots]
    paths = [item["state_path"] for item in bots]
    if len(set(ids)) != 3 or len(set(paths)) != 3:
        raise ValueError("Bot IDs and state paths must be unique")
    if sum(float(item["starting_balance_eur"]) for item in bots) != float(config["total_virtual_capital_eur"]):
        raise ValueError("Configured virtual capital total does not match bot balances")
    return config


def apply_profile(profile):
    strategy = profile["strategy"]
    engine.BOT_ID = profile["id"]
    engine.BOT_NAME = profile["name"]
    engine.STATE_PATH = profile["state_path"]
    engine.STARTING_BALANCE_EUR = float(profile["starting_balance_eur"])
    engine.EMA_FAST = int(strategy["ema_fast"])
    engine.EMA_SLOW = int(strategy["ema_slow"])
    engine.TREND_EMA = int(strategy["trend_ema"])
    engine.RSI_MIN = float(strategy["rsi_min"])
    engine.RSI_MAX = float(strategy["rsi_max"])
    engine.VOLUME_MULTIPLIER = float(strategy["volume_multiplier"])
    engine.POSITION_FRACTION = float(strategy["position_fraction"])
    engine.STOP_PCT = float(strategy["stop_pct"])
    engine.TARGET_PCT = float(strategy["target_pct"])
    engine.MAX_HOLD_HOURS = float(strategy["max_hold_hours"])
    engine.FEE_RATE = float(strategy.get("fee_rate_per_side", 0.001))


def run_profile(profile, available_symbols, pairs):
    apply_profile(profile)
    state = engine.load_state()
    analyses = {}
    for symbol in available_symbols:
        try:
            result = engine.analyse(symbol, pairs[symbol])
            if result:
                analyses[symbol] = result
                log.info("%s %s/EUR close: %.8g EUR", profile["id"], symbol, result["price"])
        except Exception as exc:
            log.warning("%s could not analyse %s: %s", profile["id"], symbol, exc)
        time.sleep(0.35)

    if not analyses:
        log.warning("%s has no usable market data; ledger left unchanged", profile["id"])
        return

    engine.manage_positions(state, analyses)
    if not state["positions"]:
        for symbol in available_symbols:
            signal = analyses.get(symbol)
            if signal and signal["entry"]:
                engine.open_position(state, symbol, signal)
                break

    engine.maybe_daily_summary(state)
    engine.save_state(state)
    log.info(
        "%s complete: balance EUR %.2f; open positions %d; closed trades %d",
        profile["id"], state["balance_eur"], len(state["positions"]), len(state["trades"])
    )


def main():
    if not os.environ.get("TELEGRAM_TOKEN"):
        raise RuntimeError("Set TELEGRAM_TOKEN in GitHub Actions secrets")
    config = load_config()
    pairs = engine.get_eur_spot_pairs()
    available_symbols = [symbol for symbol in engine.SYMBOLS if symbol in pairs]
    if not available_symbols:
        raise RuntimeError("Kraken returned no matching EUR spot pairs")
    for profile in config["bots"]:
        run_profile(profile, available_symbols, pairs)


if __name__ == "__main__":
    main()
