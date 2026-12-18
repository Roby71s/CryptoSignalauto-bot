# CryptoSignalauto

A Telegram **paper-trading only** spot-signal tracker. It never places real orders and never connects to an exchange account.

## Strategy and safeguards
- Virtual starting balance: €100.
- Spot-only long positions; no shorts, leverage, exchange keys, or real orders.
- Scans a small list of liquid Binance spot markets once per hour.
- Uses hourly EMA trend, RSI, and volume confirmation for educational signals.
- One open paper position at a time; stop-loss, take-profit and a 24-hour time limit.
- Logs entries, exits, realized P&L, and daily summaries in `data/state.json`.
- Telegram messages are in English.

Signals are experimental and are not financial advice or a promise of profit. A 30-day paper test is for evaluating the system, not proof of future performance.

## GitHub setup
1. Open **Settings → Secrets and variables → Actions → New repository secret**.
2. Add the required secret `TELEGRAM_TOKEN` with the token from BotFather for `@CryptoSpotSignalsTestBot`. Never commit the token or paste it into chat.
3. The destination is already set to `@CryptoSignalauto`; no channel secret is required.
4. In **Settings → Actions → General → Workflow permissions**, allow read and write permissions so the workflow can save the paper-trading log.
5. The workflow runs hourly and can also be started manually from **Actions → CryptoSignalauto Paper Trading → Run workflow**.

No CoinMarketCap key is required for the initial version; public Binance spot market data is used. No exchange account or trading API key is needed.

## Local run
Install dependencies with `pip install -r requirements.txt`, set the two environment variables, then run `python bot.py`.
