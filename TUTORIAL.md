# AlphaEvolve on Gemini Enterprise — A Hands-On Tutorial

> Source of truth: [AlphaEvolve developer guide](https://docs.cloud.google.com/gemini/enterprise/docs/alphaevolve/developer-guide/overview).
> AlphaEvolve on Gemini Enterprise is a **private preview** at the time of writing, so exact
> field names and endpoints may drift. This tutorial follows the documented `v1alpha` API.

---

## 1. ELI5 — What is AlphaEvolve? 🧬

Imagine you want the **best-ever paper airplane**, but you don't know how to design one.

1. **Start with a plane** that flies *okay* (say, 3 feet).
2. **Ask a super-smart robot** (a Gemini AI) to suggest small changes: "fold the wings tighter."
3. **Actually throw each new plane** and *measure* how far it goes. This is the key — you don't
   *guess* which is better, you **test** it.
4. **Keep the winners, toss the losers.** Ask the robot to tweak the best planes again.
5. **Repeat thousands of times.** The planes get better and better — sometimes better than
   anything a human designed.

That loop — **suggest → test → keep the best → suggest again** — *is* AlphaEvolve. Except instead
of paper airplanes, it evolves **code**.

### The two magic ingredients

| Ingredient | Paper-airplane world | AlphaEvolve world |
|---|---|---|
| 🤖 **Idea machine** | The robot suggesting folds | Gemini rewriting your code |
| 🏆 **Honest judge** | A tape measure | Your **evaluator** that runs the code and scores it |

The judge is what keeps the AI honest: only changes that *actually score better* survive. That's
why AlphaEvolve finds things that **really work**, not things that just *sound* good.

### When to reach for it (and when not to)

✅ **Good fit:** algorithmic discovery, mathematical search, combinatorial optimization —
NP-hard / NP-complete problems where you have code that's *correct but slow/suboptimal*.

❌ **Not for:** basic code generation, linting, or code style. It's a search engine for better
algorithms, not a general coding assistant.

---

## 2. How the ELI5 maps to the platform 🗺️

| ELI5 idea | Platform concept |
|---|---|
| The starting plane | **`initial_program.py`** with an `EVOLVE-BLOCK` marking the part to change |
| "Only change the wings" | The **evolve block** — everything outside it is frozen |
| The robot's suggestions | Gemini models in **`generationSettings`** |
| The tape measure | Your **evaluator** — it returns numeric `scores` |
| "Throw it 1000 times" | **`runSettings.maxPrograms`** (the generation budget) |
| The whole competition | An **`AlphaEvolveExperiment`** |

The experiment lives inside a Discovery Engine hierarchy:

```
project → location → collection → engine (+ assistant) → session → AlphaEvolveExperiment
```

The control loop, once running, is:

```
acquirePrograms  →  you run + score them (evaluator)  →  submitProgramsEvaluations
      ▲                                                              │
      └──────────────────── repeat until budget spent ──────────────┘
```

AlphaEvolve **hill-climbs against your pre-calculated scores** and always **maximizes** every
metric (so for "lower is better" targets like latency, submit the *negated* value).

---

## 3. One-time setup ⚙️

You need a GCP project with billing, a Gemini Enterprise license, and the `gcloud` CLI.

### 3.0 Load your project config from `.env`

This repo ships a `.env` with the real values used below — source it once per shell so every
command picks them up:

```bash
# .env
#   GOOGLE_CLOUD_PROJECT=hello-world-418507
#   GECX_GCS_BUCKET=gs://2026-alphaevolve

set -a && source .env && set +a

PROJECT_ID="${GOOGLE_CLOUD_PROJECT}"     # hello-world-418507
GCS_BUCKET="${GECX_GCS_BUCKET}"          # gs://2026-alphaevolve (staging for source files/results)
gcloud config set project "${PROJECT_ID}"
```

### 3.1 Create a service account and grant it Discovery Engine access

```bash
SA_NAME="alpha-evolve-client"

# Create the service account
gcloud iam service-accounts create "${SA_NAME}" \
  --display-name="AlphaEvolve Client SA" \
  --project="${PROJECT_ID}"

SERVICE_ACCOUNT_EMAIL=$(gcloud iam service-accounts list \
  --filter="displayName:AlphaEvolve Client SA" \
  --format='value(email)' --project="${PROJECT_ID}")

# Let it call AlphaEvolve
gcloud projects add-iam-policy-binding "${PROJECT_ID}" \
  --member="serviceAccount:${SERVICE_ACCOUNT_EMAIL}" \
  --role="roles/discoveryengine.admin"

# Let YOU impersonate it (your email)
gcloud iam service-accounts add-iam-policy-binding "${SERVICE_ACCOUNT_EMAIL}" \
  --member="user:YOUR_EMAIL@example.com" \
  --role="roles/iam.serviceAccountTokenCreator"

# Turn on the API
gcloud services enable discoveryengine.googleapis.com
```

### 3.2 Create the engine + assistant (one time)

```bash
ENGINE_ID="alpha-evolve-experiment-engine"
BASE="https://discoveryengine.googleapis.com/v1alpha/projects/${PROJECT_ID}/locations/global/collections/default_collection/engines"

# Engine (async — takes a few minutes)
curl -X POST "${BASE}?engineId=${ENGINE_ID}" \
  -H "Content-Type: application/json" \
  -H "x-goog-user-project: ${PROJECT_ID}" \
  -H "Authorization: Bearer $(gcloud auth print-access-token)" \
  -d '{
    "display_name": "'"${ENGINE_ID}"'",
    "data_store_ids": [],
    "solution_type": "SOLUTION_TYPE_GENERATIVE_CHAT"
  }'

# Assistant (the id MUST be exactly "default_assistant")
curl -X POST "${BASE}/${ENGINE_ID}/assistants?assistantId=default_assistant" \
  -H "Content-Type: application/json" \
  -H "x-goog-user-project: ${PROJECT_ID}" \
  -H "Authorization: Bearer $(gcloud auth print-access-token)" \
  -d '{ "display_name": "default_assistant" }'
```

### 3.3 Get an access token (used by every call below)

```bash
TOKEN=$(gcloud auth print-access-token \
  --impersonate-service-account="${SERVICE_ACCOUNT_EMAIL}")
```

---

## 4. The simplest possible example 🚀

> ✅ **Verified reference implementation:** the payloads below are illustrative. For code that
> has actually been run end-to-end against the live API, see **`tutorial1/run_cloud.py`** (and the
> CVRP version in `tutorial2/run_cloud.py`). Five things that each return an unhelpful `400` until
> fixed — all handled in that code:
> 1. Resource paths must use the **project number**, not the project id.
> 2. The session id must be a **UUID** (`POST …/sessions?sessionId=<uuid>`); numeric auto-ids are rejected.
> 3. The config field is **`programLanguage`** (no `notes` field); a supported model is **`gemini-3.5-flash`**.
> 4. The **seed program must be uploaded with an initial `evaluation`** (≥1 score).
> 5. **`:submitProgramsEvaluations` accepts exactly ONE submission per call** — submit candidates one at a time.

Goal (a toy so you can *see* it work): evolve a heuristic that scores as high as possible on a
fixed test. We give AlphaEvolve a weak starting function and let it discover a better one.

### 4.1 The starting program — `initial_program.py`

The **only** part AlphaEvolve is allowed to change is between the `EVOLVE-BLOCK` markers.
Everything else is frozen boilerplate. For Python, the entry file **must** be named
`initial_program.py`.

```python
# initial_program.py

def solve(numbers):
    """Pick a subset of `numbers` whose sum is as close to 100 as possible
    without going over. Returns the chosen subset."""

    # EVOLVE-BLOCK-START
    # Naive starting heuristic: just take the first number.
    # AlphaEvolve will rewrite THIS block to do better.
    chosen = [numbers[0]]
    return chosen
    # EVOLVE-BLOCK-END


if __name__ == "__main__":
    # Frozen: the harness calls solve(); AlphaEvolve cannot touch this.
    demo = [18, 42, 7, 33, 55, 21, 12, 9]
    print(solve(demo))
```

> ⚠️ If the `EVOLVE-BLOCK-START` / `EVOLVE-BLOCK-END` tags are missing, the API rejects the file
> with `400 INVALID_ARGUMENT`. Keep the whole codebase well under ~4–5k lines.

Stage the starting program (and pick up results) in the GCS bucket from `.env`:

```bash
gsutil cp initial_program.py "${GCS_BUCKET}/demo/initial_program.py"
# gs://2026-alphaevolve/demo/initial_program.py
```

### 4.2 The evaluator (the "tape measure") 📏

The evaluator is **your** code. AlphaEvolve never trusts the LLM to grade itself — you compute a
deterministic score and submit it. A good evaluator returns **partial credit** so the AI gets a
*gradient* to climb, not just pass/fail.

```python
# evaluator.py  (runs on your worker, not inside AlphaEvolve)
import importlib.util

TARGET = 100
TESTS = [
    [18, 42, 7, 33, 55, 21, 12, 9],
    [5, 5, 5, 90, 3, 40],
    [60, 60, 41, 1, 2, 30],
]

def load_solve(program_path):
    spec = importlib.util.spec_from_file_location("candidate", program_path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.solve

def score_program(program_path):
    solve = load_solve(program_path)
    total_closeness = 0.0
    for numbers in TESTS:
        chosen = solve(list(numbers))
        s = sum(chosen)
        if s > TARGET:                     # broke the rule → heavy penalty
            return {"scores": {"scores": [{"metric": "closeness", "score": -100000}]}}
        # closer to 100 == higher score; perfect == 1.0 per test
        total_closeness += 1.0 - (TARGET - s) / TARGET
    avg = total_closeness / len(TESTS)     # in [0, 1]
    return {
        "scores": {"scores": [{"metric": "closeness", "score": avg}]},
        "insights": {"insights": [
            {"label": "verification", "text": f"avg closeness={avg:.3f} over {len(TESTS)} tests"}
        ]},
    }
```

Scoring rules worth memorizing:

- **Maximize everything.** For "lower is better" (latency, error), submit the **negated** value:
  `score = -latency_ms`.
- **Partial credit beats binary.** Return `0.8` for "4 of 5 tests", not `None`. Returning `None`
  makes AlphaEvolve **ignore the program entirely**.
- **Punish cheating/invalid output** with a large negative (`-10000` / `-100000`).

### 4.3 Create the experiment

```bash
SESSION="default_session"   # create/get a session under the engine first if needed
PARENT="https://discoveryengine.googleapis.com/v1alpha/projects/${PROJECT_ID}/locations/global/collections/default_collection/engines/${ENGINE_ID}/sessions/${SESSION}"

curl -X POST "${PARENT}/alphaEvolveExperiments" \
  -H "Content-Type: application/json" \
  -H "x-goog-user-project: ${PROJECT_ID}" \
  -H "Authorization: Bearer ${TOKEN}" \
  -d '{
    "config": {
      "title": "Subset-sum closeness demo",
      "problemDescription": "Rewrite solve() to choose a subset summing as close to 100 as possible without exceeding it.",
      "programmingLanguage": "python",
      "notes": "First AlphaEvolve smoke test.",
      "runSettings": {
        "maxPrograms": 50,
        "concurrency": 4,
        "maxDuration": "3600s",
        "idleTimeout": "600s"
      },
      "generationSettings": {
        "context": "solve() must never return a subset whose sum exceeds 100.",
        "includeFullProgramInPrompt": true,
        "models": [ { "name": "gemini-3.5-flash", "weight": 1.0 } ]
      },
      "evolutionSettings": {
        "parentSamplingConfig": {
          "paretoSamplingConfig": { "paretoSamplingProbability": 0.0 }
        }
      }
    }
  }'
```

> `paretoSamplingProbability` must be `0.0` when you use a **single** scalar metric (like our
> `closeness`). Use multiple metrics + a non-zero value only when you want Pareto trade-offs.

The response contains the experiment `name` (…​/alphaEvolveExperiments/EXPERIMENT_ID) in state
`CREATED`.

### 4.4 Start it

```bash
EXP="${PARENT}/alphaEvolveExperiments/EXPERIMENT_ID"

curl -X POST "${EXP}:start" \
  -H "Content-Type: application/json" \
  -H "x-goog-user-project: ${PROJECT_ID}" \
  -H "Authorization: Bearer ${TOKEN}" \
  -d '{ "desiredProgramsCount": 1 }'
```

State goes `CREATED → RUNNING` and you get a long-running operation back.

### 4.5 The worker loop — where the evolution actually happens 🔁

AlphaEvolve generates candidate programs; **you** pull them, run your evaluator, and push scores
back. Repeat until the budget is spent.

```python
# worker.py — pseudocode of the acquire → evaluate → submit loop
import time, requests
from evaluator import score_program

EXP = ".../alphaEvolveExperiments/EXPERIMENT_ID"
HEAD = {"Authorization": f"Bearer {TOKEN}", "x-goog-user-project": PROJECT_ID}

while True:
    # 1. Ask AlphaEvolve for fresh candidate programs (locked to us)
    r = requests.post(f"{EXP}:acquirePrograms", headers=HEAD, json={})
    if r.status_code == 204:          # queue empty → wait and retry
        time.sleep(5); continue

    submissions = []
    for prog in r.json().get("programs", []):
        path = write_candidate_to_disk(prog["content"])   # save its initial_program.py
        evaluation = score_program(path)                  # <-- your tape measure
        submissions.append({
            "lockToken": prog["lockToken"],               # must match what we acquired
            "program": prog["name"],
            "evaluation": evaluation,
        })

    # 2. Send the scores back; AlphaEvolve keeps the winners & mutates them
    requests.post(f"{EXP}:submitProgramsEvaluations", headers=HEAD,
                  json={"evaluationSubmissions": submissions})
```

### 4.6 See the winners 🏆

Using the bundled `ae` CLI:

```bash
ae program list  EXPERIMENT_NICKNAME --state=COMPLETED --order_by="closeness desc"
ae results best  EXPERIMENT_NICKNAME --top 5
```

You'll watch the top `closeness` score climb from the naive `[first number]` baseline toward `1.0`
as Gemini discovers a real subset-sum heuristic — **that** is AlphaEvolve working.

---

## 5. Mental model recap 🧠

```
        ┌──────────── AlphaEvolve (Gemini) ────────────┐
        │  reads initial_program.py's EVOLVE-BLOCK       │
        │  proposes many rewritten candidates            │
        └───────────────────┬────────────────────────────┘
                            │ acquirePrograms
                            ▼
        ┌──────────── YOUR evaluator ───────────────────┐
        │  run each candidate → compute numeric score    │
        └───────────────────┬────────────────────────────┘
                            │ submitProgramsEvaluations
                            ▼
        AlphaEvolve keeps the best, mutates them, repeats
        (maxPrograms times) → returns the champion program
```

Three things make or break a run:

1. **Scope the evolve block tightly** — freeze everything that must stay correct.
2. **Write a gradient-friendly evaluator** — partial credit, negate minimization targets, punish
   invalid output hard.
3. **Set an honest budget** — `maxPrograms` / `maxDuration` control how long it "keeps throwing
   planes."

---

## 5b. The open-source alternative: OpenEvolve 🧪

Everything above is the **hosted** flavour. There is also an open-source implementation of the same
idea — [OpenEvolve](https://github.com/algorithmicsuperintelligence/openevolve) (`pip install
openevolve`) — and `tutorial2/` runs **both** on the identical problem so you can see the
difference. Same seed program, same evaluator, same brief; only the engine changes.

The mental model transfers one-for-one, but who drives the loop flips:

| | AlphaEvolve (hosted) | OpenEvolve (library) |
|---|---|---|
| The loop | **you** poll `acquirePrograms`, score, `submitProgramsEvaluations` | **it** calls your `evaluate(program_path)` |
| Where it runs | Google Cloud, via `discoveryengine` | your machine |
| LLM | Gemini models chosen in `generationSettings` | any OpenAI-compatible endpoint (Gemini, OpenAI, Ollama, vLLM…) |
| Auth | `gcloud auth application-default login` + IAM | one API key |
| Population | parent sampling / Pareto config | **MAP-Elites** grid over feature dimensions, split across **islands** that migrate their best periodically |
| Failure feedback | the score you submit | the score **plus artifacts** — stderr, rejection reasons — pasted into the next prompt as "Previous Execution Feedback" |
| Reproducibility | — | `random_seed: 42` throughout |

Two things carry over unchanged and are worth noticing:

1. **The same `# EVOLVE-BLOCK-START` / `# EVOLVE-BLOCK-END` markers.** Both engines only rewrite
   what is between them, so one `initial_program.py` seeds both.
2. **The evaluator is still the whole game.** OpenEvolve's contract is a module-level
   `evaluate(program_path)` returning a metrics dict (higher = better) — the same "tape measure,
   never let the LLM grade itself" discipline from §4.2.

One thing that does *not* carry over: with AlphaEvolve you can submit a huge negative score to
reject a candidate. OpenEvolve **bins** metric values into its MAP-Elites grid, so one `-100000`
collapses every other program into a single bin. Clamp failures to `0.0` and put the reason in an
artifact instead — which is strictly better anyway, because the next prompt then says
*"infeasible on vrp-03: customers not served exactly once"* rather than just showing a bad number.

See [`tutorial2/README.md`](tutorial2/README.md) for the runnable version
(`uv run python -u run_openevolve.py`).

---

## 6. Where to go next 📚

- OpenEvolve (open-source): <https://github.com/algorithmicsuperintelligence/openevolve>
- Overview: <https://docs.cloud.google.com/gemini/enterprise/docs/alphaevolve/developer-guide/overview>
- Get started (setup/IAM): `.../developer-guide/get-started`
- Evaluator patterns & scoring: `.../developer-guide/evaluator-implementation-patterns`
- API reference (all fields/endpoints): `.../reference-guide/api-reference`
