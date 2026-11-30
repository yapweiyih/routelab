# Quant Factor Lab — Google Office Onsite Build Demo

A runnable, IP-safe **Autonomous Alpha-Factor Discovery** demo designed for a
half-day Google Office onsite session with an index-enhanced quantitative hedge fund.

## What is inside

- `market_data.py` — Deterministic synthetic 30-stock, 5-sector universe (260 days, split into In-Sample, OOS Split 1, and OOS Split 2). No proprietary market data required.
- `initial_program.py` — Naive 5-day raw momentum seed wrapped in `# EVOLVE-BLOCK-START` / `# EVOLVE-BLOCK-END`.
- `evaluator.py` — Honest local backtest judge measuring Out-of-Sample IC, Net Sharpe (after 10 bps transaction costs), Factor Persistence across time splits, and Daily Turnover. Returns the exact AlphaEvolve API evaluation payload.
- `evolve_demo.py` — Offline simulation of the AlphaEvolve loop (`gen0` -> `gen3`), writing verified metrics to `demo_results.json`.
- `test_quant_factor_lab.py` — Automated pytest suite verifying schema, no-lookahead slicing, invalid-candidate penalties, and score progression.
- `slides.html` — Interactive 4-slide presentation deck explaining the onsite mission, trust-boundary architecture, verified evolution metrics, and customer pre-work runbook.

## Quick start

```bash
cd quant_factor_lab
uv run python evolve_demo.py
uv run pytest
open slides.html
```

## Adapting live during the onsite

Replace `market_data.py` with the customer's anonymized CSV loader and tune the
metric weights in `evaluator.py` (`oos_sharpe`, `oos_ic`, `persistence`, `daily_turnover`).
The data and evaluator remain strictly inside the customer's boundary while
AlphaEvolve only sees candidate code inside `# EVOLVE-BLOCK` and numeric scores.
