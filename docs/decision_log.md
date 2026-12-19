# Decision Log

Short records of decisions made while building the Adaptive Payment Routing System.

## 1. Gateway count: five vs three

- **Build plan:** three mock gateways.
- **Current code:** five gateways (`GW_A` to `GW_E`) in `config/gateway_config.py`.
- **Status:** **Undecided**, pending the owner's choice. The extra two give the bandit more arms, but they deviate from the plan. Nothing is changed until the owner decides.

## 2. Random seed

- **Value:** `SEED = 42`.
- **Location:** `config/simulation_config.py`.
- **Why:** one central value controls reproducibility. `GatewaySimulator` defaults to it and tests can pass a different seed.

## 3. RNG draw order in the simulator

- **Order:** the final-outcome draw happens first, then the pending draw (only for UPI).
- **Note:** changing this order changes every seeded result. Keep it stable when comparing runs.

## 4. Pending payment settings

- **Probability:** `PENDING_PROBABILITY = 0.10`.
- **Delay:** `PENDING_DELAY_SECONDS = 30`.
- **Location:** `config/gateway_config.py` (shared simulated clock is also created there).
- **Why:** UPI-style payments can stay pending and resolve later in simulated time.

## 5. Failure reason labels

- **Labels:** `INSUFFICIENT_FUNDS`, `WRONG_UPI_PIN`, `GATEWAY_ERROR`, `TIMEOUT`, `INELIGIBLE` (in `app/gateways/failure_reasons.py`).
- **Produced today:** `GATEWAY_ERROR` and `INELIGIBLE`.
- **Not yet produced:** `INSUFFICIENT_FUNDS`, `WRONG_UPI_PIN`, `TIMEOUT` (reserved for later phases).

## 6. Shared module-level simulators

- `config/gateway_config.py` creates simulator instances that keep state (pending payments, RNG position) between uses.
- **Rule:** tests must create their own `Gateway`, `SimulatedClock` and `GatewaySimulator` instances and must not use the shared ones.
