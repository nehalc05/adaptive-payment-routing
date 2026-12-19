"""Runtime performance tracking for gateways.

This module keeps track of a gateway's current (changeable) performance
separately from the gateway's original configuration.
"""


class GatewayPerformance:
    """Tracks the current runtime performance of a single gateway."""

    def __init__(self, gateway):
        """Create a performance tracker for a gateway.

        The runtime values start from the gateway's original configuration.
        """
        # Store the gateway so we know which gateway this performance belongs to.
        self.gateway = gateway

        # Save the original values so we can reset back to them later.
        self._original_success_rate = gateway.success_rate
        self._original_average_latency = gateway.average_latency

        # Set the current (runtime) values. These can change during simulation.
        self.current_success_rate = gateway.success_rate
        self.current_average_latency = gateway.average_latency

    def get_current_performance(self):
        """Return the current runtime performance as a dictionary."""
        return {
            "gateway_id": self.gateway.gateway_id,
            "gateway_name": self.gateway.gateway_name,
            "current_success_rate": self.current_success_rate,
            "current_average_latency": self.current_average_latency,
        }

    def update_success_rate(self, new_success_rate):
        """Set the current success rate to a new value.

        The value must be between 0 and 1.
        """
        # Make sure the new value is a number.
        if not isinstance(new_success_rate, (int, float)):
            raise TypeError("success_rate must be a number.")

        # Validate the allowed range.
        if new_success_rate < 0 or new_success_rate > 1:
            raise ValueError("success_rate must be between 0 and 1.")

        self.current_success_rate = float(new_success_rate)
        return self.current_success_rate

    def update_average_latency(self, new_latency):
        """Set the current average latency to a new value.

        Latency cannot be negative.
        """
        # Make sure the new value is a number.
        if not isinstance(new_latency, (int, float)):
            raise TypeError("average_latency must be a number.")

        # Validate that latency is not negative.
        if new_latency < 0:
            raise ValueError("average_latency cannot be negative.")

        self.current_average_latency = float(new_latency)
        return self.current_average_latency

    def degrade(self, success_rate_drop=0.0, latency_increase=0.0):
        """Make the gateway perform worse.

        - success_rate_drop: how much to subtract from the current success rate.
        - latency_increase: how much to add to the current average latency.

        The success rate will not go below 0.
        """
        # Validate inputs.
        if not isinstance(success_rate_drop, (int, float)):
            raise TypeError("success_rate_drop must be a number.")
        if not isinstance(latency_increase, (int, float)):
            raise TypeError("latency_increase must be a number.")
        if success_rate_drop < 0:
            raise ValueError("success_rate_drop cannot be negative.")
        if latency_increase < 0:
            raise ValueError("latency_increase cannot be negative.")

        # Calculate the new values.
        new_success_rate = self.current_success_rate - success_rate_drop
        new_latency = self.current_average_latency + latency_increase

        # Keep success rate within the valid range (do not go below 0).
        if new_success_rate < 0:
            new_success_rate = 0.0

        # Apply the new runtime values.
        self.current_success_rate = float(new_success_rate)
        self.current_average_latency = float(new_latency)

        return self.get_current_performance()

    def recover(self, success_rate_gain=0.0, latency_decrease=0.0):
        """Make the gateway perform better.

        - success_rate_gain: how much to add to the current success rate.
        - latency_decrease: how much to subtract from the current average latency.

        The success rate will not go above 1, and latency will not go below 0.
        """
        # Validate inputs.
        if not isinstance(success_rate_gain, (int, float)):
            raise TypeError("success_rate_gain must be a number.")
        if not isinstance(latency_decrease, (int, float)):
            raise TypeError("latency_decrease must be a number.")
        if success_rate_gain < 0:
            raise ValueError("success_rate_gain cannot be negative.")
        if latency_decrease < 0:
            raise ValueError("latency_decrease cannot be negative.")

        # Calculate the new values.
        new_success_rate = self.current_success_rate + success_rate_gain
        new_latency = self.current_average_latency - latency_decrease

        # Keep values within valid ranges.
        if new_success_rate > 1:
            new_success_rate = 1.0
        if new_latency < 0:
            new_latency = 0.0

        # Apply the new runtime values.
        self.current_success_rate = float(new_success_rate)
        self.current_average_latency = float(new_latency)

        return self.get_current_performance()

    def reset(self):
        """Reset runtime performance back to the original gateway values."""
        self.current_success_rate = self._original_success_rate
        self.current_average_latency = self._original_average_latency
        return self.get_current_performance()
