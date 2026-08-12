# Optimization Foundry — Business Case

**Proposal:** stand up a productized practice around AlphaEvolve (Gemini Enterprise) targeting
combinatorial optimization in **retail** and **manufacturing**.

**The ask:** 2 engineers × 1 quarter + 3 design partners. Success = 2 backtests on customer data
showing ≥3% improvement on a P&L-linked metric, signed off by the customer's own finance/ops owner.

---

## 1. What exists today (evidence inventory)

Everything below is reproducible from this repo. Nothing here is a projection.

### The CVRP result (`tutorial2/`)

From a **5-line naive first-fit seed**, AlphaEvolve evolved a competitive vehicle-routing
metaheuristic in **6 candidate programs / ~4.5 minutes / 97,479 tokens**.

| Method | Total distance (5 instances) | Wall clock | vs OR-Tools |
|---|---:|---:|---:|
| Naive seed | 5264.4 | 0.77 ms | **+94.2%** |
| OR-Tools (Google's routing solver) | 2710.4 | 10,000 ms | baseline |
| **AlphaEvolve-evolved heuristic** | **2707.1** | **14.75 ms** | **−0.12%** |

Per instance — the evolved heuristic **wins 2, ties 2, loses 1**:

| Instance | N | Naive | OR-Tools | AlphaEvolve |
|---|---:|---:|---:|---:|
| vrp-01 | 10 | 917.5 | **601.7** | 608.9 |
| vrp-02 | 12 | 602.5 | 388.4 | 388.4 (tie) |
| vrp-03 | 15 | 1010.4 | 517.2 | **514.5** |
| vrp-04 | 20 | 1096.3 | 529.0 | 529.0 (tie) |
| vrp-05 | 25 | 1637.7 | 674.1 | **666.3** |

**What it actually discovered:** parameterized Clarke-Wright Savings with multi-start over 7 values
of λ, then intra-route 2-opt, then an inter-route local search loop of relocate → 2-opt* → swap.
That is a textbook-quality metaheuristic — roughly what a good OR engineer produces in 2–4 weeks.

### The subset-sum result (`tutorial1/`)

Seed score **0.2767 → 0.9767**. The very first candidate discovered an exact dynamic-programming
solution. 6 candidates, 88,486 tokens.

### Honest caveats — state these before anyone else finds them

1. **The OR-Tools comparison is against a configured 2s/instance budget**, not its time-to-converge
   (`baseline_ortools.py:16`). On instances this small OR-Tools converges far faster than 2s. The
   defensible claim is *"near-solver quality at sub-solver latency,"* **not** "678× faster."
2. **Instances are tiny** (N = 10–25). Real grocery last-mile is N = 200–2000. The evolved heuristic
   is O(n²)–O(n³); it will not run in 6 ms at N = 1000. Scale is unproven.
3. **Nothing new was invented.** Clarke-Wright is from 1964. The result is *labor compression*, not
   novel mathematics. Sell the former; the latter will not survive scrutiny.
4. **No held-out test set.** The same 5 instances drive evolution and scoring — textbook overfitting
   exposure. Fixing this is item #1 on the roadmap.
5. **6 candidates is a demo budget**, not a search. Production runs are 10²–10⁴ candidates.
6. The Singapore live-map figures in `tutorial2/README.md` (181 km → 110.8 km → 108.5 km) come from
   an interactive session, not a checked-in artifact. Re-run before quoting.

---

## 2. The reframe — what the business actually is

The naive pitch ("AI beats OR-Tools") is wrong and will get shot down: OR-Tools is free, mature, and
better on classic CVRP. **Nobody pays to re-solve a textbook problem.**

The money is where **the objective function is idiosyncratic and keeps changing**:

> Every large retailer and manufacturer runs optimization problems whose constraints are unique to
> them — and therefore has no off-the-shelf solver. Today the only options are (a) live with a
> spreadsheet heuristic, or (b) hire an OR consultancy for $150–400k and 3–6 months, producing a
> one-shot artifact that rots the moment a constraint changes.
>
> AlphaEvolve changes the unit of work: **you write down what "good" means, and the algorithm gets
> written for you — in minutes, repeatedly, for pennies.**

### The product is the evaluator, not the algorithm

The 200-line evolved heuristic is disposable. The durable asset is `tutorial2/evaluator.py` — 77
lines that encode *what good means for this business*. That is:

- **Reusable** — re-run it when tariffs, union rules, or the fleet change. Consultants can't be re-run.
- **Compounding** — each domain evaluator (markdown, slotting, changeover, nesting) is IP we own and
  redeploy across every account in that vertical.
- **Auditable** — a deterministic scoring function is something a CFO can actually sign off on.

**Strategic line for the deck:** *We don't sell algorithms. We sell the ability to regenerate your
algorithms on demand.*

### The data-residency wedge (underrated, close it with this)

AlphaEvolve's architecture is: candidate **code** goes out, **scores** come back. The evaluator runs
inside the customer's environment on the customer's data. **Their data never reaches the model.**
For retail and manufacturing accounts that have banned LLM access to operational data, this is often
the difference between a deal and a policy review. It's a structural property, not a promise —
demonstrable from this repo's own architecture (`run_cloud.py` acquire → local `evaluator.py` → submit).

---

## 3. Use cases, ranked

Scored on: **evaluator quality** (can we measure "good" exactly?) × **value density** ($ per 1%) ×
**solver gap** (is there an incumbent that already wins?).

### Tier 1 — beachheads (start here)

| # | Use case | Sector | Evaluator | Why it wins |
|---|---|---|---|---|
| 1 | **Cutting stock / nesting** (steel, glass, textile, PCB panelization) | Mfg | Exact — measure scrap to the gram | Unambiguous objective, instantly monetizable. 1% yield on $500M raw material = **$5M/yr**. Incumbent nesting software plateaued a decade ago. |
| 2 | **Warehouse slotting & pick-path** | Retail | Replay historical order lines | Direct labor hours. Every retailer has the data already. 10% picker-distance cut ≈ 6–8% DC labor. |
| 3 | **Sequence-dependent changeover scheduling** | Mfg | Discrete-event sim of the line | Changeover matrices are plant-specific → no off-the-shelf answer. 1 OEE point on a $200M line ≈ **$2M/yr**. |
| 4 | **Markdown / clearance optimization** | Retail | Backtest on historical sell-through | 1–3 pts of gross margin on markdown-eligible inventory. Objective is pure P&L. |

### Tier 2 — strong, more integration work

| Use case | Sector | Note |
|---|---|---|
| Store labor scheduling under fair-workweek rules | Retail | Rules differ per state/country and change yearly — perfect re-run economics |
| Ship-from-store order sourcing | Retail | Multi-objective (shipping cost vs split rate vs markdown risk) → use Pareto sampling |
| Pallet / container load planning | Both | Same clean-objective property as nesting |
| Mixed-model assembly sequencing (car sequencing) | Mfg | Notoriously idiosyncratic per plant |
| Replenishment & safety-stock policy | Retail | Evaluator = inventory simulator |
| Preventive-maintenance window clustering | Mfg | Minimize aggregate downtime |

### Tier 3 — deprioritize

**Classic last-mile CVRP.** Ironically, the demo's own problem. OR-Tools and commercial TMS already
win here. Use it as the *demo*, not as the *product* — unless the customer's constraints are exotic
(cold chain + driver skills + curbside slots + time windows).

---

## 4. How to quantify impact (the method)

### 4.1 Always walk the full chain

Engineers stop at step 1. Managers fund step 4.

```
algorithm metric → operational metric → financial metric → P&L line → cash
```

Worked, for the CVRP demo:

```
score 0.3833 → 0.5378          (means nothing to anyone)
  → total distance −48.6% vs seed / −0.12% vs OR-Tools
  → km driven per week
  → × fully-loaded cost/km (fuel + driver + vehicle + maintenance)
  → logistics cost line
  → EBIT
```

### 4.2 The value formula — and show every term

```
Annual value = Addressable spend
             × Improvement %        ← from YOUR backtest, not a vendor benchmark
             × Realization factor   ← 0.3–0.6. Modeled gains never fully land.
             × Adoption %           ← how much of the network actually switches in year 1
```

The **realization factor** is the single highest-trust move in the whole deck. Every experienced
manager knows a 5% modeled routing gain becomes ~2% in reality (drivers deviate, plans get
re-cut mid-day, exceptions happen). Putting a 0.4 in your own model, unprompted, signals you've
shipped optimization before. Omitting it signals you haven't.

**Worked example — DC slotting for a mid-size grocer:**

| Term | Value | Source |
|---|---|---|
| Addressable: annual DC picking labor | $40M | Customer's cost center |
| Improvement: picker travel distance | −12% | Backtest on 90 days of order lines |
| Travel → labor conversion | ×0.55 | Travel is ~55% of pick time (time-and-motion study) |
| Realization factor | ×0.45 | Congestion, replen conflicts, training lag |
| Adoption: DCs live in year 1 | 3 of 8 | Rollout plan |
| **Year-1 value** | **$1.34M** | |
| Run-rate at full adoption | $3.56M | |

Then present **conservative / base / upside**, and *lead with conservative*. If conservative clears
the bar, you never have to defend the upside.

### 4.3 The credibility ladder — know your rung, name it out loud

| Rung | Evidence | Where we are |
|---|---|---|
| L0 | Anecdote / vendor claim | |
| L1 | Toy benchmark, synthetic data | ← **this repo, today** |
| L2 | Customer's real historical data, offline replay | ← **the quarter's goal** |
| L3 | Shadow mode in prod (recommends, doesn't act) | |
| L4 | A/B or staggered rollout with holdout | |
| L5 | Full rollout, sustained measurement | |

Rule: **never claim a rung above the one you're on.** Saying *"we're at L1; L2 costs 6 weeks and one
customer's data extract"* buys more trust than any number on the slide. Claiming L4 value from L1
evidence is how these projects get killed in month 5.

### 4.4 Cost side — invert the manager's mental model

They will assume the LLM is the expensive part. It isn't, and saying so is memorable:

| Item | Actual |
|---|---|
| Tokens for the full CVRP evolution | 10,533 in + 86,946 out = **97,479** |
| Even at a 1000× larger search (6,000 candidates) | ~$30–250 of tokens |
| **Engineering the evaluator** | **1 engineer × 2–4 weeks** ← the real cost |
| Data plumbing / access | Usually the long pole |

> "Compute is a rounding error. The cost is writing down what 'good' means — and that artifact is
> reusable forever, which is exactly what you don't get from a consulting engagement."

### 4.5 What a rigorous measurement plan looks like

- **Holdout by unit, not by time** — 3 DCs on, 3 matched DCs off. Time-based comparisons get
  destroyed by seasonality, and retail/manufacturing are brutally seasonal.
- **Pre-register the metric and the window** with the customer's finance owner *before* the run.
- **Report the counterfactual, not the delta** — "what would we have spent under the old policy on
  exactly these orders," computed by replaying the old heuristic on the same inputs.
- **Instrument override rate.** If planners override 40% of the output, your realized value is 60%
  of modeled *at best*, and you have an adoption problem, not an algorithm problem.

---

## 5. Risks and mitigations

| Risk | Severity | Mitigation |
|---|---|---|
| **Reward hacking** — the heuristic games the evaluator instead of the business | High | Hard feasibility gate (`evaluator.py` already returns −10000 on infeasible); adversarial instance generator; a second, independently-written scorer for the champion only |
| **Overfitting** to the training instances | High | Train/test split of instances; report *test-set* score exclusively; this repo does not do this yet |
| **Doesn't scale** to production instance sizes | High | Add runtime as a second metric and use Pareto sampling; validate at customer scale before any claim |
| **Private-preview API risk** — schema drift or cancellation | Medium | Keep the API surface behind a thin adapter (`run_cloud.py` is already the only coupling point); the evaluator library is provider-independent and is the real asset |
| **Unsafe code reaching production** | Medium | Sandboxed execution; the feasibility checker ships as a runtime guard, not just a scorer; human review before champion promotion |
| **Non-determinism** — different runs, different champions | Medium | Version and pin the champion; treat evolution as a build step producing an artifact, not a live service |
| **Customer data exposure** | Low | Structural: evaluator runs customer-side, only code out / scores back. Lead with this |
| **"We already have OR-Tools/Gurobi"** | Medium | Correct — and we don't compete there. Position on problems with no off-the-shelf model, and on re-run economics |

---

## 6. Staged plan with kill criteria

Publishing your own kill criteria is the strongest credibility move available to you.

**Phase 0 — harden (3 weeks, 1 eng)**
Train/test instance split; scale to N = 200–1000; multi-metric Pareto (quality × runtime); adversarial
instance generator; cost telemetry per run.
*Kill if:* the evolved heuristic can't stay within 5% of OR-Tools at N = 500.

**Phase 1 — one real backtest (6 weeks, 2 eng, 1 design partner)**
Pick one Tier-1 use case. Build the evaluator on the customer's historical data. L1 → **L2**.
*Kill if:* backtest shows <3% improvement on the customer's own data against their current policy.

**Phase 2 — repeatability (6 weeks, 2 eng, 2 more partners)**
Second and third evaluator, different verticals. Measure **evaluator build time** — this is the unit
economic that determines whether a business exists.
*Kill if:* evaluator #3 takes as long as evaluator #1. No learning curve → no business, just consulting.

**Phase 3 — productize**
Evaluator SDK + template library + harness. Hand to field teams.

**Go/no-go for a real business:** 3 evaluators built, median build time trending **below 3 weeks**,
2 customer-verified L2 results ≥3%.

---

## 7. The 7-minute demo script

1. **The seed.** `tutorial2/initial_program.py` — 5 lines, first-fit. *"This is the heuristic in your
   planner's spreadsheet."*
2. **The champion.** `run_results.json → bestBlock` — ~200 lines. Clarke-Wright + multi-start +
   2-opt + relocate + 2-opt* + swap. *"No human wrote this. Four and a half minutes, 97k tokens."*
3. **The bar chart** (Dashboard tab). 5264 → 2710 → 2707. *"Matches Google's own solver, and beats it
   on 2 of 5."*
4. **The Singapore map** (Live Map tab). Drop stops on real roads, hit Solve. This is the slide people
   remember — make it their city if you can.
5. **The evaluator.** 77 lines of `evaluator.py`. *"This is the entire IP. This is what we sell, and
   it's the part that's reusable."*
6. **The caveats.** Say them yourself, in one breath: toy instances, no held-out set, OR-Tools on a
   fixed budget. *"Here's what it would cost to close each one."*
7. **The ask.** 2 engineers, 1 quarter, 3 design partners, kill criteria above.

Step 6 is not optional. A manager who finds the caveat themselves discounts everything else you said.

---

## Appendix A — reproduce every number

```bash
uv sync
cd tutorial2
uv run python cvrp.py                      # instances + nearest-neighbour references
uv run pytest                              # 8 tests
uv run python -c "import json,vizdata; print(json.dumps(vizdata.build_data()['summary'],indent=2))"
uv run python server.py                    # RouteLab → http://127.0.0.1:8000
```

Telemetry pulled from `run_results.json`:

| | tutorial1 (subset-sum) | tutorial2 (CVRP) |
|---|---:|---:|
| Model | gemini-3.5-flash | gemini-3.5-flash |
| Candidates evaluated | 6 | 6 |
| Input tokens | 11,557 | 10,533 |
| Output tokens | 76,929 | 86,946 |
| Wall clock to best | 243 s | 265 s |
| Seed score | 0.2767 | 0.3833 |
| Best score | 0.9767 | 0.5378 |

## Appendix B — repo gaps to close before selling

1. No train/test instance split (`cvrp.py:_gen` produces one pool)
2. No held-out validation set
3. Max instance size N = 25
4. Single scalar metric; `paretoSamplingProbability` pinned to 0.0
5. `MAX_PROGRAMS = 6` — demo budget
6. OR-Tools baseline fixed at 2s/instance rather than time-to-quality-parity
7. No real customer data anywhere
8. Evaluator library = 2 problems
