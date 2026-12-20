"""Stable seed derivation for the simulation."""

import hashlib


def derive_seed(base_seed, name):
    """Return a stable seed for a named part of the simulation.

    Uses SHA-256 instead of Python's built-in hash(), whose string hashing
    is randomized per process.
    """
    digest = hashlib.sha256(f"{base_seed}:{name}".encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big")
