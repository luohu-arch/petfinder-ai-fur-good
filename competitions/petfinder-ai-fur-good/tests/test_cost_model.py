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
    def test_default_1k_mau_like_for_like_four_architectures(self) -> None:
        config = cm.UnitEconomicsConfig(mau=1000)
        report = cm.compare_architectures(config)
        self.assertEqual(len(report["architectures"]), 4)
        by_key = {item["key"]: item for item in report["architectures"]}

        static = by_key["static_cached_classical"]
        serverless = by_key["serverless_classical_api"]
        low_llm = by_key["low_cost_llm_api"]
        prem_llm = by_key["live_llm_api_chain"]

        # Client-side tier omits meaningless cache/per-call inference fields
        self.assertEqual(static["inference_mode"], "client_side")
        self.assertNotIn("cache_hit_rate", static)
        self.assertNotIn("cost_per_uncached_inference_usd", static)

        # Edge webhook + anti-abuse line is present on all architectures
        for arch in (static, serverless, low_llm, prem_llm):
            self.assertIn("monthly_edge_guard_webhook_usd", arch)
            self.assertIn("net_margin_donor_only_pct", arch)
            self.assertIn("net_margin_with_match_pct", arch)

        # Sponsor match incurs gateway fees too (not treated as fee-free)
        self.assertGreater(static["sponsor_match_payment_processing_usd"], 0.0)
        self.assertGreater(
            static["total_payment_processing_with_match_usd"],
            static["donor_payment_processing_usd"],
        )

        self.assertLess(
            static["monthly_infra_total_usd"], low_llm["monthly_infra_total_usd"]
        )
        self.assertLess(
            low_llm["monthly_infra_total_usd"], prem_llm["monthly_infra_total_usd"]
        )
        self.assertLess(static["infra_cost_per_1k_mau_usd"], 5.0)
        self.assertGreater(
            static["net_margin_donor_only_pct"], prem_llm["net_margin_donor_only_pct"]
        )
        self.assertGreater(
            report["target_vs_llm_summary"]["monthly_savings_pct"], 90.0
        )
        self.assertGreater(
            report["target_vs_llm_summary"]["monthly_savings_vs_low_cost_llm_pct"], 75.0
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

        self.assertEqual(result["gross_donations_usd"], 0.0)
        self.assertEqual(result["donor_payment_processing_usd"], 0.0)
        self.assertIsNone(result["net_margin_donor_only_pct"])
        self.assertIsNone(result["net_margin_with_match_pct"])
        self.assertLess(result["net_to_shelters_donor_only_usd"], 0.0)
        self.assertIsNotNone(result["break_even_donors_no_match"])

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
        self.assertIsNone(result["break_even_donors_no_match"])

    def test_invalid_config_values_raise(self) -> None:
        with self.assertRaises(ValueError):
            cm.UnitEconomicsConfig(mau=0)
        with self.assertRaises(ValueError):
            cm.UnitEconomicsConfig(donor_conversion_rate=1.5)
        with self.assertRaises(ValueError):
            cm.UnitEconomicsConfig(avg_donation_usd=-5.0)
        with self.assertRaises(ValueError):
            cm.ArchitectureCostSpec(
                key="bad_client",
                name="Bad Client",
                description="Client-side must not set cache_hit_rate",
                inference_mode="client_side",
                base_monthly_hosting_usd=1.0,
                variable_hosting_per_1k_mau_usd=0.5,
                cache_hit_rate=0.85,
                cost_per_uncached_inference_usd=0.0,
            )
        with self.assertRaises(ValueError):
            cm.ArchitectureCostSpec(
                key="bad_server",
                name="Bad Server",
                description="Invalid cache rate",
                inference_mode="server_api",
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
        tier_10k = report["scaling_sensitivity"][1]["architectures"]
        tier_50k = report["scaling_sensitivity"][2]["architectures"]

        # Edge webhook/anti-abuse transitions from $0 free tier at 1k to paid above 5k MAU
        self.assertEqual(
            tier_1k["static_cached_classical"]["monthly_edge_guard_webhook_usd"], 0.0
        )
        self.assertGreater(
            tier_10k["static_cached_classical"]["monthly_edge_guard_webhook_usd"], 0.0
        )
        self.assertGreater(
            tier_50k["live_llm_api_chain"]["monthly_infra_total_usd"],
            tier_1k["live_llm_api_chain"]["monthly_infra_total_usd"] * 20,
        )

        md = cm.format_cost_report_markdown(report)
        self.assertIn("Like-for-Like Architecture Comparison", md)
        self.assertIn("Edge Guard + Webhook", md)
        self.assertIn("Low-Cost Multimodal LLM API", md)
        self.assertIn("Donor-Only Net / Margin", md)
        self.assertIn("With-Match Net / Margin", md)

        raw_json = cm.format_cost_report_json(report)
        parsed = json.loads(raw_json)
        self.assertEqual(parsed["assumptions"]["mau"], 1000)
        self.assertEqual(len(parsed["architectures"]), 4)


if __name__ == "__main__":
    unittest.main()
