"""Gateway configuration module.

This file creates and stores the simulated gateway objects and their simulators
in one central place. The values are illustrative/simulated only and are NOT
real payment-provider statistics.
"""

from datetime import datetime

from app.gateways.gateway import Gateway
from app.gateways.simulator import GatewaySimulator
from app.simulation.clock import SimulatedClock


# Shared clock lets delayed outcomes resolve in deterministic simulated time.
SIMULATED_CLOCK = SimulatedClock(datetime(2025, 1, 1))
PENDING_PROBABILITY = 0.10
PENDING_DELAY_SECONDS = 30


# ---------------------------------------------------------------------------
# Gateway configurations (simulated values)
# ---------------------------------------------------------------------------
# Each Gateway(...) below creates one simulated payment gateway.
# The arguments are passed in the same order as the Gateway class expects:
#   gateway_id, gateway_name, success_rate, average_latency, transaction_fee,
#   supported_payment_methods, min_transaction_amount, max_transaction_amount

# GW_A: high success rate, higher latency, supports all three methods.
gw_a = Gateway(
    "GW_A",
    "Gateway A",
    0.95,  # success rate (95%), simulated
    500,   # average latency in milliseconds (simulated)
    2.00,  # transaction fee in INR (simulated)
    ["UPI", "Cards", "Net Banking"],  # supported payment methods
    10,       # minimum transaction amount (INR)
    100000,   # maximum transaction amount (INR)
)

# GW_B: good success rate, lower latency, no Net Banking support.
gw_b = Gateway(
    "GW_B",
    "Gateway B",
    0.90,  # success rate (90%), simulated
    300,   # average latency in milliseconds (simulated)
    2.50,  # transaction fee in INR (simulated)
    ["UPI", "Cards"],
    1,        # minimum transaction amount (INR)
    200000,   # maximum transaction amount (INR)
)

# GW_C: lower success rate, highest latency, no UPI support, higher minimum.
gw_c = Gateway(
    "GW_C",
    "Gateway C",
    0.85,  # success rate (85%), simulated
    700,   # average latency in milliseconds (simulated)
    1.50,  # transaction fee in INR (simulated)
    ["Cards", "Net Banking"],
    100,      # minimum transaction amount (INR)
    500000,   # maximum transaction amount (INR)
)

# GW_D: balanced profile, supports UPI and Net Banking (no Cards).
gw_d = Gateway(
    "GW_D",
    "Gateway D",
    0.92,  # success rate (92%), simulated
    450,   # average latency in milliseconds (simulated)
    2.20,  # transaction fee in INR (simulated)
    ["UPI", "Net Banking"],
    10,       # minimum transaction amount (INR)
    100000,   # maximum transaction amount (INR)
)

# GW_E: fastest latency, lower fee, supports UPI and Cards, higher minimum.
gw_e = Gateway(
    "GW_E",
    "Gateway E",
    0.88,  # success rate (88%), simulated
    250,   # average latency in milliseconds (simulated)
    1.80,  # transaction fee in INR (simulated)
    ["UPI", "Cards"],
    50,       # minimum transaction amount (INR)
    300000,   # maximum transaction amount (INR)
)


# ---------------------------------------------------------------------------
# Central collections (simple way to access all gateways)
# ---------------------------------------------------------------------------
# A list of all gateway objects, useful when we need to loop over them.
GATEWAYS = [gw_a, gw_b, gw_c, gw_d, gw_e]

# A dictionary for quick lookup by gateway_id (e.g., "GW_A").
GATEWAYS_BY_ID = {gateway.gateway_id: gateway for gateway in GATEWAYS}


# ---------------------------------------------------------------------------
# Simulator instances (one per gateway)
# ---------------------------------------------------------------------------
# Each simulator wraps one gateway and can simulate processing a payment.
gw_a_simulator = GatewaySimulator(gw_a, SIMULATED_CLOCK, PENDING_PROBABILITY, PENDING_DELAY_SECONDS)
gw_b_simulator = GatewaySimulator(gw_b, SIMULATED_CLOCK, PENDING_PROBABILITY, PENDING_DELAY_SECONDS)
gw_c_simulator = GatewaySimulator(gw_c, SIMULATED_CLOCK, PENDING_PROBABILITY, PENDING_DELAY_SECONDS)
gw_d_simulator = GatewaySimulator(gw_d, SIMULATED_CLOCK, PENDING_PROBABILITY, PENDING_DELAY_SECONDS)
gw_e_simulator = GatewaySimulator(gw_e, SIMULATED_CLOCK, PENDING_PROBABILITY, PENDING_DELAY_SECONDS)

# A list of all simulators, in the same order as GATEWAYS.
SIMULATORS = [
    gw_a_simulator,
    gw_b_simulator,
    gw_c_simulator,
    gw_d_simulator,
    gw_e_simulator,
]

# A dictionary for quick lookup by gateway_id.
SIMULATORS_BY_ID = {sim.gateway.gateway_id: sim for sim in SIMULATORS}


def get_all_gateways():
    """Return the list of all configured gateway objects."""
    return GATEWAYS


def get_all_simulators():
    """Return the list of all configured gateway simulators."""
    return SIMULATORS


def get_gateway_by_id(gateway_id):
    """Return a gateway by its ID, or None if not found."""
    return GATEWAYS_BY_ID.get(gateway_id)


def get_simulator_by_id(gateway_id):
    """Return a simulator by gateway ID, or None if not found."""
    return SIMULATORS_BY_ID.get(gateway_id)
