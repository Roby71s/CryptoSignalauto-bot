import html
import json
import logging
import os
import time
from datetime import datetime, timezone

import requests

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("cryptosignalauto")

BASE_URL = "https://api.kraken.com"
SYMBOLS = ["BTC", "ETH", "SOL", "BNB", "XRP", "ADA", "DOGE", "LINK"]
BASE_ALIASES = {
    "BTC": {"XBT", "BTC"},
    "ETH": {"ETH"},
    "SOL": {"SOL"},
    "BNB": {"BNB"},
    "XRP": {"XRP"},
    "ADA": {"ADA"},
    "DOGE": {"XDG", "DOGE"},
    "LINK": {"LINK"},
}
STATE_PATH = "data/state.json"
STARTING_BALANCE_EUR = 100.0
MAX_HOLD_HOURS = 24
POSITION_FRACTION = 0.40
STOP_PCT = 0.018
TARGET_PCT = 0.036
FEE_RATE = 0.001
EMA_FAST = 9
EMA_SLOW = 21
TREND_EMA = 50
RSI_MIN = 50
RSI_MAX = 68
VOLUME_MULTIPLIER = 1.10
BOT_ID = "BOT1"
BOT_NAME = "Conservative"
TIMEOUT = 20
SESSION = requests.Session()
SESSION.headers.update({"User-Agent": "CryptoSignalauto-PaperBot/1.0"})


def utc_now():
    return datetime.now(timezone.utc)


def iso_now():
    return utc_now().isoformat()


def load_state():
    os.makedirs("data", exist_ok=True)
    if not os.path.exists(STATE_PATH):
        return {
            "balance_eur": STARTING_BALANCE_EUR,
            "starting_balance_eur": STARTING_BALANCE_EUR,
            "positions": {},
            "trades": [],
            "last_daily_summary": None,
            "created_at": iso_now(),
            "data_source": "Kraken public spot API",
        }
    with open(STATE_PATH, "r", encoding="utf-8") as f:
        state = json.load(f)
    state.setdefault("starting_balance_eur", STARTING_BALANCE_EUR)
    state.setdefault("positions", {})
    state.setdefault("trades", [])
    existing_ids = [
        int(item.get("trade_id", 0))
        for item in list(state["positions"].values()) + list(state["trades"])
        if item.get("trade_id") is not None
    ]
    state.setdefault("next_trade_id", max(existing_ids, default=0) + 1)
    state["next_trade_id"] = max(
        int(state["next_trade_id"]), max(existing_ids, default=0) + 1
    )
    state.setdefault("last_daily_summary", None)
    state.setdefault("data_source", "Kraken public spot API")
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
    payload = response.json()
    errors = payload.get("error", [])
    if errors:
        raise RuntimeError("Kraken API error: " + "; ".join(errors))
    return payload.get("result", {})


def get_eur_spot_pairs():
    """Find supported EUR spot markets from Kraken's live AssetPairs catalogue."""
    markets = get_json("/0/public/AssetPairs")
    pairs = {}
    for market in markets.values():
        wsname = market.get("wsname", "")
        if "/" not in wsname:
            continue
        base, quote = wsname.split("/", 1)
        if quote != "EUR":
            continue
        for symbol, aliases in BASE_ALIASES.items():
            if base in aliases and symbol not in pairs:
                pair = market.get("altname") or wsname.replace("/", "")
                pairs[symbol] = pair
    return pairs


def get_candles(pair):
    result = get_json("/0/public/OHLC", {"pair": pair, "interval": 60})
    result_keys = [key for key in result if key != "last"]
    if not result_keys:
        raise RuntimeError(f"Kraken returned no OHLC data for {pair}")
    rows = result[result_keys[0]]
    # Kraken includes the currently forming candle as the final row.
    completed_rows = rows[:-1]
    return [
        {
            "close": float(row[4]),
            "volume": float(row[6]),
            "close_time": int(float(row[0]) + 3600),
        }
        for row in completed_rows
    ]


def get_trade_flow(pair):
    """Summarise the latest Kraken trades and disclose the sampled time window."""
    result = get_json("/0/public/Trades", {"pair": pair})
    keys = [key for key in result if key != "last"]
    if not keys:
        raise RuntimeError(f"Kraken returned no recent trades for {pair}")
    trades = result[keys[0]]
    cutoff = time.time() - 3600
    recent = [t for t in trades if float(t[2]) >= cutoff]
    buy_eur = sum(float(t[0]) * float(t[1]) for t in recent if t[3] == "b")
    sell_eur = sum(float(t[0]) * float(t[1]) for t in recent if t[3] == "s")
    oldest_age_minutes = (
        max(0.0, (time.time() - min(float(t[2]) for t in trades)) / 60)
        if trades else 0.0
    )
    total = buy_eur + sell_eur
    return {
        "buy_volume_eur": buy_eur,
        "sell_volume_eur": sell_eur,
        "buy_sell_ratio": (buy_eur / sell_eur) if sell_eur > 0 else None,
        "trade_count": len(recent),
        "sample_minutes": min(60.0, oldest_age_minutes),
        "sample_complete": oldest_age_minutes >= 60.0,
        "buy_share_pct": (buy_eur / total * 100) if total > 0 else None,
    }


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


def analyse(symbol, pair):
    candles = get_candles(pair)
    if len(candles) < 55:
        log.warning("Not enough completed hourly candles for %s", symbol)
        return None
    closes = [c["close"] for c in candles]
    volumes = [c["volume"] for c in candles]
    fast_now = ema(closes[-max(EMA_FAST * 3, 40):], EMA_FAST)
    slow_now = ema(closes[-max(EMA_SLOW * 3, 50):], EMA_SLOW)
    fast_prev = ema(closes[:-1][-max(EMA_FAST * 3, 40):], EMA_FAST)
    slow_prev = ema(closes[:-1][-max(EMA_SLOW * 3, 50):], EMA_SLOW)
    trend = ema(closes[-max(TREND_EMA + 20, 70):], TREND_EMA)
    current_rsi = rsi(closes)
    avg_volume = sum(volumes[-21:-1]) / 20
    current_volume = volumes[-1]
    price = closes[-1]
    if None in (fast_now, slow_now, fast_prev, slow_prev, trend, current_rsi):
        return None
    crossed_up = fast_prev <= slow_prev and fast_now > slow_now
    crossed_down = fast_prev >= slow_prev and fast_now < slow_now
    above_trend = price > trend
    rsi_ok = RSI_MIN <= current_rsi <= RSI_MAX
    volume_ok = avg_volume > 0 and current_volume > avg_volume * VOLUME_MULTIPLIER
    entry = crossed_up and above_trend and rsi_ok and volume_ok

    # Trade-side flow is diagnostic only; a flow-data outage must not block price analysis.
    try:
        trade_flow = get_trade_flow(pair)
    except Exception as exc:
        log.warning("Could not retrieve buy/sell trade flow for %s: %s", symbol, exc)
        trade_flow = {
            "buy_volume_eur": 0.0, "sell_volume_eur": 0.0,
            "buy_sell_ratio": None, "trade_count": 0,
            "sample_minutes": 0.0, "sample_complete": False,
            "buy_share_pct": None,
        }
    log.info(
        "Signal check %s: crossed_up=%s above_trend=%s RSI=%.1f rsi_ok=%s "
        "candle_volume=%.3fx average volume volume_ok=%s "
        "recent_trades_buy_EUR=%.2f sell_EUR=%.2f buy_share=%s%% "
        "sample_minutes=%.1f sample_complete=%s entry=%s",
        symbol, crossed_up, above_trend, current_rsi, rsi_ok,
        (current_volume / avg_volume) if avg_volume > 0 else 0.0,
        volume_ok, trade_flow["buy_volume_eur"], trade_flow["sell_volume_eur"],
        f'{trade_flow["buy_share_pct"]:.1f}' if trade_flow["buy_share_pct"] is not None else "n/a",
        trade_flow["sample_minutes"], trade_flow["sample_complete"], entry
    )
    return {
        "price": price,
        "trade_flow": trade_flow,
        "rsi": current_rsi,
        "ema_fast": fast_now,
        "ema_slow": slow_now,
        "bearish_cross": crossed_down,
        "entry": entry,
    }


def send_telegram_bot_image(event_label):
    """Post the bot's visual identifier before an opening or closing text update."""
    token = os.environ.get("TELEGRAM_TOKEN", "").strip()
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip() or "@CryptoSignalauto"
    if not token:
        raise RuntimeError("Missing TELEGRAM_TOKEN GitHub secret")
    bot_number = BOT_ID[-1]
    names = {"1": "CONSERVATIVE", "2": "MOMENTUM", "3": "ACTIVE TRADER"}
    caption = f"🤖 <b>{BOT_ID} · {names.get(bot_number, BOT_NAME.upper())}</b>\n{event_label}"
    # wsrv.nl converts the repository's existing SVG artwork to PNG for Telegram photo delivery.
    photo_url = (
        "https://wsrv.nl/?url=raw.githubusercontent.com%2FRoby71s%2F"
        f"CryptoSignalauto-bot%2Fmain%2Fassets%2Fbot{bot_number}.svg&output=png"
    )
    try:
        response = SESSION.post(
            f"https://api.telegram.org/bot{token}/sendPhoto",
            json={"chat_id": chat_id, "photo": photo_url, "caption": caption, "parse_mode": "HTML"},
            timeout=TIMEOUT,
        )
        response.raise_for_status()
        payload = response.json()
        if not payload.get("ok"):
            raise RuntimeError(f"Telegram photo API error: {payload}")
    except Exception as exc:
        # A decorative image failure must never interrupt the paper-simulation update.
        log.warning("Could not post %s image for %s: %s", BOT_ID, event_label, exc)


def send_telegram(message):
    token = os.environ.get("TELEGRAM_TOKEN", "").strip()
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip() or "@CryptoSignalauto"
    if not token:
        raise RuntimeError("Missing TELEGRAM_TOKEN GitHub secret")
    response = SESSION.post(
        f"https://api.telegram.org/bot{token}/sendMessage",
        json={"chat_id": chat_id, "text": message, "parse_mode": "HTML", "disable_web_page_preview": True},
        timeout=TIMEOUT,
    )
    response.raise_for_status()
    payload = response.json()
    if not payload.get("ok"):
        raise RuntimeError(f"Telegram API error: {payload}")
    return payload


def open_position(state, symbol, signal):
    balance = float(state["balance_eur"])
    stake_eur = balance * POSITION_FRACTION
    entry_price = signal["price"]
    quantity = stake_eur / entry_price
    trade_id = int(state.get("next_trade_id", 1))
    state["next_trade_id"] = trade_id + 1
    position = {
        "trade_id": trade_id,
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
    flow = signal.get("trade_flow") or {}
    buy_share = flow.get("buy_share_pct")
    flow_line = (
        f"🟢 Buy flow: €{flow.get('buy_volume_eur', 0):,.0f}  |  "
        f"🔴 Sell flow: €{flow.get('sell_volume_eur', 0):,.0f}\n"
        f"Buy share: {buy_share:.1f}%  |  Trades: {flow.get('trade_count', 0)}"
        if buy_share is not None else "Trade flow: temporarily unavailable"
    )
    buy_share_text = (
        f"{buy_share:.1f}% of the recent traded volume was on the buy side."
        if buy_share is not None else "Buy/sell flow data is temporarily unavailable."
    )
    sample_text = f"Observation window: approximately {flow.get('sample_minutes', 0):.0f} minutes."
    message = (
        f"🟢 <b>{BOT_ID}-{trade_id:03d} · NEW PAPER SPOT TRADE</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"🪙 <b>{symbol}/EUR</b> · Simulated buy\n"
        f"💶 <b>Entry price:</b> €{entry_price:.8g}\n"
        "The market price recorded when the simulated position was opened.\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "💼 <b>VIRTUAL ACCOUNT</b>\n"
        f"• Account balance before entry: €{balance:.2f}\n"
        f"• Amount allocated to this trade: <b>€{stake_eur:.2f}</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "🎯 <b>TARGET & RISK LEVELS</b>\n"
        f"• Target price: <b>€{position['target_price']:.8g}</b> (+{TARGET_PCT*100:.1f}%)\n"
        "  The bot will close the simulated trade if this level is reached.\n"
        f"• Stop level: <b>€{position['stop_price']:.8g}</b> (-{STOP_PCT*100:.1f}%)\n"
        "  This is the level used to limit the simulated loss.\n"
        "These are reference levels; the actual simulated exit price may differ.\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "🔎 <b>WHY DID THE BOT OPEN THIS TRADE?</b>\n"
        f"• RSI (14): <b>{signal['rsi']:.1f}</b> — a momentum indicator. A reading above 50 can indicate positive recent momentum, but it does not guarantee a price rise.\n"
        "• The bot detected a bullish moving-average crossover, price above its trend average, and hourly volume above its recent average.\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "🌊 <b>RECENT BUY & SELL ACTIVITY</b>\n"
        f"{flow_line}\n"
        f"{buy_share_text} {sample_text}\n"
        "This describes observed trades; it cannot predict the next price move on its own.\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "💡 <b>IN SIMPLE TERMS</b>\n"
        "The bot found several positive technical conditions and opened a virtual position. It will now monitor the price for the target, stop level, or another exit condition.\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "📡 Data source: Kraken public spot data\n"
        "🧪 <b>SIMULATION ONLY</b> · No real orders or money involved"
    )
    send_telegram_bot_image("NEW PAPER SPOT TRADE")
    send_telegram(message)
    log.info("Opened paper position %s", symbol)


def close_position(state, symbol, position, exit_price, reason):
    quantity = float(position["quantity"])
    entry_price = float(position["entry_price"])
    stake_eur = float(position["stake_eur"])
    gross_pnl_eur = quantity * (exit_price - entry_price)
    entry_fee = stake_eur * FEE_RATE
    exit_value_eur = quantity * exit_price
    exit_fee = exit_value_eur * FEE_RATE
    net_pnl_eur = gross_pnl_eur - entry_fee - exit_fee
    state["balance_eur"] = round(float(state["balance_eur"]) + net_pnl_eur, 4)
    trade_id = int(position.get("trade_id", 0))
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
    result_pct = (net_pnl_eur / stake_eur * 100) if stake_eur else 0.0
    reason_explanation = {
        "Stop reference reached": "The price reached the stop level set by the strategy.",
        "Target reference reached": "The price reached the target level set by the strategy.",
        f"{MAX_HOLD_HOURS}-hour time limit": f"The position reached the maximum holding period of {MAX_HOLD_HOURS} hours.",
        "Bearish EMA crossover": "The moving averages indicated a possible shift in momentum to the downside.",
    }.get(reason, "The position was closed according to the bot's automated rules.")
    send_telegram_bot_image("PAPER TRADE CLOSED")
    send_telegram(
        f"{result_emoji} <b>{BOT_ID}-{trade_id:03d} · PAPER TRADE CLOSED</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"🪙 <b>{symbol}/EUR</b>\n"
        f"• Entry price: €{entry_price:.8g}\n"
        f"• Exit price: €{exit_price:.8g}\n"
        f"• Closing reason: <b>{html.escape(reason)}</b>\n"
        f"{reason_explanation}\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "📊 <b>SIMULATION RESULT</b>\n"
        f"• Estimated net result: <b>€{net_pnl_eur:+.2f} ({result_pct:+.2f}%)</b>\n"
        f"• Estimated fees: €{entry_fee + exit_fee:.2f}\n"
        f"• Updated virtual balance: <b>€{state['balance_eur']:.2f}</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "This is an estimate based on recorded prices and assumed fees. A real execution could produce a different result.\n"
        "🧪 <b>SIMULATION ONLY</b> · No real orders or money involved"
    )
    log.info("Closed %s: %+.2f EUR (%s)", symbol, net_pnl_eur, reason)


def manage_positions(state, analyses):
    for symbol, position in list(state["positions"].items()):
        signal = analyses.get(symbol)
        if not signal:
            continue
        price = signal["price"]
        opened = datetime.fromisoformat(position["opened_at"])
        age_hours = (utc_now() - opened).total_seconds() / 3600
        reason = None
        if price <= float(position["stop_price"]):
            reason = "Stop reference reached"
        elif price >= float(position["target_price"]):
            reason = "Target reference reached"
        elif age_hours >= MAX_HOLD_HOURS:
            reason = f"{MAX_HOLD_HOURS}-hour time limit"
        elif signal["bearish_cross"]:
            reason = "Bearish EMA crossover"
        if reason:
            close_position(state, symbol, position, price, reason)


def maybe_daily_summary(state):
    today = utc_now().date().isoformat()
    if state.get("last_daily_summary") == today:
        return
    trades = state["trades"]
    closed_today = [t for t in trades if t.get("closed_at", "").startswith(today)]
    pnl_today = sum(float(t.get("net_pnl_eur", 0)) for t in closed_today)
    wins = sum(1 for t in closed_today if float(t.get("net_pnl_eur", 0)) > 0)
    message = (
        "📊 <b>DAILY PERFORMANCE REPORT</b>\n"
        f"<i>{today} · UTC</i>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "💼 <b>VIRTUAL ACCOUNT</b>\n"
        f"Bot: {BOT_ID} · {BOT_NAME}\n"
        f"Starting balance: €{float(state.get('starting_balance_eur', STARTING_BALANCE_EUR)):.2f}\n"
        f"Current balance: <b>€{float(state['balance_eur']):.2f}</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "📈 <b>TRADING ACTIVITY</b>\n"
        f"Open positions: {len(state['positions'])}\n"
        f"Trades closed today: {len(closed_today)}\n"
        f"Winning trades today: {wins}\n"
        f"Today's realized P&L: <b>€{pnl_today:+.2f}</b>\n"
        f"All-time closed trades: {len(trades)}\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "📡 Market data: Kraken · Spot only\n"
        "🧪 <b>SIMULATION ONLY</b> · No real orders"
    )
    send_telegram(message)
    state["last_daily_summary"] = today


def main():
    if not os.environ.get("TELEGRAM_TOKEN"):
        raise RuntimeError("Set TELEGRAM_TOKEN in GitHub Actions secrets")
    state = load_state()
    pairs = get_eur_spot_pairs()
    available_symbols = [symbol for symbol in SYMBOLS if symbol in pairs]
    if not available_symbols:
        raise RuntimeError("Kraken returned no matching EUR spot pairs")

    analyses = {}
    for symbol in available_symbols:
        try:
            result = analyse(symbol, pairs[symbol])
            if result:
                analyses[symbol] = result
                log.info("Kraken %s/EUR close: %.8g EUR", symbol, result["price"])
        except Exception as exc:
            log.warning("Could not analyse %s on Kraken: %s", symbol, exc)
        time.sleep(0.20)

    if not analyses:
        raise RuntimeError("Kraken returned no usable hourly market data")
    manage_positions(state, analyses)

    # Keep one open paper position at a time for easier auditability.
    if not state["positions"]:
        for symbol in available_symbols:
            signal = analyses.get(symbol)
            if signal and signal["entry"]:
                open_position(state, symbol, signal)
                break

    maybe_daily_summary(state)
    save_state(state)
    log.info(
        "Run complete. Source Kraken; balance EUR %.2f; open positions %d; closed trades %d; pairs scanned %d",
        state["balance_eur"], len(state["positions"]), len(state["trades"]), len(analyses)
    )


if __name__ == "__main__":
    main()
