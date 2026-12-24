"""Tests for context effects enabled by default in build_world."""

import contextlib
import io
import unittest
from unittest import mock

from app.benchmark_baselines import main as benchmark_baselines_main
from app.evaluation.evaluator import run_evaluation
from app.evaluation.payments import generate_payments
from app.evaluation.report import format_context_effects
from app.gateways.simulator import GatewaySimulator
from app.routing.registry import BASELINE_ROUTERS
from app.simulation.context import DEFAULT_CONTEXT_EFFECTS
from app.simulation.world import build_world
from config.gateway_config import GATEWAY_SPECS, make_gateway


class ContextDefaultTests(unittest.TestCase):
    """build_world enables context effects unless explicitly disabled."""

    def test_omitting_context_effects_enables_them(self):
        world = build_world(seed=42)
        for simulator in world.simulators:
            self.assertIs(simulator.context_effects, DEFAULT_CONTEXT_EFFECTS)

        explicit = build_world(seed=42, context_effects=DEFAULT_CONTEXT_EFFECTS)
        for default_simulator, explicit_simulator in zip(
            world.simulators, explicit.simulators
        ):
            default_results = [
                default_simulator.process_payment("UPI", 500, bank="HDFC")["status"]
                for _ in range(100)
            ]
            explicit_results = [
                explicit_simulator.process_payment("UPI", 500, bank="HDFC")["status"]
                for _ in range(100)
            ]
            self.assertEqual(default_results, explicit_results)

    def test_explicit_none_disables_context_effects(self):
        world = build_world(seed=42, context_effects=None)
        for simulator in world.simulators:
            self.assertIsNone(simulator.context_effects)

    def test_gateway_simulator_default_stays_none(self):
        gateway = make_gateway(GATEWAY_SPECS[0])
        simulator = GatewaySimulator(gateway)
        self.assertIsNone(simulator.context_effects)


class EvaluatorContextFlagTests(unittest.TestCase):
    """Every evaluation result says whether context effects were enabled."""

    def setUp(self):
        self.payments = generate_payments(20, seed=42, with_banks=True)

    def test_default_evaluation_reports_effects_enabled(self):
        result = run_evaluation(BASELINE_ROUTERS["random"], self.payments, seed=42)
        self.assertIs(result["context_effects"], True)

    def test_explicit_none_evaluation_reports_effects_disabled(self):
        result = run_evaluation(
            BASELINE_ROUTERS["random"],
            self.payments,
            seed=42,
            context_effects=None,
        )
        self.assertIs(result["context_effects"], False)


class BenchmarkContextPrintoutTests(unittest.TestCase):
    """The benchmark printouts state whether context effects were enabled."""

    def test_format_context_effects(self):
        self.assertEqual(format_context_effects(True), "Context effects: enabled")
        self.assertEqual(format_context_effects(False), "Context effects: disabled")

    def test_baseline_benchmark_uses_banks_and_reports_effects(self):
        original = generate_payments
        recorded = {}

        def spy(count, seed=42, with_banks=False):
            recorded["with_banks"] = with_banks
            return original(count, seed=seed, with_banks=with_banks)

        output = io.StringIO()
        with mock.patch(
            "app.benchmark_baselines.generate_payments", side_effect=spy
        ), mock.patch("app.benchmark_baselines.PAYMENT_COUNT", 60):
            with contextlib.redirect_stdout(output):
                benchmark_baselines_main()

        self.assertTrue(recorded.get("with_banks"))
        self.assertIn("Context effects: enabled", output.getvalue())


if __name__ == "__main__":
    unittest.main()
