"""Unit tests for the 1,000-MAU operating cost & margin model (src/cost_model.py)."""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

COMPETITION_DIR = Path(__file__).resolve().parent.parent
if str(COMPETITION_DIR) not in sys.path:
    sys.path.insert(0, str(COMPETITION_DIR))

from src import cost_model as cm  # noqa: E402


class TestCostModel(unittest.TestCase):
    def test_default_1k_mau_static_classical_beats_live_llm(self) -> None:
        config = cm.UnitEconomicsConfig(mau=1000)
        report = cm.compare_architectures(config)
        by_key = {item["key"]: item for item in report["architectures"]}

        static = by_key["static_cached_classical"]
        serverless = by_key["serverless_classical_api"]
        llm = by_key["live_llm_api_chain"]

        self.assertLess(
            static["monthly_infra_total_usd"], serverless["monthly_infra_total_usd"]
        )
        self.assertLess(
            serverless["monthly_infra_total_usd"], llm["monthly_infra_total_usd"]
        )
        self.assertLess(static["infra_cost_per_1k_mau_usd"], 5.0)
        self.assertGreater(static["net_margin_pct"], llm["net_margin_pct"])
        self.assertGreater(
            report["target_vs_llm_summary"]["monthly_savings_pct"], 90.0
        )

    def test_llm_inference_cost_formula_is_exact(self) -> None:
        cost = cm.estimate_llm_inference_cost(
            input_tokens=1_000_000,
            output_tokens=500_000,
            input_usd_per_1m=2.0,
            output_usd_per_1m=8.0,
            image_cost_usd=0.5,
        )
        self.assertAlmostEqual(cost, 6.5, places=6)

    def test_zero_conversion_edge_case_handles_margins_safely(self) -> None:
        config = cm.UnitEconomicsConfig(mau=1000, donor_conversion_rate=0.0)
        spec = cm.default_architectures()[0]
        result = cm.evaluate_architecture(spec, config)

        self.assertEqual(result["gross_fundraising_usd"], 0.0)
        self.assertEqual(result["payment_processing_usd"], 0.0)
        self.assertIsNone(result["net_margin_pct"])
        self.assertIsNone(result["infra_cost_pct_of_gross"])
        self.assertLess(result["net_to_shelters_usd"], 0.0)
        self.assertIsNotNone(result["break_even_donors"])

    def test_unprofitable_micro_donation_marks_breakeven_unreachable(self) -> None:
        config = cm.UnitEconomicsConfig(
            mau=1000,
            donor_conversion_rate=0.05,
            avg_donation_usd=0.20,
            sponsor_match_ratio=0.0,
            payment_fee_rate=0.029,
            payment_fee_fixed_usd=0.30,
        )
        spec = cm.default_architectures()[0]
        result = cm.evaluate_architecture(spec, config)
        self.assertIsNone(result["break_even_donors"])

    def test_invalid_config_values_raise(self) -> None:
        with self.assertRaises(ValueError):
            cm.UnitEconomicsConfig(mau=0)
        with self.assertRaises(ValueError):
            cm.UnitEconomicsConfig(donor_conversion_rate=1.5)
        with self.assertRaises(ValueError):
            cm.UnitEconomicsConfig(avg_donation_usd=-5.0)
        with self.assertRaises(ValueError):
            cm.ArchitectureCostSpec(
                key="bad",
                name="Bad",
                description="Invalid cache rate",
                base_monthly_hosting_usd=1.0,
                variable_hosting_per_1k_mau_usd=0.5,
                cache_hit_rate=1.2,
                cost_per_uncached_inference_usd=0.0,
            )

    def test_scaling_sensitivity_and_report_formatters(self) -> None:
        report = cm.compare_architectures(
            cm.UnitEconomicsConfig(mau=1000), scale_tiers=(1000, 10000, 50000)
        )
        self.assertEqual(len(report["scaling_sensitivity"]), 3)

        tier_1k = report["scaling_sensitivity"][0]["architectures"]
        tier_50k = report["scaling_sensitivity"][2]["architectures"]
        self.assertGreater(
            tier_50k["live_llm_api_chain"]["monthly_infra_total_usd"],
            tier_1k["live_llm_api_chain"]["monthly_infra_total_usd"] * 20,
        )

        md = cm.format_cost_report_markdown(report)
        self.assertIn("Operating Cost & Fundraising Margin Model", md)
        self.assertIn("Static-Cached Classical ML (Target)", md)
        self.assertIn("Live Multimodal LLM API Chain", md)
        self.assertIn("Scaling Sensitivity", md)

        raw_json = cm.format_cost_report_json(report)
        parsed = json.loads(raw_json)
        self.assertEqual(parsed["assumptions"]["mau"], 1000)
        self.assertEqual(len(parsed["architectures"]), 3)


if __name__ == "__main__":
    unittest.main()
