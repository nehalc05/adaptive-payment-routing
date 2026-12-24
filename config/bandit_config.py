"""Settings for Thompson Sampling bandit routers.

These values are simulated and illustrative. Keep this module free of
imports from app/ so configuration stays independent of implementation.
"""

PRIOR_STRENGTH = 20.0
DISCOUNT = 0.995
PROB_FLOOR = 0.01
PROB_CEIL = 0.99
BANDIT_ONLY_PRIOR_MEAN = 0.5
BANDIT_SEED_LABEL = "thompson"
