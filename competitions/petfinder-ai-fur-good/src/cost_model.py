#!/usr/bin/env python3
"""Per-1,000-MAU operating cost vs digital fundraising margin calculator.

Supports the PetFinder.my - AI Fur Good 10% Operating Cost & Margin rubric and
the $5,000 Budget Deployment Award by comparing:
  1. Static-Cached Classical ML (static CDN + client-side linear weights)
  2. Serverless Classical API (managed container + DB)
  3. Live Per-Request Multimodal LLM API Chain (anti-pattern benchmark)

Pure Python 3.9+ standard library; zero network calls.
"""

from __future__ import annotations

import argparse
import json
import math
from dataclasses import asdict, dataclass
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple


@dataclass(frozen=True)
class UnitEconomicsConfig:
    """Configurable monthly traffic and simulated digital fundraising parameters."""

    mau: int = 1000
    sessions_per_mau: float = 2.5
    inferences_per_session: float = 3.0
    donor_conversion_rate: float = 0.025
    avg_donation_usd: float = 12.0
    sponsor_match_ratio: float = 0.15
    payment_fee_rate: float = 0.029
    payment_fee_fixed_usd: float = 0.30

    def __post_init__(self) -> None:
        if self.mau <= 0:
            raise ValueError(f"mau must be > 0, got {self.mau}")
        if self.sessions_per_mau < 0:
            raise ValueError("sessions_per_mau must be >= 0")
        if self.inferences_per_session < 0:
            raise ValueError("inferences_per_session must be >= 0")
        if not (0.0 <= self.donor_conversion_rate <= 1.0):
            raise ValueError("donor_conversion_rate must be in [0, 1]")
        if self.avg_donation_usd < 0:
            raise ValueError("avg_donation_usd must be >= 0")
        if self.sponsor_match_ratio < 0:
            raise ValueError("sponsor_match_ratio must be >= 0")
        if not (0.0 <= self.payment_fee_rate < 1.0):
            raise ValueError("payment_fee_rate must be in [0, 1)")
        if self.payment_fee_fixed_usd < 0:
            raise ValueError("payment_fee_fixed_usd must be >= 0")

    @property
    def total_monthly_inferences(self) -> float:
        return self.mau * self.sessions_per_mau * self.inferences_per_session


@dataclass(frozen=True)
class ArchitectureCostSpec:
    """Cost model parameters for one deployment architecture."""

    key: str
    name: str
    description: str
    base_monthly_hosting_usd: float
    variable_hosting_per_1k_mau_usd: float
    cache_hit_rate: float
    cost_per_uncached_inference_usd: float
    notes: str = ""

    def __post_init__(self) -> None:
        if self.base_monthly_hosting_usd < 0:
            raise ValueError("base_monthly_hosting_usd must be >= 0")
        if self.variable_hosting_per_1k_mau_usd < 0:
            raise ValueError("variable_hosting_per_1k_mau_usd must be >= 0")
        if not (0.0 <= self.cache_hit_rate <= 1.0):
            raise ValueError("cache_hit_rate must be in [0, 1]")
        if self.cost_per_uncached_inference_usd < 0:
            raise ValueError("cost_per_uncached_inference_usd must be >= 0")


def estimate_llm_inference_cost(
    input_tokens: int = 1800,
    output_tokens: int = 600,
    input_usd_per_1m: float = 2.50,
    output_usd_per_1m: float = 10.00,
    image_cost_usd: float = 0.0025,
) -> float:
    """Calculates transparent per-request multimodal LLM inference cost in USD."""
    if min(input_tokens, output_tokens) < 0:
        raise ValueError("Token counts must be >= 0")
    if min(input_usd_per_1m, output_usd_per_1m, image_cost_usd) < 0:
        raise ValueError("Token and image prices must be >= 0")
    return (
        (input_tokens / 1_000_000.0) * input_usd_per_1m
        + (output_tokens / 1_000_000.0) * output_usd_per_1m
        + image_cost_usd
    )


def default_architectures() -> List[ArchitectureCostSpec]:
    """Returns default architectures comparing static-cached classical vs LLM API."""
    llm_per_call = estimate_llm_inference_cost(
        input_tokens=1800,
        output_tokens=600,
        input_usd_per_1m=2.50,
        output_usd_per_1m=10.00,
        image_cost_usd=0.0025,
    )
    return [
        ArchitectureCostSpec(
            key="static_cached_classical",
            name="Static-Cached Classical ML (Target)",
            description=(
                "Static CDN + <50 KB exported classical linear weights "
                "(client-side JS inference + pre-cached JSON cohort benchmarks)"
            ),
            base_monthly_hosting_usd=1.00,
            variable_hosting_per_1k_mau_usd=0.50,
            cache_hit_rate=0.85,
            cost_per_uncached_inference_usd=0.000001,
            notes="Immune to token-bill spikes; targets Budget Deployment Award.",
        ),
        ArchitectureCostSpec(
            key="serverless_classical_api",
            name="Serverless Classical API (Mid-Tier)",
            description="Managed lightweight container + small Postgres/object store",
            base_monthly_hosting_usd=8.00,
            variable_hosting_per_1k_mau_usd=4.00,
            cache_hit_rate=0.50,
            cost_per_uncached_inference_usd=0.00005,
            notes="Reasonable cost, but adds idle server overhead vs static CDN.",
        ),
        ArchitectureCostSpec(
            key="live_llm_api_chain",
            name="Live Multimodal LLM API Chain (Anti-Pattern)",
            description=(
                "Per-request vision + text LLM API scoring & copywriting "
                "+ managed rate-limiting backend"
            ),
            base_monthly_hosting_usd=15.00,
            variable_hosting_per_1k_mau_usd=3.00,
            cache_hit_rate=0.15,
            cost_per_uncached_inference_usd=llm_per_call,
            notes=(
                "Scales linearly with traffic & bot abuse; "
                f"~${llm_per_call:.4f}/uncached call."
            ),
        ),
    ]


def evaluate_architecture(
    spec: ArchitectureCostSpec, config: UnitEconomicsConfig
) -> Dict[str, Any]:
    """Computes monthly hosting, inference, fundraising, margin, and break-even."""
    mau_thousands = config.mau / 1000.0
    total_inferences = config.total_monthly_inferences
    uncached_inferences = total_inferences * (1.0 - spec.cache_hit_rate)

    monthly_hosting = (
        spec.base_monthly_hosting_usd
        + spec.variable_hosting_per_1k_mau_usd * mau_thousands
    )
    monthly_inference = uncached_inferences * spec.cost_per_uncached_inference_usd
    monthly_infra_total = monthly_hosting + monthly_inference
    infra_per_1k_mau = monthly_infra_total / mau_thousands

    expected_donors = config.mau * config.donor_conversion_rate
    gross_donations = expected_donors * config.avg_donation_usd
    sponsor_match = gross_donations * config.sponsor_match_ratio
    gross_fundraising = gross_donations + sponsor_match

    payment_processing = (
        gross_donations * config.payment_fee_rate
        + expected_donors * config.payment_fee_fixed_usd
        if expected_donors > 0 and config.avg_donation_usd > 0
        else 0.0
    )

    net_to_shelters = gross_fundraising - payment_processing - monthly_infra_total

    if gross_fundraising > 0:
        infra_pct_of_gross: Optional[float] = (
            monthly_infra_total / gross_fundraising
        ) * 100.0
        net_margin_pct: Optional[float] = (net_to_shelters / gross_fundraising) * 100.0
    else:
        infra_pct_of_gross = None
        net_margin_pct = None

    # Net contribution per single donor (including optional sponsor match)
    net_contribution_per_donor = (
        config.avg_donation_usd * (1.0 + config.sponsor_match_ratio - config.payment_fee_rate)
        - config.payment_fee_fixed_usd
    )
    if net_contribution_per_donor > 0:
        break_even_donors: Optional[int] = math.ceil(
            monthly_infra_total / net_contribution_per_donor
        )
    else:
        break_even_donors = None

    return {
        "key": spec.key,
        "name": spec.name,
        "description": spec.description,
        "notes": spec.notes,
        "mau": config.mau,
        "total_inferences": round(total_inferences, 2),
        "uncached_inferences": round(uncached_inferences, 2),
        "monthly_hosting_usd": round(monthly_hosting, 4),
        "monthly_inference_usd": round(monthly_inference, 4),
        "monthly_infra_total_usd": round(monthly_infra_total, 4),
        "infra_cost_per_1k_mau_usd": round(infra_per_1k_mau, 4),
        "expected_donors": round(expected_donors, 2),
        "gross_donations_usd": round(gross_donations, 2),
        "sponsor_match_usd": round(sponsor_match, 2),
        "gross_fundraising_usd": round(gross_fundraising, 2),
        "payment_processing_usd": round(payment_processing, 2),
        "net_to_shelters_usd": round(net_to_shelters, 2),
        "infra_cost_pct_of_gross": (
            round(infra_pct_of_gross, 2) if infra_pct_of_gross is not None else None
        ),
        "net_margin_pct": (
            round(net_margin_pct, 2) if net_margin_pct is not None else None
        ),
        "break_even_donors": break_even_donors,
    }


def compare_architectures(
    config: Optional[UnitEconomicsConfig] = None,
    architectures: Optional[Sequence[ArchitectureCostSpec]] = None,
    scale_tiers: Sequence[int] = (1000, 10000, 50000),
) -> Dict[str, Any]:
    """Evaluates all architectures and computes savings vs live LLM baseline."""
    cfg = config or UnitEconomicsConfig()
    specs = list(architectures) if architectures is not None else default_architectures()
    if not specs:
        raise ValueError("At least one ArchitectureCostSpec is required.")

    results = [evaluate_architecture(spec, cfg) for spec in specs]
    llm_ref = next(
        (item for item in results if item["key"] == "live_llm_api_chain"),
        results[-1],
    )
    target_ref = next(
        (item for item in results if item["key"] == "static_cached_classical"),
        results[0],
    )

    llm_cost = llm_ref["monthly_infra_total_usd"]
    target_cost = target_ref["monthly_infra_total_usd"]
    savings_usd = round(llm_cost - target_cost, 4)
    savings_pct = (
        round((savings_usd / llm_cost) * 100.0, 2) if llm_cost > 0 else 0.0
    )

    scaling_rows: List[Dict[str, Any]] = []
    for tier_mau in scale_tiers:
        if tier_mau <= 0:
            continue
        tier_cfg = UnitEconomicsConfig(
            mau=tier_mau,
            sessions_per_mau=cfg.sessions_per_mau,
            inferences_per_session=cfg.inferences_per_session,
            donor_conversion_rate=cfg.donor_conversion_rate,
            avg_donation_usd=cfg.avg_donation_usd,
            sponsor_match_ratio=cfg.sponsor_match_ratio,
            payment_fee_rate=cfg.payment_fee_rate,
            payment_fee_fixed_usd=cfg.payment_fee_fixed_usd,
        )
        tier_entry: Dict[str, Any] = {"mau": tier_mau, "architectures": {}}
        for spec in specs:
            evaluated = evaluate_architecture(spec, tier_cfg)
            tier_entry["architectures"][spec.key] = {
                "monthly_infra_total_usd": evaluated["monthly_infra_total_usd"],
                "infra_cost_per_1k_mau_usd": evaluated["infra_cost_per_1k_mau_usd"],
                "net_margin_pct": evaluated["net_margin_pct"],
            }
        scaling_rows.append(tier_entry)

    return {
        "assumptions": asdict(cfg),
        "simulated_economics_notice": (
            "Donation conversion, sponsor-match, and payment-gateway figures "
            "are transparent simulated unit-economics assumptions for rubric analysis."
        ),
        "architectures": results,
        "target_vs_llm_summary": {
            "target_key": target_ref["key"],
            "baseline_key": llm_ref["key"],
            "monthly_savings_usd": savings_usd,
            "monthly_savings_pct": savings_pct,
        },
        "scaling_sensitivity": scaling_rows,
    }


def _fmt_pct(value: Optional[float]) -> str:
    return f"{value:.2f}%" if value is not None else "N/A"


def _fmt_int(value: Optional[int]) -> str:
    return str(value) if value is not None else "Unreachable"


def format_cost_report_markdown(report: Mapping[str, Any]) -> str:
    """Formats the cost-vs-margin comparison as Writeup-ready Markdown."""
    cfg = report["assumptions"]
    lines: List[str] = [
        "# Operating Cost & Fundraising Margin Model (Per 1,000 MAU)",
        "",
        f"> **Notice**: {report['simulated_economics_notice']}",
        "",
        "## Modeling Assumptions",
        "",
        f"- **Monthly Active Users (MAU)**: {cfg['mau']:,}",
        f"- **Traffic Intensity**: {cfg['sessions_per_mau']} sessions/MAU x "
        f"{cfg['inferences_per_session']} inferences/session = "
        f"{cfg['mau'] * cfg['sessions_per_mau'] * cfg['inferences_per_session']:,.0f} monthly inferences",
        f"- **Simulated Donor Funnel**: {cfg['donor_conversion_rate'] * 100:.2f}% conversion, "
        f"${cfg['avg_donation_usd']:.2f} avg digital care pledge, "
        f"{cfg['sponsor_match_ratio'] * 100:.0f}% optional sponsor match",
        f"- **Simulated Payment Gateway Fee**: {cfg['payment_fee_rate'] * 100:.2f}% + "
        f"${cfg['payment_fee_fixed_usd']:.2f} per transaction",
        "",
        "## Architecture Comparison",
        "",
        "| Architecture | Hosting/mo | Inference/mo | Total Infra/mo | Cost / 1k MAU | Gross Raised | Net to Shelters | Infra % Gross | Net Margin | Break-Even Donors |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]

    for row in report["architectures"]:
        lines.append(
            f"| {row['name']} "
            f"| ${row['monthly_hosting_usd']:.2f} "
            f"| ${row['monthly_inference_usd']:.2f} "
            f"| ${row['monthly_infra_total_usd']:.2f} "
            f"| ${row['infra_cost_per_1k_mau_usd']:.2f} "
            f"| ${row['gross_fundraising_usd']:.2f} "
            f"| ${row['net_to_shelters_usd']:.2f} "
            f"| {_fmt_pct(row['infra_cost_pct_of_gross'])} "
            f"| {_fmt_pct(row['net_margin_pct'])} "
            f"| {_fmt_int(row['break_even_donors'])} |"
        )

    summary = report["target_vs_llm_summary"]
    lines.extend(
        [
            "",
            "## Budget Deployment Advantage",
            "",
            f"- Choosing `{summary['target_key']}` over `{summary['baseline_key']}` "
            f"saves **${summary['monthly_savings_usd']:.2f}/month "
            f"({summary['monthly_savings_pct']:.2f}% infrastructure cost reduction)** "
            f"at {cfg['mau']:,} MAU.",
        ]
    )

    if report["scaling_sensitivity"]:
        lines.extend(
            [
                "",
                "## Scaling Sensitivity (Monthly Infrastructure Cost)",
                "",
                "| MAU Tier | Static-Cached Classical | Serverless Classical API | Live LLM API Chain |",
                "|---:|---:|---:|---:|",
            ]
        )
        for tier in report["scaling_sensitivity"]:
            arches = tier["architectures"]
            c_static = arches.get("static_cached_classical", {}).get("monthly_infra_total_usd", 0.0)
            c_serv = arches.get("serverless_classical_api", {}).get("monthly_infra_total_usd", 0.0)
            c_llm = arches.get("live_llm_api_chain", {}).get("monthly_infra_total_usd", 0.0)
            lines.append(
                f"| {tier['mau']:,} | ${c_static:.2f} | ${c_serv:.2f} | ${c_llm:.2f} |"
            )

    return "\n".join(lines)


def format_cost_report_json(report: Mapping[str, Any]) -> str:
    return json.dumps(report, indent=2, sort_keys=False)


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Calculate 1,000-MAU operating cost vs digital fundraising margin."
    )
    parser.add_argument("--mau", type=int, default=1000, help="Monthly Active Users.")
    parser.add_argument("--sessions", type=float, default=2.5, help="Sessions per MAU.")
    parser.add_argument("--inferences", type=float, default=3.0, help="Inferences per session.")
    parser.add_argument(
        "--conversion", type=float, default=0.025, help="Monthly donor conversion rate (0..1)."
    )
    parser.add_argument(
        "--avg-donation", type=float, default=12.0, help="Average digital donation (USD)."
    )
    parser.add_argument(
        "--sponsor-match", type=float, default=0.15, help="Sponsor match ratio (e.g., 0.15)."
    )
    parser.add_argument(
        "--format",
        choices=("markdown", "json"),
        default="markdown",
        help="Output format.",
    )
    args = parser.parse_args(argv)

    config = UnitEconomicsConfig(
        mau=args.mau,
        sessions_per_mau=args.sessions,
        inferences_per_session=args.inferences,
        donor_conversion_rate=args.conversion,
        avg_donation_usd=args.avg_donation,
        sponsor_match_ratio=args.sponsor_match,
    )
    report = compare_architectures(config)
    if args.format == "json":
        print(format_cost_report_json(report))
    else:
        print(format_cost_report_markdown(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
