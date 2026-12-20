"""Simulated clock for controlling time in the simulation.

This module provides a simple clock that can be moved forward manually.
"""

from datetime import datetime, timedelta


class SimulatedClock:
    """A simple clock that lets the simulation control the current time."""

    def __init__(self, start_time):
        """Create the clock with a starting date and time.

        start_time must be a datetime object.
        """
        # Make sure the starting time is a datetime object.
        if not isinstance(start_time, datetime):
            raise TypeError("start_time must be a datetime object.")

        # Save the original starting time so reset() can go back to it.
        self._start_time = start_time

        # Save the current simulated time (starts at the same value).
        self._current_time = start_time

    def now(self):
        """Return the current simulated time."""
        return self._current_time

    @property
    def start_time(self):
        """Return the original starting time (read-only)."""
        return self._start_time

    def advance(self, seconds=0, minutes=0, hours=0):
        """Move the simulated time forward.

        You can advance by seconds, minutes, and/or hours.
        The amount to advance cannot be negative.
        """
        # Validate that the inputs are numbers (int or float).
        for name, value in ("seconds", seconds), ("minutes", minutes), ("hours", hours):
            if not isinstance(value, (int, float)):
                raise TypeError(f"{name} must be a number.")

        # Do not allow moving time backwards.
        if seconds < 0 or minutes < 0 or hours < 0:
            raise ValueError("Time advance values cannot be negative.")

        # Build a time duration and add it to the current simulated time.
        time_change = timedelta(seconds=seconds, minutes=minutes, hours=hours)
        self._current_time = self._current_time + time_change

        # Return the updated time so the caller can see the new value.
        return self._current_time

    def reset(self):
        """Reset the clock back to the original starting time."""
        self._current_time = self._start_time
        return self._current_time
