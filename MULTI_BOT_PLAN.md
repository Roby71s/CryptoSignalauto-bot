# Multi-bot paper simulation implementation plan

## Safety and preservation
- Paper simulation only: no exchange credentials, private exchange endpoints, order placement, leverage, or short selling.
- Preserve the existing BOT 1 implementation and `data/state.json` trade history unchanged.
- Work only on the isolated branch `multi-bot-paper-sim`; do not change `main` until implementation and tests pass.

## Capital and separation
- Each bot has €100 of independent virtual starting capital: €300 total simulated capital.
- BOT 1 uses the existing `data/state.json` ledger; its current balance and closed BNB trade remain authoritative.
- BOT 2 and BOT 3 use `data/bot2_state.json` and `data/bot3_state.json`.
- Operation IDs must be bot-prefixed (BOT1-001, BOT2-001, BOT3-001); each ledger has its own sequence.
- All Telegram posts remain in English and explicitly marked SIMULATION ONLY.

## Strategy profiles
- BOT 1 — Conservative: preserve the existing EMA 9/21, EMA 50 trend, RSI 50–68, 1.10x volume filter, 40% allocation, 1.8% stop reference, 3.6% target reference, and 24-hour maximum holding period.
- BOT 2 — Momentum: experimental EMA 5/13, EMA 34 trend, RSI 52–72, 1.25x volume filter, 25% allocation, 1.5% stop reference, 3.0% target reference, and 12-hour maximum holding period.
- BOT 3 — Active Trader: experimental EMA 9/21, EMA 50 trend, RSI 48–65, 1.05x volume filter, 30% allocation, 2.0% stop reference, 4.0% target reference, and 18-hour maximum holding period.
- BOT 2 and BOT 3 thresholds are test profiles, not validated performance claims.

## Current branch status
- Added `config/bots.json` and empty independent state templates for BOT 2 and BOT 3.
- The strategy runner has not yet been integrated; the existing `bot.py` still runs BOT 1 only.
- The scheduled workflow still checks out `main`; it must not be switched to this branch until code and tests are complete.

## Required next implementation and checks
- Refactor the runner to load all three profiles and process each bot sequentially with independent state.
- Keep the original BOT 1 accounting and ledger compatible.
- Add deterministic tests for entry/exit accounting, per-bot ID uniqueness, state isolation, and absence of real-order endpoints.
- Run JSON validation, Python syntax checks, and automated tests before considering deployment.
