"""Seed alpha factor program for AlphaEvolve.

Only the code inside `# EVOLVE-BLOCK-START` ... `# EVOLVE-BLOCK-END` may change.
Everything outside is the frozen quant harness.

Contract:
- `closes`: list[list[float]] of shape (t + 1, n_assets), strictly up to day `t`
- `volumes`: list[list[float]] of shape (t + 1, n_assets), strictly up to day `t`
- `sectors`: list[int] of length n_assets
- Returns: list[float] of length n_assets (higher score = overweight vs index)
"""


def compute_factor(closes, volumes, sectors):
    """Score every asset using ONLY historical data up to the latest bar."""
    # EVOLVE-BLOCK-START
    # Naive gen0 baseline: raw 5-day price momentum.
    # Noisy, unscaled by volatility, exposed to sector swings and high turnover.
    n = len(closes[-1])
    if len(closes) < 6:
        return [0.0] * n
    return [closes[-1][i] / closes[-6][i] - 1.0 for i in range(n)]
    # EVOLVE-BLOCK-END


if __name__ == "__main__":
    from market_data import MARKET

    scores = compute_factor(
        MARKET["closes"][:150], MARKET["volumes"][:150], MARKET["sectors"]
    )
    print("Sample gen0 factor scores (first 6 stocks):", [round(x, 4) for x in scores[:6]])
