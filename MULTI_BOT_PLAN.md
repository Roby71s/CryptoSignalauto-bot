# Multi-bot paper simulation implementation plan

## Safety and preservation
- Paper simulation only: public Kraken market data, virtual ledgers, and Telegram reporting. No exchange credentials, private exchange endpoints, order placement, leverage, or short selling.
- Preserve the existing BOT 1 history in `data/state.json`.
- All work remains isolated on `multi-bot-paper-sim` until the checks are reviewed.

## Capital and separation
- Each bot has €100 of independent virtual starting capital: €300 total simulated capital.
- BOT 1 uses the existing `data/state.json` ledger; its current balance and closed BNB trade remain authoritative.
- BOT 2 and BOT 3 use `data/bot2_state.json` and `data/bot3_state.json`.
- Telegram operation IDs are bot-prefixed (BOT1-001, BOT2-001, BOT3-001); each ledger has its own numeric sequence.
- All Telegram posts are in English and explicitly marked SIMULATION ONLY.

## Strategy profiles
- BOT 1 — Conservative: EMA 9/21, EMA 50 trend, RSI 50–68, 1.10x volume filter, 40% allocation, 1.8% stop reference, 3.6% target reference, and 24-hour maximum holding period.
- BOT 2 — Momentum: experimental EMA 5/13, EMA 34 trend, RSI 52–72, 1.25x volume filter, 25% allocation, 1.5% stop reference, 3.0% target reference, and 12-hour maximum holding period.
- BOT 3 — Active Trader: experimental EMA 9/21, EMA 50 trend, RSI 48–65, 1.05x volume filter, 30% allocation, 2.0% stop reference, 4.0% target reference, and 18-hour maximum holding period.
- BOT 2 and BOT 3 are experimental paper profiles; their thresholds are not validated performance claims.

## Implemented on this branch
- `config/bots.json` defines the three profiles and €300 combined virtual starting capital.
- `bot.py` retains the BOT 1 accounting logic and accepts profile-specific strategy parameters and bot-prefixed Telegram IDs.
- `multi_bot_runner.py` scans the public markets and processes the three profiles sequentially, each with its own state file.
- The scheduled workflow is prepared to run the multi-bot runner and save all three ledgers. It checks out the triggering branch, so the existing `main` workflow remains unchanged until merge.
- `tests/test_multi_bot.py` checks profile separation, isolated ledgers, operation labels, line breaks, accounting, and absence of live-order endpoints.
- `.github/workflows/multi-bot-checks.yml` validates JSON, Python syntax, and unit tests.

## Remaining before activation
- Confirm the latest GitHub Actions validation run is successful.
- Review the branch diff and only then merge to `main` to replace the scheduled single-bot run.
- Do not run a manual workflow test against the public Telegram channel without first arranging a test destination, because it may publish messages.
