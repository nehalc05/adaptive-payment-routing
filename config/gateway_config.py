"""Gateway configuration module.

This file creates and stores the simulated gateway objects and their simulators
in one central place. The values are illustrative/simulated only and are NOT
real payment-provider statistics.
"""

from datetime import datetime

from app.gateways.gateway import Gateway
from app.gateways.simulator import GatewaySimulator
from app.simulation.clock import SimulatedClock
from app.simulation.seeds import derive_seed
from config.simulation_config import SEED


# Shared clock lets delayed outcomes resolve in deterministic simulated time.
SIMULATED_CLOCK = SimulatedClock(datetime(2025, 1, 1))
PENDING_PROBABILITY = 0.10
PENDING_DELAY_SECONDS = 30


# ---------------------------------------------------------------------------
# Gateway specifications (simulated values)
# ---------------------------------------------------------------------------
# All gateway numbers live here. The Gateway objects below and the worlds
# created by build_world() are both built from this one list.
GATEWAY_SPECS = [
    {
        "gateway_id": "GW_A",
        "gateway_name": "Gateway A",
        "success_rate": 0.95,       # simulated
        "average_latency": 500,     # milliseconds, simulated
        "transaction_fee": 2.00,    # INR, simulated
        "supported_payment_methods": ["UPI", "Cards", "Net Banking"],
        "min_transaction_amount": 10,       # INR
        "max_transaction_amount": 100000,   # INR
    },
    {
        "gateway_id": "GW_B",
        "gateway_name": "Gateway B",
        "success_rate": 0.90,
        "average_latency": 300,
        "transaction_fee": 2.50,
        "supported_payment_methods": ["UPI", "Cards"],
        "min_transaction_amount": 1,
        "max_transaction_amount": 200000,
    },
    {
        "gateway_id": "GW_C",
        "gateway_name": "Gateway C",
        "success_rate": 0.85,
        "average_latency": 700,
        "transaction_fee": 1.50,
        "supported_payment_methods": ["Cards", "Net Banking"],
        "min_transaction_amount": 100,
        "max_transaction_amount": 500000,
    },
    {
        "gateway_id": "GW_D",
        "gateway_name": "Gateway D",
        "success_rate": 0.92,
        "average_latency": 450,
        "transaction_fee": 2.20,
        "supported_payment_methods": ["UPI", "Net Banking"],
        "min_transaction_amount": 10,
        "max_transaction_amount": 100000,
    },
    {
        "gateway_id": "GW_E",
        "gateway_name": "Gateway E",
        "success_rate": 0.88,
        "average_latency": 250,
        "transaction_fee": 1.80,
        "supported_payment_methods": ["UPI", "Cards"],
        "min_transaction_amount": 50,
        "max_transaction_amount": 300000,
    },
]


def make_gateway(spec):
    """Create a fresh Gateway from one spec entry."""
    return Gateway(
        spec["gateway_id"],
        spec["gateway_name"],
        spec["success_rate"],
        spec["average_latency"],
        spec["transaction_fee"],
        list(spec["supported_payment_methods"]),
        spec["min_transaction_amount"],
        spec["max_transaction_amount"],
    )


# ---------------------------------------------------------------------------
# Gateway objects (built from the specs)
# ---------------------------------------------------------------------------
GATEWAYS = [make_gateway(spec) for spec in GATEWAY_SPECS]

# Named shortcuts kept for existing callers.
gw_a = GATEWAYS[0]
gw_b = GATEWAYS[1]
gw_c = GATEWAYS[2]
gw_d = GATEWAYS[3]
gw_e = GATEWAYS[4]

# A dictionary for quick lookup by gateway_id (e.g., "GW_A").
GATEWAYS_BY_ID = {gateway.gateway_id: gateway for gateway in GATEWAYS}


# ---------------------------------------------------------------------------
# Simulator instances (one per gateway, each with its own derived seed)
# ---------------------------------------------------------------------------
SIMULATORS = [
    GatewaySimulator(
        gateway,
        SIMULATED_CLOCK,
        PENDING_PROBABILITY,
        PENDING_DELAY_SECONDS,
        seed=derive_seed(SEED, gateway.gateway_id),
    )
    for gateway in GATEWAYS
]

# Named shortcuts kept for existing callers.
gw_a_simulator = SIMULATORS[0]
gw_b_simulator = SIMULATORS[1]
gw_c_simulator = SIMULATORS[2]
gw_d_simulator = SIMULATORS[3]
gw_e_simulator = SIMULATORS[4]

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
