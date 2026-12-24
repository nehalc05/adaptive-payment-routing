# Decision Log

Short records of decisions made while building the Adaptive Payment Routing System.

## 1. Gateway count: five vs three

- **Build plan:** three mock gateways.
- **Current code:** five gateways (`GW_A` to `GW_E`) in `config/gateway_config.py`.
- **Status:** **Decided** - keep five for now; extra arms help the bandit; revisit if scope is tight.

## 2. Random seed

- **Value:** `SEED = 42`.
- **Location:** `config/simulation_config.py`.
- **Why:** one central value controls reproducibility. `GatewaySimulator` defaults to it and tests can pass a different seed.

## 3. RNG draw order in the simulator

- **Order (every eligible payment, whichever branch it takes):** `customer_roll`, `customer_type_roll`, `gateway_roll`, latency draw, `spike_roll`, `pending_roll`.
- **Ineligible payments** consume no draws.
- **Note:** this replaces the earlier "final outcome, then pending" order and **changes all seeded results**. Keep the order stable when comparing runs.

## 4. Pending payment settings

- **Probability:** `PENDING_PROBABILITY = 0.10`.
- **Delay:** `PENDING_DELAY_SECONDS = 30`.
- **Location:** `config/gateway_config.py` (shared simulated clock is also created there).
- **Why:** UPI-style payments can stay pending and resolve later in simulated time.

## 5. Failure reason labels

- **Labels:** `INSUFFICIENT_FUNDS`, `WRONG_UPI_PIN`, `GATEWAY_ERROR`, `TIMEOUT`, `INELIGIBLE` (in `app/gateways/failure_reasons.py`).
- **Produced today:** all five. `INSUFFICIENT_FUNDS` and `WRONG_UPI_PIN` come from customer-failure probabilities (3% and 2%; the PIN one only for UPI), `GATEWAY_ERROR` from gateway declines or a `GATEWAY_ERROR` outage, `TIMEOUT` from latency over the threshold or a `TIMEOUT` outage, and `INELIGIBLE` from unsupported method/amount.
- **Not yet produced:** none.
- **Categories:** `CUSTOMER` (`INSUFFICIENT_FUNDS`, `WRONG_UPI_PIN`), `GATEWAY` (`GATEWAY_ERROR`), `UNKNOWN_OUTCOME` (`TIMEOUT`), `INELIGIBLE` (rejected before sending). `failure_category(reason)` returns the category, or `None` when there is no reason.

## 6. Shared module-level simulators

- `config/gateway_config.py` creates simulator instances that keep state (pending payments, RNG position) between uses.
- **Rule:** tests must not use the shared ones. They create their own objects, and from Step 6 on they may use `build_world(seed)` from `app/simulation/world.py`, which builds entirely new objects.

## 7. Payment statuses

- **Statuses:** uppercase constants in `app/gateways/payment_status.py`: `PENDING`, `SUCCESS`, `FAILED`, `UNKNOWN`.
- **Change:** replaces the earlier lowercase strings (`"pending"`, `"success"`, `"failed"`) everywhere in `app/` and `tests/`.
- **Why:** constants avoid typos and make comparisons between modules reliable. `UNKNOWN` is reserved for timeout-style outcomes.

## 8. Project stage labels

- The README setup stage stays **"Phase 1 (completed)"**.
- This work is labelled **"Phase 2 - Simulator completion"**.

## 9. Transaction fee in results

- `transaction_fee` equals the gateway fee only when the final status is `SUCCESS`; otherwise it is `0.0`.
- Pending and `UNKNOWN` results show `0.0` until they resolve.

## 10. Outage modes

- An outage has a mode: `GATEWAY_ERROR` (default; fast failures) or `TIMEOUT` (slow, unknown outcomes; the hidden true outcome is `FAILED`).

## 11. UNKNOWN outcomes

- A `TIMEOUT` result has status `UNKNOWN`: the customer may or may not have been charged.
- It gets a `transaction_id` and resolves later to `SUCCESS` or `FAILED` via `check_payment_status`, like a pending payment.
- In a `TIMEOUT` outage the hidden outcome is always `FAILED`.

## 12. Per-gateway seed derivation

- Per-gateway seeds are derived from the base seed by `derive_seed(base_seed, name)` in `app/simulation/seeds.py`, which hashes with SHA-256.
- Python's built-in `hash()` is never used, because string hashing is randomized per process.

## 13. Decision order in the simulator

- After the six fixed draws (entry 3) and the latency sample, decisions are made in this order: **customer failure → `GATEWAY_ERROR` outage → timeout (`UNKNOWN`) → gateway outcome → pending**.
- This clarifies D3: a customer failure is confirmed and independent of the gateway, so it is never hidden by an outage or a timeout, and it can never resolve to `SUCCESS` later.
- The draw order is unchanged (still six draws per eligible payment).

## 14. Common router interface

- Selecting and processing stay separate: a router only picks a gateway id, and the benchmark sends the payment to that gateway's simulator.
- Routers see only `Gateway` objects and payment results - never simulators, live performance, outage state or the schedule.
- `choose()` filters to eligible gateways first, so a strategy can never return an ineligible gateway (it raises `ValueError` instead).
- `Payment` is a frozen dataclass and stores the canonical payment method name.

## 15. Three baseline routers

- The baselines are **random**, **round-robin** and **static rules**, as the build plan says.
- They all implement the same `Router` interface and are created through `BASELINE_ROUTERS`.

## 16. Fair evaluation rules

- Every router runs in its **own fresh world**, on the same payments, under the same scenario, with a tick of 2 simulated seconds.
- The router seed comes from `derive_seed(seed, "router")`.
- After the last payment, a **120 s drain** finishes pending and timeout payments.
- Each payment is counted **once**, with its **final outcome**.
- There are **no retries yet**: each payment is sent exactly once.

## 17. Two success rates

- `success_rate` = successes / routed payments.
- `controllable_success_rate` = successes / (routed - customer failures).
- **Why:** a router cannot influence customer-side failures (no funds, wrong PIN), so the controllable rate shows whether the router itself is doing better. Both are reported so nothing is hidden.

## 18. Payment stream and scenarios are placeholders

- `generate_payments()` is a simple placeholder; Phase 4 replaces it with a richer generator.
- `stable` and `disruption` are the two minimal scenarios; the scenario library (Phase 8) adds the full set.
- In `disruption`, GW_A degrades on **all methods** because it has the best configured success rate: a router that trusts the configuration keeps choosing it, which is exactly the weakness the adaptive routers must fix.

## 19. Context effects are on by default in build_world

- The simulator applies bank, hour and amount multipliers to a gateway's success probability.
- `build_world` uses `DEFAULT_CONTEXT_EFFECTS` by default; pass `context_effects=None` explicitly to disable them.
- `GatewaySimulator` itself still defaults to `context_effects=None`, and explicit `None` still disables effects.
- The six random draws never change; only the probability they are compared with.
- Effect table: GW_A/HDFC 0.82, GW_B/SBI 0.80, GW_C/ICICI 0.85, GW_D/AXIS 0.85, GW_E/KOTAK 0.85, GW_A/evening 0.90, GW_D/evening 0.88, GW_B/night 0.90, GW_E/large 0.85.
- `app/benchmark_baselines` uses bank-aware payments with effects on; `app/main.py` passes `context_effects=None` to stay focused on outages and degradation.
- Evaluation results report `context_effects`, and both benchmark printouts state whether context effects were enabled.

## 20. Compressed simulated day

- One simulated day is 600 seconds (300 payments at the 2-second tick), starting at hour 0.
- **Why:** a short day keeps tests and benchmarks fast while still cycling through every hour.

## 21. ML label excludes customer failures

- The label means "the gateway did not fail": 1 for `SUCCESS`, 0 for `FAILED`.
- Customer failures (no funds, wrong PIN) are dropped because they say nothing about the gateway; the model estimates *controllable* success.

## 22. No live features in the ML model

- Inputs are the payment context (method, bank, amount, hour) and the gateway identity only.
- Recent failure rates, current outages or the schedule are never used, because the estimate must stay a fixed offline model rather than a learner.

## 23. Model choice and calibration

- Data is split 70% train / 15% validation / 15% test.
- Two candidates (logistic regression and histogram gradient boosting) are compared on validation log-loss, and the winner is reported on test.
- Calibration is measured with a 10-bucket reliability table and expected calibration error, because the probabilities seed the bandit's belief.

## 24. Training and evaluation seeds differ

- All ML seeds derive from the base seed, but the history world and payment seeds differ from the evaluation seed.
- No model ever sees evaluation payments.

## 25. No model file is saved

- Training happens in memory; the benchmark trains the predictor on each run.
- **Why:** it keeps the project simple and the results always match the code.

## 26. The ML-only router never learns

- `record_result` does nothing: the ML router uses a fixed offline estimate.
- Learning from live results belongs to the bandit phase.

## 27. One bandit arm per gateway with an ML-informed live correction

- Each gateway keeps three discounted numbers: `S` (observed successes), `M` (sum of the ML expected probabilities for payments sent there) and `N` (count).
- `n = PRIOR_STRENGTH + N`, and `posterior mean = clip(p_expected + (S - M) / n, PROB_FLOOR, PROB_CEIL)`.
- The ML estimate supplies per-payment context while the live correction `(S - M) / n` is shared per gateway. This is not a full contextual bandit.

## 28. Prior strength and discount

- **Values:** `PRIOR_STRENGTH = 20.0`, `DISCOUNT = 0.995`.
- **Validation:** on seeds 1000 to 1004 with 2000 payments per run, this grid point reached 90.99% stable and 84.91% disruption full-run controllable success (average 87.95%); first-500 results were 91.08% stable and 89.96% disruption.
- **Reason:** the validation grid was advisory and no replacement constants were selected, so the Step 1 defaults remain in force.

## 29. Only final controllable outcomes update the bandit

- Customer failures and unroutable payments never update the bandit.
- `PENDING` and `UNKNOWN` results do not update until the final `SUCCESS` or gateway `FAILED` result arrives.
- Duplicate callbacks and unknown payment ids are ignored.

## 30. Discounting is applied only to the gateway being updated

- When a gateway receives an outcome, only that gateway's `S`, `M` and `N` are multiplied by `DISCOUNT` before the new evidence is added.
- Other gateways are not decayed.
- `reset(gateway_id)` clears only that gateway back to zeros and is available for CUSUM later.

## 31. Bandit-only mode uses a flat prior

- `bandit_only` uses `BANDIT_ONLY_PRIOR_MEAN = 0.5` for every gateway and payment, and never receives or calls a predictor.
- `ml_bandit` requires a predictor and uses its per-payment, per-gateway probability as `p_expected`.

## 32. Cost and latency are not in the bandit score yet

- Phase 5 selects on learned success probability only.
- The simulator records fees and latency, but the bandit score does not include them; adding cost and latency terms is deferred.

## 33. Evaluation and validation seeds

- The multi-seed benchmark uses evaluation seeds 42 to 51 (10 seeds) with 2000 payments per run and both scenarios; the ML model is trained once per evaluation seed using `derive_seed(seed, "ml_training")`.
- Tuning uses validation seeds 1000 to 1004, which do not overlap evaluation seeds 42 to 51 or any training seed derived from them.
