import json
import logging
import os
import time
from datetime import datetime, timezone

import requests

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("cryptosignalauto")

BASE_URL = "https://api.binance.com"
SYMBOLS = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT", "ADAUSDT", "DOGEUSDT", "LINKUSDT"]
STATE_PATH = "data/state.json"
STARTING_BALANCE_EUR = 100.0
MAX_HOLD_HOURS = 24
POSITION_FRACTION = 0.40
STOP_PCT = 0.018
TARGET_PCT = 0.036
FEE_RATE = 0.001
TIMEOUT = 15
SESSION = requests.Session()


def utc_now():
    return datetime.now(timezone.utc)


def iso_now():
    return utc_now().isoformat()


def load_state():
    os.makedirs("data", exist_ok=True)
    if not os.path.exists(STATE_PATH):
        return {
            "balance_eur": STARTING_BALANCE_EUR,
            "positions": {},
            "trades": [],
            "last_daily_summary": None,
            "created_at": iso_now(),
        }
    with open(STATE_PATH, "r", encoding="utf-8") as f:
        state = json.load(f)
    state.setdefault("balance_eur", STARTING_BALANCE_EUR)
    state.setdefault("positions", {})
    state.setdefault("trades", [])
    state.setdefault("last_daily_summary", None)
    return state


def save_state(state):
    os.makedirs("data", exist_ok=True)
    tmp = STATE_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2)
    os.replace(tmp, STATE_PATH)


def get_json(path, params=None):
    response = SESSION.get(BASE_URL + path, params=params, timeout=TIMEOUT)
    response.raise_for_status()
    return response.json()


def get_eurusdt():
    # Binance EURUSDT is USDT per EUR; invert to convert USDT values to EUR.
    price = float(get_json("/api/v3/ticker/price", {"symbol": "EURUSDT"})["price"])
    if price <= 0:
        raise ValueError("Invalid EURUSDT conversion rate")
    return price


def get_candles(symbol):
    rows = get_json("/api/v3/klines", {"symbol": symbol, "interval": "1h", "limit": 80})
    return [
        {"close": float(row[4]), "volume": float(row[5]), "close_time": int(row[6])}
        for row in rows[:-1]  # Ignore the still-forming hourly candle.
    ]


def ema(values, period):
    if len(values) < period:
        return None
    alpha = 2.0 / (period + 1)
    result = sum(values[:period]) / period
    for value in values[period:]:
        result = value * alpha + result * (1 - alpha)
    return result


def rsi(values, period=14):
    if len(values) <= period:
        return None
    changes = [values[i] - values[i - 1] for i in range(1, len(values))]
    gains = [max(change, 0.0) for change in changes[-period:]]
    losses = [max(-change, 0.0) for change in changes[-period:]]
    avg_gain = sum(gains) / period
    avg_loss = sum(losses) / period
    if avg_loss == 0:
        return 100.0
    rs = avg_gain / avg_loss
    return 100.0 - (100.0 / (1.0 + rs))


def analyse(symbol):
    candles = get_candles(symbol)
    if len(candles) < 55:
        return None
    closes = [c["close"] for c in candles]
    volumes = [c["volume"] for c in candles]
    fast_now = ema(closes[-40:], 9)
    slow_now = ema(closes[-50:], 21)
    fast_prev = ema(closes[:-1][-40:], 9)
    slow_prev = ema(closes[:-1][-50:], 21)
    trend = ema(closes[-70:], 50)
    current_rsi = rsi(closes)
    avg_volume = sum(volumes[-21:-1]) / 20
    current_volume = volumes[-1]
    price = closes[-1]
    if None in (fast_now, slow_now, fast_prev, slow_prev, trend, current_rsi):
        return None
    crossed_up = fast_prev <= slow_prev and fast_now > slow_now
    crossed_down = fast_prev >= slow_prev and fast_now < slow_now
    entry = crossed_up and price > trend and 50 <= current_rsi <= 68 and current_volume > avg_volume * 1.10
    return {
        "price": price,
        "rsi": current_rsi,
        "ema_fast": fast_now,
        "ema_slow": slow_now,
        "bearish_cross": crossed_down,
        "entry": entry,
    }


def send_telegram(message):
    token = os.environ.get("TELEGRAM_TOKEN", "").strip()
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip() or "@CryptoSignalauto"
    if not token:
        raise RuntimeError("Missing TELEGRAM_TOKEN GitHub secret")
    response = SESSION.post(
        f"https://api.telegram.org/bot{token}/sendMessage",
        json={"chat_id": chat_id, "text": message, "disable_web_page_preview": True},
        timeout=TIMEOUT,
    )
    response.raise_for_status()
    payload = response.json()
    if not payload.get("ok"):
        raise RuntimeError(f"Telegram API error: {payload}")
    return payload


def open_position(state, symbol, signal, eur_usdt):
    balance = float(state["balance_eur"])
    stake_eur = balance * POSITION_FRACTION
    entry_price = signal["price"]
    stake_usdt = stake_eur * eur_usdt
    quantity = stake_usdt / entry_price
    position = {
        "symbol": symbol,
        "entry_price": entry_price,
        "quantity": quantity,
        "stake_eur": stake_eur,
        "stop_price": entry_price * (1 - STOP_PCT),
        "target_price": entry_price * (1 + TARGET_PCT),
        "opened_at": iso_now(),
        "entry_rsi": signal["rsi"],
    }
    state["positions"][symbol] = position
    message = (
        "🟢 PAPER SPOT ENTRY\n"
        f"Asset: {symbol}\n"
        f"Entry: {entry_price:.8g} USDT\n"
        f"Virtual allocation: €{stake_eur:.2f} of €{balance:.2f}\n"
        f"Stop: {position['stop_price']:.8g} USDT ({STOP_PCT*100:.1f}%)\n"
        f"Target: {position['target_price']:.8g} USDT (+{TARGET_PCT*100:.1f}%)\n"
        f"RSI(14): {signal['rsi']:.1f}\n"
        "Mode: SIMULATION ONLY — no real order."
    )
    send_telegram(message)
    log.info("Opened paper position %s", symbol)


def close_position(state, symbol, position, exit_price, reason, eur_usdt):
    quantity = float(position["quantity"])
    entry_price = float(position["entry_price"])
    stake_eur = float(position["stake_eur"])
    gross_pnl_eur = quantity * (exit_price - entry_price) / eur_usdt
    entry_fee = stake_eur * FEE_RATE
    exit_value_eur = quantity * exit_price / eur_usdt
    exit_fee = exit_value_eur * FEE_RATE
    net_pnl_eur = gross_pnl_eur - entry_fee - exit_fee
    state["balance_eur"] = round(float(state["balance_eur"]) + net_pnl_eur, 4)
    trade = {
        **position,
        "exit_price": exit_price,
        "closed_at": iso_now(),
        "reason": reason,
        "gross_pnl_eur": round(gross_pnl_eur, 4),
        "fees_eur": round(entry_fee + exit_fee, 4),
        "net_pnl_eur": round(net_pnl_eur, 4),
    }
    state["trades"].append(trade)
    del state["positions"][symbol]
    result_emoji = "🟢" if net_pnl_eur >= 0 else "🔴"
    send_telegram(
        f"{result_emoji} PAPER SPOT EXIT\n"
        f"Asset: {symbol}\n"
        f"Entry: {entry_price:.8g} USDT\n"
        f"Exit: {exit_price:.8g} USDT\n"
        f"Reason: {reason}\n"
        f"Net result (estimated fees included): €{net_pnl_eur:+.2f}\n"
        f"Virtual balance: €{state['balance_eur']:.2f}\n"
        "Simulation only."
    )
    log.info("Closed %s: %+.2f EUR (%s)", symbol, net_pnl_eur, reason)


def manage_positions(state, analyses, eur_usdt):
    for symbol, position in list(state["positions"].items()):
        signal = analyses.get(symbol)
        if not signal:
            continue
        price = signal["price"]
        opened = datetime.fromisoformat(position["opened_at"])
        age_hours = (utc_now() - opened).total_seconds() / 3600
        reason = None
        if price <= float(position["stop_price"]):
            reason = "Stop-loss reached"
        elif price >= float(position["target_price"]):
            reason = "Take-profit reached"
        elif age_hours >= MAX_HOLD_HOURS:
            reason = "24-hour time limit"
        elif signal["bearish_cross"]:
            reason = "Bearish EMA crossover"
        if reason:
            close_position(state, symbol, position, price, reason, eur_usdt)


def maybe_daily_summary(state):
    today = utc_now().date().isoformat()
    if state.get("last_daily_summary") == today:
        return
    trades = state["trades"]
    closed_today = [t for t in trades if t.get("closed_at", "").startswith(today)]
    pnl_today = sum(float(t.get("net_pnl_eur", 0)) for t in closed_today)
    wins = sum(1 for t in closed_today if float(t.get("net_pnl_eur", 0)) > 0)
    message = (
        "📊 DAILY PAPER-TRADING REPORT\n"
        f"Date (UTC): {today}\n"
        f"Virtual balance: €{float(state['balance_eur']):.2f}\n"
        f"Open positions: {len(state['positions'])}\n"
        f"Closed trades today: {len(closed_today)} | Wins: {wins}\n"
        f"Today's realized P&L: €{pnl_today:+.2f}\n"
        f"Total closed trades: {len(trades)}\n"
        "Spot simulation only — no real orders."
    )
    send_telegram(message)
    state["last_daily_summary"] = today


def main():
    if not os.environ.get("TELEGRAM_TOKEN"):
        raise RuntimeError("Set TELEGRAM_TOKEN in GitHub Actions secrets")
    state = load_state()
    eur_usdt = get_eurusdt()
    analyses = {}
    for symbol in SYMBOLS:
        try:
            result = analyse(symbol)
            if result:
                analyses[symbol] = result
        except Exception as exc:
            log.warning("Could not analyse %s: %s", symbol, exc)
        time.sleep(0.15)

    manage_positions(state, analyses, eur_usdt)

    # Keep one open position at a time to make the small virtual account easier to audit.
    if not state["positions"]:
        for symbol in SYMBOLS:
            signal = analyses.get(symbol)
            if signal and signal["entry"]:
                open_position(state, symbol, signal, eur_usdt)
                break

    maybe_daily_summary(state)
    save_state(state)
    log.info(
        "Run complete. Balance EUR %.2f; open positions %d; closed trades %d",
        state["balance_eur"], len(state["positions"]), len(state["trades"])
    )


if __name__ == "__main__":
    main()
