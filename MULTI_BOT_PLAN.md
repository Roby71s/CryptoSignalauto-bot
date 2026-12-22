# Multi-bot paper simulation implementation plan

## Safety and preservation
- This repository remains paper-simulation only. No exchange account credentials, private exchange endpoints, order placement, leverage, or short selling.
- Preserve the existing BOT 1 implementation and `data/state.json` trade history unchanged during the initial refactor.
- Work on the isolated branch `multi-bot-paper-sim`; do not change `main` until the new version passes checks.

## Proposed layout
- BOT 1 — Conservative: retain the current strategy and existing ledger.
- BOT 2 — Momentum: a separate, faster experimental signal profile.
- BOT 3 — Active Trader: a separate intermediate signal profile.
- Give each bot its own configuration and state file so open positions, trade IDs, balances, and daily summaries cannot collide.
- Prefix Telegram operation IDs with the bot label (for example, `BOT1-001`, `BOT2-001`, `BOT3-001`).
- Keep all Telegram posts in English and clearly label every message as a simulation.

## Before implementation
- Confirm the current BOT 1 ledger is preserved byte-for-byte.
- Decide whether BOT 2 and BOT 3 should each start with an independent virtual €100 balance or share a combined virtual balance. Do not silently assume either option.
- Add deterministic tests for entry/exit accounting, unique IDs, state isolation, and the guarantee that no real order endpoint is called.
- Run syntax and test checks before enabling the new workflow.
