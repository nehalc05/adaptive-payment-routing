"""Settings for the CUSUM change detector.

Chosen from the validation-seed tuning grid (seeds 1000-1004):
drift 0.05, threshold 6.0 and replay resets. They are fixed before
running the evaluation-seed benchmark and must not be changed after it.
"""

CUSUM_DRIFT = 0.05
CUSUM_THRESHOLD = 6.0
CUSUM_RESET_MODE = "replay"
