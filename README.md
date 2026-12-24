# Adaptive Payment Routing System

A simulation-based portfolio project that explores how to intelligently route payments to different gateways.

The finished system aims to choose a payment gateway based on signals such as success probability, transaction cost, latency and changing gateway performance, combining machine learning with multi-armed bandit techniques. Everything runs on **simulated gateways** - no real money and no payment credentials.

## Current stage

- **Phase 1 - Initial setup (completed)**
- **Phase 2 - Simulator completion (completed)**
- **Phase 3 - Baseline routers and fair evaluation (completed)**
- **Phase 4 - ML success predictor (completed)**
- **Phase 5 - Thompson Sampling (completed)**

The next planned work is CUSUM detection.

## What is implemented

- **Gateway model** - each gateway has an ID, name, success rate, latency, fee, supported payment methods and a transaction amount range, with input validation.
- **Simulated clock** - time is advanced manually; nothing uses wall-clock time.
- **Payment simulation** - eligibility checks, randomized success/failure, latency sampling and transaction fees.
- **Pending UPI payments** - a UPI payment can stay `PENDING` and resolve later in simulated time.
- **Unknown outcomes** - a payment that times out becomes `UNKNOWN` and is verified later.
- **Customer failures** - insufficient funds and wrong UPI PIN, independent of the gateway.
- **Dynamic gateway performance** - per-method success rates, degradation, recovery and outages (`GATEWAY_ERROR` or `TIMEOUT`).
- **Time-based schedule** - performance changes and outages applied automatically as the clock advances.
- **Fresh worlds** - `build_world(seed)` creates fully isolated, reproducible simulation runs with per-gateway seeds and context effects enabled by default.
- **Baseline routers** - random, round-robin and static rules behind one `Router` interface.
- **Fair evaluation** - deterministic payment stream, two scenarios, metrics, and a benchmark that gives every router its own fresh world.
- **Context effects** - bank, hour and amount multipliers on a gateway's success probability, enabled by default in `build_world` (pass `context_effects=None` to disable).
- **ML success predictor** - context-aware features (gateway, method, bank, hour bucket, amount band, crossed terms), two candidate models compared by validation log-loss, and calibration measured.
- **ML-only router** - picks the gateway with the highest predicted success probability; it never learns.
- **Thompson Sampling routers** - `bandit_only` uses a flat prior and `ml_bandit` uses the ML estimate as a per-payment prior with a live per-gateway correction; both learn only from final controllable outcomes and discount old evidence.
- **Bandit tooling** - optional decision and outcome logging, adaptation tests, a multi-seed six-router benchmark and a validation-seed tuning grid.
- **Demo and benchmarks** - `app/main.py` shows the simulator; `app/benchmark_baselines.py`, `app/benchmark_ml.py` and `app/benchmark_bandit.py` produce the results tables; `app/tune_bandit.py` prints the tuning grid.

## Planned (not implemented yet)

CUSUM change detection, retry rules with idempotency, the FastAPI backend, SQLite storage and the Streamlit dashboard.

## Project structure

```text
adaptive-payment-routing/
├── app/
│   ├── __init__.py
│   ├── benchmark_baselines.py      # one-command baseline benchmark
│   ├── benchmark_ml.py             # ML vs baselines benchmark
│   ├── main.py                     # simulator demo (not a router)
│   ├── evaluation/
│   │   ├── __init__.py
│   │   ├── evaluator.py            # fair evaluation loop
│   │   ├── metrics.py              # success, cost, latency, failures
│   │   ├── payments.py             # deterministic payment stream
│   │   ├── report.py               # text tables
│   │   └── scenarios.py            # stable and disruption scenarios
│   ├── gateways/
│   │   ├── __init__.py
│   │   ├── failure_reasons.py       # failure labels, categories, helper
│   │   ├── gateway.py              # Gateway model + method normalization
│   │   ├── payment_status.py       # PENDING / SUCCESS / FAILED / UNKNOWN
│   │   ├── performance.py          # runtime performance, outages
│   │   └── simulator.py            # payment processing
│   ├── ml/
│   │   ├── __init__.py
│   │   ├── dataset.py              # history collection and split
│   │   ├── evaluate.py             # metrics, calibration, importances
│   │   ├── features.py             # 102-column feature builder
│   │   ├── predictor.py            # SuccessPredictor interface
│   │   └── train.py                # candidate models + training
│   ├── routing/
│   │   ├── __init__.py
│   │   ├── base.py                # Router interface
│   │   ├── ml_router.py           # ML-only router
│   │   ├── payment.py             # frozen Payment request
│   │   ├── random_router.py
│   │   ├── registry.py            # BASELINE_ROUTERS factories
│   │   ├── round_robin_router.py
│   │   └── static_router.py
│   └── simulation/
│       ├── __init__.py
│       ├── clock.py                # SimulatedClock
│       ├── context.py              # hour, buckets, bands, effects
│       ├── runner.py               # tick loop helpers
│       ├── schedule.py             # time-based performance events
│       ├── seeds.py                # stable seed derivation
│       └── world.py                # World + build_world
├── config/
│   ├── __init__.py
│   ├── context_config.py           # banks, day length, bands, effect rules
│   ├── gateway_config.py           # GATEWAY_SPECS and shared objects
│   └── simulation_config.py        # seed and simulation settings
├── data/                           # placeholder for generated data
├── docs/
│   └── decision_log.md
├── tests/                          # 32 test modules (unittest)
├── .gitignore
├── README.md
└── requirements.txt                # pinned dependencies (scikit-learn)
```

## The five simulated gateways

All values are illustrative and simulated - not real payment-provider statistics.

| ID | Name | Success rate | Latency | Fee (INR) | Methods | Amount range (INR) |
|---|---|---|---|---|---|---|
| GW_A | Gateway A | 0.95 | 500 ms | 2.00 | UPI, Cards, Net Banking | 10 - 100000 |
| GW_B | Gateway B | 0.90 | 300 ms | 2.50 | UPI, Cards | 1 - 200000 |
| GW_C | Gateway C | 0.85 | 700 ms | 1.50 | Cards, Net Banking | 100 - 500000 |
| GW_D | Gateway D | 0.92 | 450 ms | 2.20 | UPI, Net Banking | 10 - 100000 |
| GW_E | Gateway E | 0.88 | 250 ms | 1.80 | UPI, Cards | 50 - 300000 |

## How the simulation works

- **Simulated clock** - `SimulatedClock` starts at a fixed datetime. `advance()` moves it forward by seconds, minutes or hours; `reset()` returns to the start.
- **Runtime performance** - `GatewayPerformance` tracks a gateway's *current* success rate and latency separately from its original configuration. It supports per-method rates, `degrade()`, `recover()`, outages and a full `reset()`.
- **Outages** - `set_outage("GATEWAY_ERROR")` fails payments fast; `set_outage("TIMEOUT")` produces slow, unknown outcomes whose hidden result is a failure.
- **Decision order** - after the six fixed draws: customer failure, then `GATEWAY_ERROR` outage, then timeout (`UNKNOWN`), then the gateway outcome, then pending. A customer failure is always a confirmed `FAILED`/`CUSTOMER` result.
- **Schedule** - `PerformanceSchedule` holds timestamped events (`degrade`, `recover`, `set_success_rate`, `start_outage`, `end_outage`), including gradual degradation, and applies them exactly once in time order.
- **Worlds** - `build_world(seed)` creates new gateways, performances, simulators, clock and schedule, with context effects enabled by default. `build_world(seed, context_effects=None)` disables them; `GatewaySimulator` itself still defaults to no effects. `World.advance()` moves time, applies events and resolves due payments; `World.reset()` rewinds everything.

### Statuses

| Status | Meaning |
|---|---|
| `PENDING` | UPI payment accepted; the outcome is not known yet and resolves later. |
| `SUCCESS` | The payment completed. The gateway fee is charged. |
| `FAILED` | The payment failed with a known reason. |
| `UNKNOWN` | The gateway timed out; the customer may or may not have been charged. Resolves later to `SUCCESS` or `FAILED`. |

### Failure reasons and categories

| Reason | Category | Meaning |
|---|---|---|
| `INSUFFICIENT_FUNDS` | `CUSTOMER` | Simulated customer failure (default probability 3%). |
| `WRONG_UPI_PIN` | `CUSTOMER` | Simulated UPI-only customer failure (default probability 2%). |
| `GATEWAY_ERROR` | `GATEWAY` | Gateway decline, or a `GATEWAY_ERROR` outage. |
| `TIMEOUT` | `UNKNOWN_OUTCOME` | Latency passed the timeout threshold, or a `TIMEOUT` outage. |
| `INELIGIBLE` | `INELIGIBLE` | Method or amount not supported; rejected before sending. |

`failure_category(reason)` returns the category, or `None` when there is no failure reason.

### Pending and UNKNOWN resolution

`PENDING` and `UNKNOWN` payments are stored privately with a `transaction_id` and a `resolves_at` time. `check_payment_status(id)` and `resolve_due_payments()` reveal the final status once the clock passes that time - exactly once, never twice.

## Routers and fair evaluation

A router only **selects** a gateway; the benchmark sends the payment to that gateway's simulator. Routers receive `Gateway` objects only - never simulators, live performance or outage state.

| Router | `name` | How it chooses |
|---|---|---|
| Random | `random` | Uniformly at random among eligible gateways (seeded). |
| Round-robin | `round_robin` | The next eligible gateway after the last one chosen, in gateway order, wrapping around. |
| Static rules | `static_rules` | Highest configured success rate, then lower fee, then gateway order. It never learns. |

Fairness rules:

- Every router runs in its **own fresh world**, on the same payments, under the same scenario, with the same 2-second tick.
- The router seed comes from `derive_seed(seed, "router")`.
- A 120-second drain after the last payment finishes pending and timeout payments, so each payment is counted once with its final outcome.
- No retries yet: each payment is sent exactly once.

Two success rates are reported:

- **`success_rate`** = successes / routed payments.
- **`controllable_success_rate`** = successes / (routed - customer failures), because a router cannot influence customer-side failures.

## Context and ML predictor

Context effects are **enabled by default** in `build_world`; pass `context_effects=None` to disable them. `GatewaySimulator` itself still defaults to `None` (no effects). When enabled, a gateway's success probability is multiplied by every matching rule (clamped to 0-1); the six random draws never change. The simulator demo (`app/main.py`) disables context effects so it stays focused on outages and degradation.

| Gateway | Condition | Multiplier |
|---|---|---|
| GW_A | bank HDFC | 0.82 |
| GW_B | bank SBI | 0.80 |
| GW_C | bank ICICI | 0.85 |
| GW_D | bank AXIS | 0.85 |
| GW_E | bank KOTAK | 0.85 |
| GW_A | hour bucket evening | 0.90 |
| GW_D | hour bucket evening | 0.88 |
| GW_B | hour bucket night | 0.90 |
| GW_E | amount band large | 0.85 |

- A simulated day is **600 seconds** (300 payments at the 2-second tick), starting at hour 0.
- The ML **label** means "the gateway did not fail" (1 for `SUCCESS`, 0 for `FAILED`). Customer failures are excluded, so the model estimates *controllable* success.
- Data is split **70% train / 15% validation / 15% test**. The model is chosen by validation log-loss and then reported on test.
- The model uses only the payment context and gateway identity - never live outage or recent-failure information.

## Determinism and draw order

- The base `SEED = 42` lives in `config/simulation_config.py`.
- Each gateway gets its own seed from `derive_seed(seed, gateway_id)` (SHA-256, never Python's randomized `hash()`).
- Each simulator owns a `random.Random(seed)`; transaction IDs are drawn from it too.
- Every **eligible** payment consumes the same six draws in this fixed order: `customer_roll`, `customer_type_roll`, `gateway_roll`, latency draw, `spike_roll`, `pending_roll`. Ineligible payments consume no draws.
- Changing the draw order changes every seeded result.

## Running the tests, demo and benchmark

From the project root, with the virtual environment:

```powershell
venv\Scripts\python.exe -m unittest discover -s tests -v
venv\Scripts\python.exe -m app.main
venv\Scripts\python.exe -m app.benchmark_baselines
venv\Scripts\python.exe -m app.benchmark_ml
venv\Scripts\python.exe -m app.benchmark_bandit
venv\Scripts\python.exe -m app.tune_bandit
```

`app.benchmark_baselines`, `app.benchmark_ml` and `app.benchmark_bandit` use bank-aware payments with the default context effects on, and the benchmark commands print whether context effects were enabled. `app.tune_bandit` prints the tuning grid on separate validation seeds.

## Requirements

- Python 3.x
- Standard library plus scikit-learn (pinned in `requirements.txt`).

Install the dependencies into the virtual environment:

```powershell
venv\Scripts\python.exe -m pip install -r requirements.txt
```

## Notes

- `venv/` is local and excluded from version control.
- `data/` is a placeholder for generated data.
- See `docs/decision_log.md` for recorded design decisions.
