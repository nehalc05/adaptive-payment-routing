"""Pure math helpers for Thompson Sampling bandit routers."""

from config.bandit_config import PROB_CEIL, PROB_FLOOR


def effective_strength(N, prior_strength):
    """Return the total strength of the prior plus the observed count."""
    return prior_strength + N


def posterior_mean(p_expected, S, M, N, prior_strength):
    """Return the clipped posterior mean for one gateway.

    The live correction is (S - M) / (prior_strength + N), so an unchanged
    gateway keeps the model estimate while a gateway that runs below it drops.
    """
    strength = effective_strength(N, prior_strength)
    mean = p_expected + (S - M) / strength
    return min(max(mean, PROB_FLOOR), PROB_CEIL)


def beta_parameters(mean, strength):
    """Return (alpha, beta) Beta parameters for a mean and total strength."""
    if not 0 < mean < 1:
        raise ValueError("mean must be between 0 and 1 exclusive.")
    if strength <= 0:
        raise ValueError("strength must be greater than 0.")
    return mean * strength, (1 - mean) * strength


def sample_gateway(rng, p_expected, evidence, prior_strength):
    """Draw one Thompson sample for a gateway.

    evidence is the (S, M, N) tuple kept by BanditState. Returns
    (sample, mean, alpha, beta) so callers can log the draw.
    """
    S, M, N = evidence
    mean = posterior_mean(p_expected, S, M, N, prior_strength)
    strength = effective_strength(N, prior_strength)
    alpha, beta = beta_parameters(mean, strength)
    sample = rng.betavariate(alpha, beta)
    return sample, mean, alpha, beta
