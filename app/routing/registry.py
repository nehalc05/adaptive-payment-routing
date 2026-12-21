"""Factories for the baseline routers.

The benchmark builds a fresh router from a factory for every run, so routers
never share state between evaluations. Only the random router uses the seed.
"""

from app.routing.random_router import RandomRouter
from app.routing.round_robin_router import RoundRobinRouter
from app.routing.static_router import StaticRuleRouter


BASELINE_ROUTERS = {
    "random": lambda gateways, router_seed: RandomRouter(gateways, router_seed),
    "round_robin": lambda gateways, router_seed: RoundRobinRouter(gateways),
    "static_rules": lambda gateways, router_seed: StaticRuleRouter(gateways),
}
