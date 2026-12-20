"""Time-based performance changes for gateways.

Events are scheduled at offsets from the clock's start time and applied
exactly once, in time order, as the simulated clock advances.
"""

from datetime import timedelta

# Actions an event can perform.
ACTIONS = ("degrade", "recover", "set_success_rate", "start_outage", "end_outage")


class PerformanceSchedule:
    """Applies performance changes to gateways at simulated times."""

    def __init__(self, clock, performances_by_gateway_id):
        """Create a schedule driven by a clock.

        performances_by_gateway_id maps a gateway ID to its
        GatewayPerformance object.
        """
        self.clock = clock
        self.performances_by_gateway_id = performances_by_gateway_id
        self._events = []

    def add_event(self, at_seconds, gateway_id, action, **params):
        """Add an event at a time offset (in seconds) from the clock start.

        action is one of ACTIONS. Extra keyword arguments are passed to the
        matching GatewayPerformance method.
        """
        if not isinstance(at_seconds, (int, float)):
            raise TypeError("at_seconds must be a number.")
        if at_seconds < 0:
            raise ValueError("at_seconds cannot be negative.")
        if gateway_id not in self.performances_by_gateway_id:
            raise ValueError(f"Unknown gateway id: {gateway_id}")
        if action not in ACTIONS:
            raise ValueError(f"Unknown schedule action: {action}")

        event = {
            "at_seconds": at_seconds,
            "at": self.clock.start_time + timedelta(seconds=at_seconds),
            "gateway_id": gateway_id,
            "action": action,
            "params": dict(params),
            "applied": False,
        }
        self._events.append(event)
        return event

    def add_gradual_degradation(
        self,
        gateway_id,
        start_seconds,
        end_seconds,
        steps,
        total_success_drop,
        total_latency_increase,
        payment_method=None,
    ):
        """Add evenly spaced degrade events between two times.

        Across all steps the success rate drops by total_success_drop and the
        latency rises by total_latency_increase.
        """
        if not isinstance(steps, int) or steps < 1:
            raise ValueError("steps must be a positive integer.")
        if start_seconds > end_seconds:
            raise ValueError("start_seconds cannot exceed end_seconds.")
        if total_success_drop < 0 or total_latency_increase < 0:
            raise ValueError("total degradation values cannot be negative.")

        spacing = 0 if steps == 1 else (end_seconds - start_seconds) / (steps - 1)
        success_drop_per_step = total_success_drop / steps
        latency_increase_per_step = total_latency_increase / steps

        events = []
        for index in range(steps):
            # The last step takes the remainder so the total adds up exactly.
            if index == steps - 1:
                success_drop = total_success_drop - success_drop_per_step * (steps - 1)
                latency_increase = (
                    total_latency_increase - latency_increase_per_step * (steps - 1)
                )
            else:
                success_drop = success_drop_per_step
                latency_increase = latency_increase_per_step

            params = {
                "success_rate_drop": success_drop,
                "latency_increase": latency_increase,
            }
            if payment_method is not None:
                params["payment_method"] = payment_method

            events.append(
                self.add_event(
                    start_seconds + spacing * index,
                    gateway_id,
                    "degrade",
                    **params,
                )
            )
        return events

    def apply_due(self, now):
        """Apply every event whose time has come, in time order, exactly once.

        Returns the list of events that were applied.
        """
        due = [
            event
            for event in self._events
            if not event["applied"] and event["at"] <= now
        ]
        # A stable sort keeps insertion order for events at the same time.
        due.sort(key=lambda event: event["at"])

        for event in due:
            self._apply_event(event)
            event["applied"] = True

        return due

    def reset(self):
        """Make all events unapplied again."""
        for event in self._events:
            event["applied"] = False

    def _apply_event(self, event):
        """Run one event against its gateway's performance."""
        performance = self.performances_by_gateway_id[event["gateway_id"]]
        action = event["action"]
        params = event["params"]

        if action == "degrade":
            performance.degrade(**params)
        elif action == "recover":
            performance.recover(**params)
        elif action == "set_success_rate":
            performance.update_success_rate(**params)
        elif action == "start_outage":
            performance.set_outage(**params)
        elif action == "end_outage":
            performance.clear_outage()
