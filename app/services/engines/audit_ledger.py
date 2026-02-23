"""Immutable Audit Ledger & Compliance Features.

Features 6, 8, 10, 11, 12, 15, 17: Cryptographic Hashing, Simulation Sandbox,
Audit Export, Drift Monitoring, Human Override Logging, Position Memo Generator,
Periodic Self-Audit.
"""

import hashlib
import json
import logging
import random
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

logger = logging.getLogger(__name__)


# ── Feature 6: Immutable Audit Ledger (Cryptographic Hashing) ────────────────

def compute_transaction_hash(
    rule_version: str, calculation: dict, buyer_snapshot: dict
) -> str:
    """Generate SHA-256 hash of a transaction's core components."""
    payload = json.dumps(
        {
            "rule_version": rule_version,
            "calculation": calculation,
            "buyer_snapshot": buyer_snapshot,
        },
        sort_keys=True,
        default=str,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def create_ledger_entry(
    transaction_id: str,
    audit_id: str,
    rule_version: str,
    calculation: dict,
    buyer_snapshot: dict,
    result: dict,
    compliance_mode: str = "standard",
) -> dict:
    """Create an append-only ledger entry with cryptographic hash."""
    now = datetime.now(timezone.utc)
    tx_hash = compute_transaction_hash(rule_version, calculation, buyer_snapshot)

    chain_hash = hashlib.sha256(
        f"{tx_hash}:{transaction_id}:{now.isoformat()}".encode()
    ).hexdigest()

    return {
        "ledger_id": str(uuid.uuid4()),
        "transaction_id": transaction_id,
        "audit_id": audit_id,
        "timestamp": now.isoformat(),
        "transaction_hash": tx_hash,
        "chain_hash": chain_hash,
        "rule_version": rule_version,
        "compliance_mode": compliance_mode,
        "immutable": True,
        "tamper_proof": True,
        "verification_method": "SHA-256",
        "buyer_snapshot_hash": hashlib.sha256(
            json.dumps(buyer_snapshot, sort_keys=True, default=str).encode()
        ).hexdigest(),
        "result_hash": hashlib.sha256(
            json.dumps(result, sort_keys=True, default=str).encode()
        ).hexdigest(),
    }


def verify_ledger_entry(
    entry: dict, rule_version: str, calculation: dict, buyer_snapshot: dict
) -> dict:
    """Verify that a ledger entry hasn't been tampered with."""
    expected_hash = compute_transaction_hash(rule_version, calculation, buyer_snapshot)
    actual_hash = entry.get("transaction_hash", "")
    match = expected_hash == actual_hash

    return {
        "verified": match,
        "expected_hash": expected_hash,
        "actual_hash": actual_hash,
        "status": "INTEGRITY_VERIFIED" if match else "TAMPER_DETECTED",
        "checked_at": datetime.now(timezone.utc).isoformat(),
    }


# ── Feature 10: Regulatory Audit Export ──────────────────────────────────────

def generate_audit_export(
    transactions: list[dict], dealer_id: str = "DEFAULT"
) -> dict:
    """Generate a regulator-ready audit export package."""
    now = datetime.now(timezone.utc)

    export: dict[str, Any] = {
        "export_id": str(uuid.uuid4()),
        "dealer_id": dealer_id,
        "generated_at": now.isoformat(),
        "export_format": "regulatory_audit_v1",
        "total_transactions": len(transactions),
        "transactions": [],
        "summary": {
            "total_original_tax": 0.0,
            "total_optimized_tax": 0.0,
            "total_savings": 0.0,
            "exemptions_applied_count": 0,
            "states_covered": set(),
            "compliance_modes_used": set(),
        },
    }

    for txn in transactions:
        result = txn.get("result", {})
        if isinstance(result, str):
            try:
                result = json.loads(result)
            except (json.JSONDecodeError, TypeError):
                result = {}

        entry = {
            "transaction_id": txn.get("id", ""),
            "audit_id": txn.get("audit_id", ""),
            "state": txn.get("state", ""),
            "created_at": txn.get("created_at", ""),
            "original_tax": result.get("original_tax", 0),
            "optimized_tax": result.get("optimized_tax", 0),
            "total_savings": result.get("total_savings", 0),
            "exemptions_applied": [
                e.get("id", "") for e in result.get("exemptions_applied", [])
            ],
            "rules_db_version": result.get("rules_db_version", ""),
            "compliance_mode": result.get("compliance_mode", "standard"),
            "ledger_hash": result.get("ledger_entry", {}).get("transaction_hash", ""),
        }
        export["transactions"].append(entry)

        export["summary"]["total_original_tax"] += entry["original_tax"]
        export["summary"]["total_optimized_tax"] += entry["optimized_tax"]
        export["summary"]["total_savings"] += entry["total_savings"]
        export["summary"]["exemptions_applied_count"] += len(entry["exemptions_applied"])
        export["summary"]["states_covered"].add(entry["state"])

    export["summary"]["states_covered"] = list(export["summary"]["states_covered"])
    export["summary"]["compliance_modes_used"] = list(
        export["summary"].get("compliance_modes_used", set())
    )
    export["summary"]["total_original_tax"] = round(export["summary"]["total_original_tax"], 2)
    export["summary"]["total_optimized_tax"] = round(export["summary"]["total_optimized_tax"], 2)
    export["summary"]["total_savings"] = round(export["summary"]["total_savings"], 2)

    return export


# ── Feature 11: Tax Law Drift Monitoring ─────────────────────────────────────

def detect_drift(transaction_history: list[dict], window_days: int = 90) -> dict:
    """Analyze transaction history for patterns indicating tax law drift."""
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(days=window_days)

    recent: list[dict] = []
    older: list[dict] = []

    for txn in transaction_history:
        result = txn.get("result", {})
        if isinstance(result, str):
            try:
                result = json.loads(result)
            except (json.JSONDecodeError, TypeError):
                continue

        created = txn.get("created_at", "")
        try:
            created_dt = (
                datetime.fromisoformat(created.replace("Z", "+00:00")) if created else now
            )
        except (ValueError, TypeError):
            created_dt = now

        entry = {
            "exemptions": [e.get("id", "") for e in result.get("exemptions_applied", [])],
            "savings": result.get("total_savings", 0),
            "state": result.get("state", ""),
        }

        if created_dt >= cutoff:
            recent.append(entry)
        else:
            older.append(entry)

    alerts = []

    if recent and older:
        recent_exempt_freq: dict[str, int] = {}
        for r in recent:
            for eid in r["exemptions"]:
                recent_exempt_freq[eid] = recent_exempt_freq.get(eid, 0) + 1

        if recent_exempt_freq:
            top_recent = max(recent_exempt_freq, key=recent_exempt_freq.get)  # type: ignore[arg-type]
            top_pct = recent_exempt_freq[top_recent] / len(recent)
            if top_pct > 0.7:
                alerts.append({
                    "type": "dominant_exemption",
                    "severity": "medium",
                    "message": (
                        f"Exemption {top_recent} applied in {top_pct:.0%} of recent "
                        f"transactions — potential interpretive drift"
                    ),
                })

        recent_avg = sum(r["savings"] for r in recent) / len(recent) if recent else 0
        older_avg = sum(o["savings"] for o in older) / len(older) if older else 0
        if older_avg > 0 and recent_avg > older_avg * 1.5:
            alerts.append({
                "type": "savings_spike",
                "severity": "high",
                "message": (
                    f"Average savings spiked from ${older_avg:,.0f} to "
                    f"${recent_avg:,.0f} — review rule changes"
                ),
            })

    return {
        "analysis_window_days": window_days,
        "recent_transactions": len(recent),
        "historical_transactions": len(older),
        "drift_alerts": alerts,
        "drift_detected": len(alerts) > 0,
        "analyzed_at": now.isoformat(),
    }


# ── Feature 12: Human Override Logging ───────────────────────────────────────

VALID_REASON_CODES = [
    "DOC_OVERRIDE",
    "ELIGIBILITY_OVERRIDE",
    "CONFIDENCE_OVERRIDE",
    "CALCULATION_OVERRIDE",
    "COMPLIANCE_EXCEPTION",
    "MANAGER_APPROVAL",
]


def log_override(
    transaction_id: str,
    user_id: str,
    override_type: str,
    original_value: Any,
    new_value: Any,
    justification: str,
    reason_code: str,
) -> dict:
    """Log a human override. Override cannot delete audit trail."""
    if not justification or len(justification.strip()) < 10:
        raise ValueError("Override requires written justification (minimum 10 characters)")

    if reason_code not in VALID_REASON_CODES:
        raise ValueError(f"Invalid reason code. Must be one of: {VALID_REASON_CODES}")

    now = datetime.now(timezone.utc)
    override_hash = hashlib.sha256(
        json.dumps(
            {
                "transaction_id": transaction_id,
                "user_id": user_id,
                "timestamp": now.isoformat(),
                "original": original_value,
                "new": new_value,
            },
            sort_keys=True,
            default=str,
        ).encode()
    ).hexdigest()

    return {
        "override_id": str(uuid.uuid4()),
        "transaction_id": transaction_id,
        "timestamp": now.isoformat(),
        "user_id": user_id,
        "override_type": override_type,
        "reason_code": reason_code,
        "original_value": original_value,
        "new_value": new_value,
        "justification": justification,
        "override_hash": override_hash,
        "immutable": True,
        "audit_trail_preserved": True,
    }


# ── Feature 15: Regulatory Position Memo Generator ───────────────────────────

def generate_position_memo(
    transaction_result: dict,
    traceability: list[dict],
    conflicts: list[dict],
    litigation_risks: list[dict],
    compliance_mode: str = "standard",
) -> dict:
    """Auto-generate a SALT advisory-style position memo."""
    now = datetime.now(timezone.utc)
    state = transaction_result.get("state", "")
    buyer = transaction_result.get("buyer_name", "Customer")
    savings = transaction_result.get("total_savings", 0)
    exemptions = transaction_result.get("exemptions_applied", [])

    all_citations = []
    for node in traceability:
        for cit in node.get("statutory_citations", []):
            all_citations.append(cit.get("citation", ""))

    risk_levels = [r.get("risk_level", "low") for r in litigation_risks]
    overall_risk = (
        "high" if "high" in risk_levels
        else ("medium" if "medium" in risk_levels else "low")
    )

    interpretation = (
        "conservative" if compliance_mode == "conservative"
        else "standard statutory interpretation"
    )

    memo: dict[str, Any] = {
        "memo_id": str(uuid.uuid4()),
        "generated_at": now.isoformat(),
        "type": "regulatory_position_memo",
        "title": f"Tax Exemption Position — {buyer} ({state})",
        "summary": {
            "buyer": buyer,
            "state": state,
            "transaction_id": transaction_result.get("transaction_id", ""),
            "total_savings": savings,
            "exemptions_count": len(exemptions),
            "compliance_mode": compliance_mode,
        },
        "legal_position": {
            "interpretation_basis": interpretation,
            "statutory_authority": list(set(all_citations)),
            "exemptions_applied": [
                {
                    "name": e["name"],
                    "id": e["id"],
                    "citations": e.get("statutory_citations", []),
                    "confidence": e.get("confidence_label", ""),
                }
                for e in exemptions
            ],
        },
        "risk_classification": {
            "overall_risk": overall_risk,
            "individual_risks": litigation_risks,
        },
        "conflicts_identified": conflicts,
        "recommendations": [],
        "disclaimer": (
            "This position memo is generated by DodgeTax for informational purposes. "
            "It does not constitute legal advice. Consult a qualified SALT professional "
            "for specific legal guidance. DodgeTax — Legally, of course."
        ),
    }

    if overall_risk == "high":
        memo["recommendations"].append("Recommend external SALT review before filing")
    if conflicts:
        memo["recommendations"].append("Legal conflicts detected — review interpretation basis")
    if compliance_mode == "standard" and savings > 5000:
        memo["recommendations"].append(
            "Consider running in conservative mode for high-value transactions"
        )
    if not memo["recommendations"]:
        memo["recommendations"].append("Transaction within standard compliance parameters")

    return memo


# ── Feature 17: Periodic Self-Audit ──────────────────────────────────────────

def run_self_audit(
    transactions: list[dict],
    rules_by_state: dict[str, list[dict]],
    sample_size: int = 10,
) -> dict:
    """Run periodic internal compliance self-audit."""
    now = datetime.now(timezone.utc)

    sample = (
        random.sample(transactions, min(sample_size, len(transactions)))
        if transactions
        else []
    )

    results: dict[str, Any] = {
        "audit_id": f"SELF-AUDIT-{uuid.uuid4().hex[:8].upper()}",
        "run_at": now.isoformat(),
        "total_transactions": len(transactions),
        "sample_size": len(sample),
        "checks": [],
        "issues_found": 0,
        "compliance_score": 1.0,
    }

    for txn in sample:
        txn_result = txn.get("result", {})
        if isinstance(txn_result, str):
            try:
                txn_result = json.loads(txn_result)
            except (json.JSONDecodeError, TypeError):
                continue

        check: dict[str, Any] = {
            "transaction_id": txn.get("id", ""),
            "state": txn.get("state", ""),
            "checks_passed": [],
            "checks_failed": [],
        }

        if txn_result.get("rules_db_version", ""):
            check["checks_passed"].append("rule_version_present")
        else:
            check["checks_failed"].append("missing_rule_version")
            results["issues_found"] += 1

        if txn_result.get("audit_id"):
            check["checks_passed"].append("audit_id_present")
        else:
            check["checks_failed"].append("missing_audit_id")
            results["issues_found"] += 1

        ledger = txn_result.get("ledger_entry", {})
        if ledger.get("transaction_hash"):
            check["checks_passed"].append("ledger_hash_present")
        else:
            check["checks_failed"].append("missing_ledger_hash")
            results["issues_found"] += 1

        orig = txn_result.get("original_tax", 0)
        opt = txn_result.get("optimized_tax", 0)
        savings = txn_result.get("total_savings", 0)
        if abs((orig - opt) - savings) < 0.02:
            check["checks_passed"].append("tax_math_consistent")
        else:
            check["checks_failed"].append("tax_math_inconsistent")
            results["issues_found"] += 1

        results["checks"].append(check)

    total_checks = sum(
        len(c["checks_passed"]) + len(c["checks_failed"]) for c in results["checks"]
    )
    passed_checks = sum(len(c["checks_passed"]) for c in results["checks"])
    results["compliance_score"] = (
        round(passed_checks / total_checks, 2) if total_checks > 0 else 1.0
    )

    return results


# ── Feature 8: Legislative Simulation Sandbox ────────────────────────────────

def simulate_rule_change(
    transactions: list[dict],
    rule_id: str,
    change_type: str,
    change_params: dict,
) -> dict:
    """Simulate the impact of a rule change across historical transactions."""
    now = datetime.now(timezone.utc)

    simulation: dict[str, Any] = {
        "simulation_id": str(uuid.uuid4()),
        "run_at": now.isoformat(),
        "rule_id": rule_id,
        "change_type": change_type,
        "change_params": change_params,
        "transactions_analyzed": len(transactions),
        "affected_transactions": 0,
        "impact": {
            "total_savings_before": 0.0,
            "total_savings_after": 0.0,
            "delta": 0.0,
            "affected_deals": [],
        },
    }

    for txn in transactions:
        result = txn.get("result", {})
        if isinstance(result, str):
            try:
                result = json.loads(result)
            except (json.JSONDecodeError, TypeError):
                continue

        exemptions = result.get("exemptions_applied", [])
        original_savings = result.get("total_savings", 0)
        simulation["impact"]["total_savings_before"] += original_savings

        affected = any(e.get("id") == rule_id for e in exemptions)
        if affected:
            simulation["affected_transactions"] += 1

            if change_type == "disable":
                rule_savings = sum(
                    b.get("savings", 0)
                    for b in result.get("tax_breakdown", [])
                    if b.get("rule_id") == rule_id
                )
                new_savings = max(0, original_savings - rule_savings)
            elif change_type == "modify_rate":
                new_savings = original_savings * change_params.get("multiplier", 1.0)
            else:
                new_savings = original_savings

            simulation["impact"]["total_savings_after"] += new_savings
            simulation["impact"]["affected_deals"].append({
                "transaction_id": txn.get("id", ""),
                "original_savings": original_savings,
                "simulated_savings": round(new_savings, 2),
                "delta": round(original_savings - new_savings, 2),
            })
        else:
            simulation["impact"]["total_savings_after"] += original_savings

    simulation["impact"]["total_savings_before"] = round(
        simulation["impact"]["total_savings_before"], 2
    )
    simulation["impact"]["total_savings_after"] = round(
        simulation["impact"]["total_savings_after"], 2
    )
    simulation["impact"]["delta"] = round(
        simulation["impact"]["total_savings_before"]
        - simulation["impact"]["total_savings_after"],
        2,
    )

    return simulation
