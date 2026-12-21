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

