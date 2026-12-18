# CryptoSignalauto

A Telegram **paper-trading only** spot-market simulator. It never places real orders and never connects to an exchange account.

## Simulation settings
- Virtual starting balance: €100.
- Spot-only simulation; no shorts, leverage, exchange keys, or real orders.
- Reads public Kraken spot market data, preferring EUR-quoted pairs.
- Scans BTC, ETH, SOL, BNB, XRP, ADA, DOGE and LINK when the corresponding Kraken EUR market is available.
- Uses completed hourly candles, EMA trend, RSI and volume checks for experimental educational signals.
- One open paper position at a time; stop/target reference levels and a 24-hour time limit.
- Estimates fees and records entries, exits, realized P&L and daily summaries in `data/state.json`.
- Telegram messages are in English.
- GitHub Actions checks hourly; the first daily report is sent on the first successful run, then once per UTC day.

Kraken's public market-data endpoints do not require a Kraken account or API keys. The OHLC endpoint includes a currently forming candle; the bot ignores that final row and uses completed hourly candles only. Kraken documents a rolling limit of 720 OHLC rows, which is sufficient for the hourly indicators used here.

Signals are experimental, can be wrong, and are not a promise of profit. The 30-day paper test is for checking data quality and simulator behavior, not proof of future performance.

## GitHub setup
1. Open **Settings → Secrets and variables → Actions → New repository secret**.
2. Add the required secret `TELEGRAM_TOKEN` with the token from BotFather for `@CryptoSpotSignalsTestBot`. Never commit the token or paste it into chat.
3. The destination is already set to `@CryptoSignalauto`; no channel secret is required.
4. In **Settings → Actions → General → Workflow permissions**, allow read and write permissions so the workflow can save the paper-trading log.
5. The workflow runs hourly and can also be started manually from **Actions → CryptoSignalauto Paper Trading → Run workflow**.

No CoinMarketCap key, Kraken account, or exchange API key is required.

## Local run
Install dependencies with `pip install -r requirements.txt`, set `TELEGRAM_TOKEN` (and optionally `TELEGRAM_CHAT_ID`), then run `python bot.py`.
