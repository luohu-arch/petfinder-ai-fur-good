#!/usr/bin/env python3
"""Per-1,000-MAU operating cost vs digital fundraising margin calculator.

Supports the PetFinder.my - AI Fur Good 10% Operating Cost & Margin rubric and
the $5,000 Budget Deployment Award with like-for-like architecture comparisons:
  1. Static-Cached Classical ML (client-side JS inference + edge webhook/guard)
  2. Serverless Classical API (managed container + DB + edge guard)
  3. Low-Cost Multimodal LLM API (budget/flash LLM sensitivity tier)
  4. Premium Multimodal LLM API Chain (high-cost live chain benchmark)

Reports donor-only margin (0% match) AND with-sponsor-match margin (charging
payment gateway fees on matched funds as well). Pure Python 3.9+ stdlib.
"""

from __future__ import annotations

import argparse
import json
import math
from dataclasses import asdict, dataclass
from typing import Any, Dict, List, Mapping, Optional, Sequence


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
    """Like-for-like cost model parameters for one deployment architecture."""

    key: str
    name: str
    description: str
    inference_mode: str  # "client_side" or "server_api"
    base_monthly_hosting_usd: float
    variable_hosting_per_1k_mau_usd: float
    edge_guard_base_usd: float = 0.0
    edge_guard_paid_base_usd: float = 5.0
    edge_guard_free_mau_cap: int = 5000
    edge_guard_per_1k_mau_usd: float = 0.20
    edge_guard_note: str = ""
    cache_hit_rate: Optional[float] = None
    cost_per_uncached_inference_usd: Optional[float] = None
    notes: str = ""

    def __post_init__(self) -> None:
        if self.inference_mode not in ("client_side", "server_api"):
            raise ValueError(f"Unsupported inference_mode: {self.inference_mode!r}")
        if self.base_monthly_hosting_usd < 0:
            raise ValueError("base_monthly_hosting_usd must be >= 0")
        if self.variable_hosting_per_1k_mau_usd < 0:
            raise ValueError("variable_hosting_per_1k_mau_usd must be >= 0")
        if self.edge_guard_base_usd < 0 or self.edge_guard_paid_base_usd < 0:
            raise ValueError("edge guard costs must be >= 0")
        if self.edge_guard_free_mau_cap < 0 or self.edge_guard_per_1k_mau_usd < 0:
            raise ValueError("edge guard scaling parameters must be >= 0")

        if self.inference_mode == "client_side":
            if self.cache_hit_rate is not None or self.cost_per_uncached_inference_usd is not None:
                raise ValueError(
                    "client_side architectures must leave cache_hit_rate and cost_per_uncached_inference_usd as None"
                )
        else:
            if self.cache_hit_rate is None or not (0.0 <= self.cache_hit_rate <= 1.0):
                raise ValueError("server_api cache_hit_rate must be in [0, 1]")
            if (
                self.cost_per_uncached_inference_usd is None
                or self.cost_per_uncached_inference_usd < 0
            ):
                raise ValueError("server_api cost_per_uncached_inference_usd must be >= 0")

    def compute_edge_guard_webhook_usd(self, mau: int) -> float:
        """Payment webhook + edge anti-abuse cost (explicitly modeling free-tier cap)."""
        if self.edge_guard_free_mau_cap > 0 and mau <= self.edge_guard_free_mau_cap:
            return self.edge_guard_base_usd
        excess_thousands = max(0.0, (mau - self.edge_guard_free_mau_cap) / 1000.0)
        return self.edge_guard_paid_base_usd + self.edge_guard_per_1k_mau_usd * excess_thousands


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
    """Returns 4 like-for-like architectures including low-cost & premium LLM tiers."""
    low_cost_llm_per_call = estimate_llm_inference_cost(
        input_tokens=1800,
        output_tokens=600,
        input_usd_per_1m=0.15,
        output_usd_per_1m=0.60,
        image_cost_usd=0.0002,
    )
    premium_llm_per_call = estimate_llm_inference_cost(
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
                "Static CDN + compact (<350 KB) exported classical ML weights "
                "(100% browser JS inference) + edge payment webhook & anti-abuse"
            ),
            inference_mode="client_side",
            base_monthly_hosting_usd=1.00,
            variable_hosting_per_1k_mau_usd=0.50,
            edge_guard_base_usd=0.00,
            edge_guard_paid_base_usd=5.00,
            edge_guard_free_mau_cap=5000,
            edge_guard_per_1k_mau_usd=0.20,
            edge_guard_note=(
                "$0 at 1,000 MAU assuming free-tier edge worker (e.g., Cloudflare "
                "Workers 100k req/day) + Turnstile for payment webhooks & per-IP "
                "sliding-window anti-abuse; switches to $5/mo paid plan above 5k MAU."
            ),
            notes="Client-side inference eliminates token-bill risk; targets Budget Deployment Award.",
        ),
        ArchitectureCostSpec(
            key="serverless_classical_api",
            name="Serverless Classical API (Mid-Tier)",
            description="Managed lightweight container + small DB + edge Turnstile/webhook",
            inference_mode="server_api",
            base_monthly_hosting_usd=8.00,
            variable_hosting_per_1k_mau_usd=4.00,
            edge_guard_base_usd=0.00,
            edge_guard_paid_base_usd=5.00,
            edge_guard_free_mau_cap=5000,
            edge_guard_per_1k_mau_usd=0.20,
            edge_guard_note="Payment webhook hosted inside container; free-tier Turnstile up to 5k MAU.",
            cache_hit_rate=0.50,
            cost_per_uncached_inference_usd=0.00005,
            notes="Low inference cost, but adds idle server overhead vs static CDN.",
        ),
        ArchitectureCostSpec(
            key="low_cost_llm_api",
            name="Low-Cost Multimodal LLM API (Budget LLM Sensitivity)",
            description=(
                "Per-request budget/flash vision + text LLM API ($0.15/$0.60 per 1M tokens) "
                "+ lightweight backend & edge webhook/anti-abuse"
            ),
            inference_mode="server_api",
            base_monthly_hosting_usd=5.00,
            variable_hosting_per_1k_mau_usd=1.00,
            edge_guard_base_usd=0.00,
            edge_guard_paid_base_usd=5.00,
            edge_guard_free_mau_cap=5000,
            edge_guard_per_1k_mau_usd=0.20,
            edge_guard_note="$0 free-tier edge guard + webhook up to 5k MAU; $5/mo paid plan above.",
            cache_hit_rate=0.30,
            cost_per_uncached_inference_usd=low_cost_llm_per_call,
            notes=(
                f"Sensitivity row for low-cost LLM tier (~${low_cost_llm_per_call:.5f}/uncached call); "
                "still scales linearly with traffic & abuse spikes."
            ),
        ),
        ArchitectureCostSpec(
            key="live_llm_api_chain",
            name="Premium Multimodal LLM API Chain (High-Cost Benchmark)",
            description=(
                "Per-request frontier vision + text LLM API ($2.50/$10 per 1M tokens) "
                "+ managed backend, payment webhook & Redis rate-limiter"
            ),
            inference_mode="server_api",
            base_monthly_hosting_usd=10.00,
            variable_hosting_per_1k_mau_usd=2.00,
            edge_guard_base_usd=5.00,
            edge_guard_paid_base_usd=5.00,
            edge_guard_free_mau_cap=0,
            edge_guard_per_1k_mau_usd=1.00,
            edge_guard_note="Managed Redis rate-limiter + webhook service ($5 base + $1/1k MAU).",
            cache_hit_rate=0.15,
            cost_per_uncached_inference_usd=premium_llm_per_call,
            notes=(
                f"Premium LLM chain (~${premium_llm_per_call:.4f}/uncached call); "
                "severe cost exposure under viral traffic or bot floods."
            ),
        ),
    ]


def evaluate_architecture(
    spec: ArchitectureCostSpec, config: UnitEconomicsConfig
) -> Dict[str, Any]:
    """Computes hosting, edge-guard/webhook, inference, donor-only & with-match margins."""
    mau_thousands = config.mau / 1000.0
    total_inferences = config.total_monthly_inferences

    monthly_hosting = (
        spec.base_monthly_hosting_usd
        + spec.variable_hosting_per_1k_mau_usd * mau_thousands
    )
    monthly_edge_guard_webhook = spec.compute_edge_guard_webhook_usd(config.mau)

    if spec.inference_mode == "client_side":
        uncached_inferences: Optional[float] = None
        monthly_inference = 0.0
    else:
        assert spec.cache_hit_rate is not None
        assert spec.cost_per_uncached_inference_usd is not None
        uncached_inferences = total_inferences * (1.0 - spec.cache_hit_rate)
        monthly_inference = uncached_inferences * spec.cost_per_uncached_inference_usd

    monthly_infra_total = (
        monthly_hosting + monthly_edge_guard_webhook + monthly_inference
    )
    infra_per_1k_mau = monthly_infra_total / mau_thousands

    expected_donors = config.mau * config.donor_conversion_rate
    gross_donations = expected_donors * config.avg_donation_usd
    donor_gateway_fee = (
        gross_donations * config.payment_fee_rate
        + expected_donors * config.payment_fee_fixed_usd
        if expected_donors > 0 and config.avg_donation_usd > 0
        else 0.0
    )

    # Sponsor match also incurs payment/settlement gateway fees (not treated as free)
    sponsor_match = gross_donations * config.sponsor_match_ratio
    sponsor_match_gateway_fee = (
        sponsor_match * config.payment_fee_rate + config.payment_fee_fixed_usd
        if sponsor_match > 0
        else 0.0
    )
    gross_with_match = gross_donations + sponsor_match
    total_gateway_fee_with_match = donor_gateway_fee + sponsor_match_gateway_fee

    net_donor_only = gross_donations - donor_gateway_fee - monthly_infra_total
    net_with_match = (
        gross_with_match - total_gateway_fee_with_match - monthly_infra_total
    )

    if gross_donations > 0:
        infra_pct_donor_only: Optional[float] = (
            monthly_infra_total / gross_donations
        ) * 100.0
        net_margin_donor_only_pct: Optional[float] = (
            net_donor_only / gross_donations
        ) * 100.0
    else:
        infra_pct_donor_only = None
        net_margin_donor_only_pct = None

    if gross_with_match > 0:
        infra_pct_with_match: Optional[float] = (
            monthly_infra_total / gross_with_match
        ) * 100.0
        net_margin_with_match_pct: Optional[float] = (
            net_with_match / gross_with_match
        ) * 100.0
    else:
        infra_pct_with_match = None
        net_margin_with_match_pct = None

    # Break-even donors (donor-only vs with-match, both net of payment fees)
    net_per_donor_no_match = (
        config.avg_donation_usd * (1.0 - config.payment_fee_rate)
        - config.payment_fee_fixed_usd
    )
    if net_per_donor_no_match > 0:
        break_even_donors_no_match: Optional[int] = math.ceil(
            monthly_infra_total / net_per_donor_no_match
        )
    else:
        break_even_donors_no_match = None

    net_per_donor_with_match = (
        config.avg_donation_usd
        * (1.0 + config.sponsor_match_ratio)
        * (1.0 - config.payment_fee_rate)
        - config.payment_fee_fixed_usd
    )
    if net_per_donor_with_match > 0:
        extra_match_fixed = config.payment_fee_fixed_usd if config.sponsor_match_ratio > 0 else 0.0
        break_even_donors_with_match: Optional[int] = math.ceil(
            (monthly_infra_total + extra_match_fixed) / net_per_donor_with_match
        )
    else:
        break_even_donors_with_match = None

    result: Dict[str, Any] = {
        "key": spec.key,
        "name": spec.name,
        "description": spec.description,
        "inference_mode": spec.inference_mode,
        "edge_guard_note": spec.edge_guard_note,
        "notes": spec.notes,
        "mau": config.mau,
        "total_inferences": round(total_inferences, 2),
        "monthly_hosting_usd": round(monthly_hosting, 4),
        "monthly_edge_guard_webhook_usd": round(monthly_edge_guard_webhook, 4),
        "monthly_inference_usd": round(monthly_inference, 4),
        "monthly_infra_total_usd": round(monthly_infra_total, 4),
        "infra_cost_per_1k_mau_usd": round(infra_per_1k_mau, 4),
        "expected_donors": round(expected_donors, 2),
        # Conservative donor-only (0% match) figures
        "gross_donations_usd": round(gross_donations, 2),
        "donor_payment_processing_usd": round(donor_gateway_fee, 2),
        "net_to_shelters_donor_only_usd": round(net_donor_only, 2),
        "infra_cost_pct_donor_only": (
            round(infra_pct_donor_only, 2) if infra_pct_donor_only is not None else None
        ),
        "net_margin_donor_only_pct": (
            round(net_margin_donor_only_pct, 2)
            if net_margin_donor_only_pct is not None
            else None
        ),
        "break_even_donors_no_match": break_even_donors_no_match,
        # Optional sponsor-match figures (charging gateway fees on matched funds too)
        "sponsor_match_usd": round(sponsor_match, 2),
        "sponsor_match_payment_processing_usd": round(sponsor_match_gateway_fee, 2),
        "gross_fundraising_with_match_usd": round(gross_with_match, 2),
        "total_payment_processing_with_match_usd": round(
            total_gateway_fee_with_match, 2
        ),
        "net_to_shelters_with_match_usd": round(net_with_match, 2),
        "infra_cost_pct_with_match": (
            round(infra_pct_with_match, 2) if infra_pct_with_match is not None else None
        ),
        "net_margin_with_match_pct": (
            round(net_margin_with_match_pct, 2)
            if net_margin_with_match_pct is not None
            else None
        ),
        "break_even_donors_with_match": break_even_donors_with_match,
        # Canonical summary aliases (defaulting to conservative donor-only numbers)
        "gross_fundraising_usd": round(gross_donations, 2),
        "payment_processing_usd": round(donor_gateway_fee, 2),
        "net_to_shelters_usd": round(net_donor_only, 2),
        "infra_cost_pct_of_gross": (
            round(infra_pct_donor_only, 2) if infra_pct_donor_only is not None else None
        ),
        "net_margin_pct": (
            round(net_margin_donor_only_pct, 2)
            if net_margin_donor_only_pct is not None
            else None
        ),
        "break_even_donors": break_even_donors_no_match,
    }
    if spec.inference_mode == "server_api":
        result["cache_hit_rate"] = spec.cache_hit_rate
        result["uncached_inferences"] = round(uncached_inferences or 0.0, 2)
        result["cost_per_uncached_inference_usd"] = round(
            spec.cost_per_uncached_inference_usd or 0.0, 6
        )
    return result


def compare_architectures(
    config: Optional[UnitEconomicsConfig] = None,
    architectures: Optional[Sequence[ArchitectureCostSpec]] = None,
    scale_tiers: Sequence[int] = (1000, 10000, 50000),
) -> Dict[str, Any]:
    """Evaluates all architectures and computes savings vs both low-cost and premium LLM."""
    cfg = config or UnitEconomicsConfig()
    specs = list(architectures) if architectures is not None else default_architectures()
    if not specs:
        raise ValueError("At least one ArchitectureCostSpec is required.")

    results = [evaluate_architecture(spec, cfg) for spec in specs]
    by_key = {item["key"]: item for item in results}
    target_ref = by_key.get("static_cached_classical", results[0])
    llm_ref = by_key.get("live_llm_api_chain", results[-1])
    low_llm_ref = by_key.get("low_cost_llm_api")

    target_cost = target_ref["monthly_infra_total_usd"]
    llm_cost = llm_ref["monthly_infra_total_usd"]
    savings_usd = round(llm_cost - target_cost, 4)
    savings_pct = round((savings_usd / llm_cost) * 100.0, 2) if llm_cost > 0 else 0.0

    summary: Dict[str, Any] = {
        "target_key": target_ref["key"],
        "baseline_key": llm_ref["key"],
        "monthly_savings_usd": savings_usd,
        "monthly_savings_pct": savings_pct,
    }
    if low_llm_ref is not None:
        low_cost = low_llm_ref["monthly_infra_total_usd"]
        low_savings = round(low_cost - target_cost, 4)
        low_pct = round((low_savings / low_cost) * 100.0, 2) if low_cost > 0 else 0.0
        summary["low_cost_llm_key"] = low_llm_ref["key"]
        summary["monthly_savings_vs_low_cost_llm_usd"] = low_savings
        summary["monthly_savings_vs_low_cost_llm_pct"] = low_pct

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
                "monthly_edge_guard_webhook_usd": evaluated[
                    "monthly_edge_guard_webhook_usd"
                ],
                "infra_cost_per_1k_mau_usd": evaluated["infra_cost_per_1k_mau_usd"],
                "net_margin_donor_only_pct": evaluated["net_margin_donor_only_pct"],
                "net_margin_with_match_pct": evaluated["net_margin_with_match_pct"],
            }
        scaling_rows.append(tier_entry)

    return {
        "assumptions": asdict(cfg),
        "simulated_economics_notice": (
            "Donation conversion, sponsor-match, payment-gateway fees (charged on "
            "both donor pledges and matched funds), and free-tier edge webhook/anti-abuse "
            "quotas ($0 at 1,000 MAU, paid plan above 5,000 MAU) are transparent simulated "
            "unit-economics assumptions for rubric analysis."
        ),
        "architectures": results,
        "target_vs_llm_summary": summary,
        "scaling_sensitivity": scaling_rows,
    }


def _fmt_pct(value: Optional[float]) -> str:
    return f"{value:.2f}%" if value is not None else "N/A"


def _fmt_int(value: Optional[int]) -> str:
    return str(value) if value is not None else "Unreachable"


def format_cost_report_markdown(report: Mapping[str, Any]) -> str:
    """Formats the like-for-like cost & margin comparison as Writeup-ready Markdown."""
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
        f"${cfg['avg_donation_usd']:.2f} avg digital care pledge (0% match baseline + "
        f"{cfg['sponsor_match_ratio'] * 100:.0f}% optional sponsor match sensitivity)",
        f"- **Simulated Payment Gateway Fee**: {cfg['payment_fee_rate'] * 100:.2f}% + "
        f"${cfg['payment_fee_fixed_usd']:.2f} per transaction (applied to both donor pledges and sponsor match)",
        "",
        "## Like-for-Like Architecture Comparison",
        "",
        "| Architecture | Hosting | Edge Guard + Webhook | Inference | Total Infra | Cost / 1k MAU | Donor-Only Net / Margin | With-Match Net / Margin | Break-Even Donors (No Match) |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]

    for row in report["architectures"]:
        lines.append(
            f"| {row['name']} "
            f"| ${row['monthly_hosting_usd']:.2f} "
            f"| ${row['monthly_edge_guard_webhook_usd']:.2f} "
            f"| ${row['monthly_inference_usd']:.2f} "
            f"| ${row['monthly_infra_total_usd']:.2f} "
            f"| ${row['infra_cost_per_1k_mau_usd']:.2f} "
            f"| ${row['net_to_shelters_donor_only_usd']:.2f} ({_fmt_pct(row['net_margin_donor_only_pct'])}) "
            f"| ${row['net_to_shelters_with_match_usd']:.2f} ({_fmt_pct(row['net_margin_with_match_pct'])}) "
            f"| {_fmt_int(row['break_even_donors_no_match'])} |"
        )

    summary = report["target_vs_llm_summary"]
    lines.extend(
        [
            "",
            "## Budget Deployment Advantage",
            "",
            f"- vs **Premium LLM Chain** (`{summary['baseline_key']}`): saves "
            f"**${summary['monthly_savings_usd']:.2f}/month ({summary['monthly_savings_pct']:.2f}% reduction)** at {cfg['mau']:,} MAU.",
        ]
    )
    if "monthly_savings_vs_low_cost_llm_usd" in summary:
        lines.append(
            f"- vs **Low-Cost LLM Tier** (`{summary['low_cost_llm_key']}`): saves "
            f"**${summary['monthly_savings_vs_low_cost_llm_usd']:.2f}/month "
            f"({summary['monthly_savings_vs_low_cost_llm_pct']:.2f}% reduction)** at {cfg['mau']:,} MAU "
            "while eliminating per-request token billing risk."
        )

    if report["scaling_sensitivity"]:
        lines.extend(
            [
                "",
                "## Scaling Sensitivity (Monthly Infrastructure Cost Incl. Edge Webhook + Anti-Abuse)",
                "",
                "| MAU Tier | Static-Cached Classical | Serverless Classical API | Low-Cost LLM API | Premium LLM API Chain |",
                "|---:|---:|---:|---:|---:|",
            ]
        )
        for tier in report["scaling_sensitivity"]:
            arches = tier["architectures"]
            c_static = arches.get("static_cached_classical", {}).get("monthly_infra_total_usd", 0.0)
            c_serv = arches.get("serverless_classical_api", {}).get("monthly_infra_total_usd", 0.0)
            c_low = arches.get("low_cost_llm_api", {}).get("monthly_infra_total_usd", 0.0)
            c_llm = arches.get("live_llm_api_chain", {}).get("monthly_infra_total_usd", 0.0)
            lines.append(
                f"| {tier['mau']:,} | ${c_static:.2f} | ${c_serv:.2f} | ${c_low:.2f} | ${c_llm:.2f} |"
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
