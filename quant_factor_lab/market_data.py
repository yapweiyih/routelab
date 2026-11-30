"""Deterministic synthetic equity universe for the Alpha Factor Discovery demo.

No proprietary or private fund data is used. The generator produces 30 stocks
across 5 sectors over 260 trading days with:
- A shared market benchmark (for index-enhanced active return measurement)
- Sector shocks (rewarding sector-neutral factors)
- Varying stock volatility and 1-day noise (penalizing naive unscaled momentum)
- A slow-moving latent drift (genuine persistent alpha across time splits)
"""

import math
import random

N_ASSETS = 30
N_SECTORS = 5
N_DAYS = 320

# Split boundaries (strict chronological out-of-sample evaluation: 90d + 90d OOS)
IN_SAMPLE_END = 140
OOS_SPLIT1_END = 230
OOS_SPLIT2_END = N_DAYS


def generate_market(seed=42):
    """Return deterministic daily bars and sector metadata."""
    rng = random.Random(seed)
    sectors = [i % N_SECTORS for i in range(N_ASSETS)]
    base_vols = [0.008 + 0.020 * (i / (N_ASSETS - 1)) for i in range(N_ASSETS)]
    rng.shuffle(base_vols)

    # Slow-moving latent alpha state (AR(1), high persistence across splits)
    latent = [rng.gauss(0.0, 0.0018) for _ in range(N_ASSETS)]
    prev_shock = [0.0 for _ in range(N_ASSETS)]

    closes = [[100.0 for _ in range(N_ASSETS)]]
    volumes = [[1_000_000.0 for _ in range(N_ASSETS)]]
    returns = [[0.0 for _ in range(N_ASSETS)]]
    index_returns = [0.0]

    for _day in range(1, N_DAYS):
        r_mkt = rng.gauss(0.0003, 0.0085)
        r_sec = [rng.gauss(0.0, 0.0065) for _ in range(N_SECTORS)]

        day_ret = []
        day_close = []
        day_vol = []

        for i in range(N_ASSETS):
            # Persistent latent drift
            latent[i] = 0.965 * latent[i] + rng.gauss(0.0, 0.00045)

            # High-frequency idiosyncratic shock with 1-day partial reversal
            shock = rng.gauss(0.0, base_vols[i])
            reversal = -0.30 * prev_shock[i]
            prev_shock[i] = shock

            r_i = r_mkt + r_sec[sectors[i]] + latent[i] + reversal + shock
            r_i = max(-0.15, min(0.15, r_i))

            day_ret.append(r_i)
            day_close.append(closes[-1][i] * (1.0 + r_i))

            # Volume rises slightly with institutional trend conviction and noise
            conv = 1.0 + 90.0 * abs(latent[i]) + 8.0 * abs(shock)
            day_vol.append(1_000_000.0 * max(0.3, conv * math.exp(rng.gauss(0.0, 0.12))))

        closes.append(day_close)
        volumes.append(day_vol)
        returns.append(day_ret)
        index_returns.append(sum(day_ret) / N_ASSETS)

    return {
        "n_assets": N_ASSETS,
        "n_days": N_DAYS,
        "sectors": sectors,
        "closes": closes,
        "volumes": volumes,
        "returns": returns,
        "index_returns": index_returns,
    }


MARKET = generate_market()

if __name__ == "__main__":
    print(
        f"Generated synthetic universe: {MARKET['n_assets']} stocks, "
        f"{MARKET['n_days']} days, {N_SECTORS} sectors "
        f"(IS: 0-{IN_SAMPLE_END - 1}, OOS1: {IN_SAMPLE_END}-{OOS_SPLIT1_END - 1}, "
        f"OOS2: {OOS_SPLIT1_END}-{OOS_SPLIT2_END - 1})"
    )
