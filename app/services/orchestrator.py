"""Master Orchestrator — merges Mahmoud's async pipeline with aanika's 17 compliance features.

Wires together: ExemptionIQ, TaxCalculator, ConfidenceScorer,
ComplianceEngine, AuditLedger, and PDFGenerator.
"""

import json
import logging
import uuid
from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.audit import AuditTrail
from app.models.buyer import BuyerProfile
from app.models.deal import Deal, DealExemption
from app.models.exemption_rule import StateRate
from app.models.vehicle import Vehicle
from app.schemas.analyze import AnalyzeRequest, AnalyzeResponse, ClarifyRequest
from app.schemas.buyer import BuyerInput
from app.schemas.deal import TaxBreakdownResponse
from app.schemas.exemption import AppliedExemptionResponse, ClarificationResponse
from app.services.engines.confidence import ConfidenceScorer
from app.services.engines.exemption_iq import ExemptionIQ
from app.services.engines.tax_calc import TaxCalculator

# aanika's compliance + audit engines (pure dict-based)
from app.services.engines.compliance import (
    build_traceability_graph,
    calculate_reciprocity,
    check_safe_harbor,
    check_sunset,
    compute_litigation_risk,
    detect_conflicts,
    enforce_sunset,
    filter_by_compliance_mode,
    score_documentation_sufficiency,
)
from app.services.engines.audit_ledger import (
    create_ledger_entry,
    generate_position_memo,
)
from app.services.engines.tax_calc import (
    calculate_tax_dict,
    confidence_badge,
    confidence_label,
    generate_deal_opener,
    score_confidence_dict,
    STATE_RATES,
)
from app.services.engines.pdf_generator import generate_pdfs

logger = logging.getLogger(__name__)

# Maps "entity.attribute" -> (entity_name, attribute_name, coercion_type)
FIELD_MAP: dict[str, tuple[str, str, type]] = {
    "buyer.veteran": ("buyer", "veteran", bool),
    "buyer.veteran_status": ("buyer", "veteran", bool),
    "buyer.disability_rating": ("buyer", "disability_rating", str),
    "buyer.va_disability_rating": ("buyer", "va_disability_rating", int),
    "buyer.disability_type": ("buyer", "disability_type", str),
    "buyer.income_below_threshold": ("buyer", "income_below_threshold", bool),
    "buyer.business_type": ("buyer", "business_type", str),
    "buyer.has_ag_certificate": ("buyer", "has_ag_certificate", bool),
    "buyer.is_nonprofit": ("buyer", "is_nonprofit", bool),
    "buyer.is_government": ("buyer", "is_government", bool),
    "buyer.is_tribal_member": ("buyer", "is_tribal_member", bool),
    "buyer.is_dealer": ("buyer", "is_dealer", bool),
    "buyer.is_new_resident": ("buyer", "is_new_resident", bool),
    "buyer.orthopedic_documentation": ("buyer", "orthopedic_documentation", bool),
    "vehicle.fuel_type": ("vehicle", "fuel_type", str),
    "vehicle.gvwr_lbs": ("vehicle", "gvwr_lbs", int),
    "vehicle.is_new": ("vehicle", "is_new", bool),
    "vehicle.has_adaptive_equipment": ("vehicle", "has_adaptive_equipment", bool),
    "deal.transfer_type": ("deal", "transfer_type", str),
    "deal.out_of_state_tax_paid": ("deal", "out_of_state_tax_paid", float),
}


class Orchestrator:
    """Wires together all engines for /analyze and /clarify flows."""

    def __init__(self) -> None:
        self.exemption_iq = ExemptionIQ()
        self.tax_calc = TaxCalculator()
        self.confidence_scorer = ConfidenceScorer()

    # ------------------------------------------------------------------
    # Public entry: analyze (async DB path)
    # ------------------------------------------------------------------

    async def analyze(self, request: AnalyzeRequest, db: AsyncSession) -> AnalyzeResponse:
        buyer = self._create_buyer(request)
        vehicle = self._create_vehicle(request)
        deal = self._create_deal(request, buyer, vehicle)
        deal.compliance_mode = request.buyer.compliance_mode if request.buyer else "standard"

        db.add_all([buyer, vehicle, deal])
        await db.flush()

        return await self._run_analysis_pipeline(
            deal=deal,
            buyer=buyer,
            vehicle=vehicle,
            db=db,
            documents_present=request.documents_present,
            event_type="analyze",
            input_snapshot=request.model_dump(),
            buyer_input=request.buyer,
        )

    async def clarify(self, request: ClarifyRequest, db: AsyncSession) -> AnalyzeResponse:
        deal = await self._get_deal(db, request.transaction_id)
        if not deal:
            raise HTTPException(status_code=404, detail=f"Deal not found: {request.transaction_id}")

        if deal.status not in ("analyzed", "clarified"):
            raise HTTPException(
                status_code=409,
                detail=f"Deal must be 'analyzed' or 'clarified' to clarify. Current: {deal.status}",
            )

        if request.field not in FIELD_MAP:
            raise HTTPException(
                status_code=422,
                detail=f"Unknown clarification field: {request.field}. "
                f"Valid fields: {sorted(FIELD_MAP.keys())}",
            )

        entity_name, attr_name, coerce_type = FIELD_MAP[request.field]
        coerced_value = self._coerce_value(request.value, coerce_type, request.field)

        buyer = deal.buyer
        vehicle = deal.vehicle
        target = {"buyer": buyer, "vehicle": vehicle, "deal": deal}[entity_name]
        setattr(target, attr_name, coerced_value)
        await db.flush()

        await db.execute(delete(DealExemption).where(DealExemption.deal_id == deal.id))
        await db.flush()

        return await self._run_analysis_pipeline(
            deal=deal,
            buyer=buyer,
            vehicle=vehicle,
            db=db,
            documents_present=request.documents_present or [],
            event_type="clarify",
            input_snapshot={
                "transaction_id": request.transaction_id,
                "field": request.field,
                "value": request.value,
                "documents_present": request.documents_present,
            },
        )

    # ------------------------------------------------------------------
    # Flat dict-based analysis (aanika's path — no DB required)
    # ------------------------------------------------------------------

    def analyze_flat(self, inp: BuyerInput) -> dict:
        """Run full exemption analysis using aanika's dict-based pipeline.

        Integrates all 17 compliance features without requiring async DB.
        This path uses the JSON rule files directly.
        """
        from app.services.engines.tax_calc import evaluate_conditions_dict

        state = inp.state.upper()
        if state not in STATE_RATES:
            raise HTTPException(400, f"State {state} not supported. Available: {list(STATE_RATES.keys())}")

        rules = self._load_flat_rules(state)
        buyer_ctx, vehicle_ctx, trade_ctx, txn_ctx = self._build_contexts(inp)

        # Feature 7: Enforce sunset/expiration
        active_rules, expired_rules = enforce_sunset(rules)

        eligible = []
        ineligible = []
        missing_attr = []
        evaluation_map = {}
        savings_map = {}

        for rule in active_rules:
            conditions = rule.get("eligibility_conditions", "{}")
            if isinstance(conditions, str):
                conditions = json.loads(conditions) if conditions else {}

            result = evaluate_conditions_dict(conditions, buyer_ctx, vehicle_ctx, trade_ctx, txn_ctx)
            conf = score_confidence_dict(rule, inp.verified_docs)

            # Feature 9: Documentation sufficiency
            doc_suff = score_documentation_sufficiency(rule, inp.verified_docs, inp.name)

            # Feature 7: Sunset warnings
            sunset_info = rule.get("_sunset_info", check_sunset(rule))

            entry = {
                "id": rule["id"],
                "name": rule["name"],
                "short_name": rule.get("short_name", ""),
                "category": rule.get("category", ""),
                "calculation_type": rule.get("calculation_type", ""),
                "application_order": rule.get("application_order", 2),
                "flat_amount": rule.get("flat_amount"),
                "confidence_score": round(conf, 2),
                "confidence_label": confidence_label(conf),
                "confidence_badge": confidence_badge(conf),
                "statutory_citations": json.loads(rule.get("statutory_citations") or "[]")
                if isinstance(rule.get("statutory_citations"), str)
                else rule.get("statutory_citations", []),
                "documentation_required": json.loads(rule.get("documentation_required") or "[]")
                if isinstance(rule.get("documentation_required"), str)
                else rule.get("documentation_required", []),
                "clarifying_question": rule.get("clarifying_question", ""),
                "doc_sufficiency": doc_suff,
                "sunset_info": sunset_info,
            }

            evaluation_map[rule["id"]] = result
            if result == "eligible":
                eligible.append(entry)
            elif result == "missing":
                missing_attr.append({**entry, "missing_field": "See clarifying question"})
            else:
                ineligible.append(entry)

        # Leases don't qualify
        if inp.transaction_type == "lease":
            eligible = []
            missing_attr = []

        # Feature 4: Compliance mode filter
        if inp.compliance_mode == "conservative":
            eligible, filtered_out = filter_by_compliance_mode(
                eligible, "conservative", inp.verified_docs
            )
            ineligible.extend(filtered_out)

        tax = calculate_tax_dict(state, inp.vehicle_price, inp.trade_in_value, eligible)

        # Build savings map for traceability
        for b in tax.get("breakdown", []):
            savings_map[b.get("rule_id", "")] = b.get("savings", 0)

        # Feature 1: Traceability graph
        traceability = build_traceability_graph(active_rules, evaluation_map, savings_map)

        # Feature 3: Conflict detection
        conflicts = detect_conflicts(state, [e["id"] for e in eligible])

        # Feature 5: Litigation risk
        litigation_risks = []
        for ex in eligible:
            risk = compute_litigation_risk(
                next((r for r in active_rules if r["id"] == ex["id"]), {}),
                savings_map.get(ex["id"], 0),
                ex["confidence_score"],
            )
            ex["litigation_risk"] = risk
            litigation_risks.append({**risk, "rule_id": ex["id"]})

        # Feature 16: Safe harbor
        safe_harbor = check_safe_harbor(
            state, tax["total_savings"], len(eligible),
            forms_filed=bool(inp.verified_docs),
        )

        # Feature 13: Cross-state reciprocity
        reciprocity = None
        reg_state = inp.registration_state or vehicle_ctx.get("registration_state")
        if reg_state and reg_state.upper() != state:
            reciprocity = calculate_reciprocity(
                state, reg_state, tax["optimized_tax"], inp.vehicle_price
            )

        deal_opener = generate_deal_opener(inp.name, eligible, tax["total_savings"], state)
        if inp.transaction_type == "lease":
            deal_opener = (
                f"{inp.name}, leased vehicles do not qualify for motor vehicle sales tax "
                f"exemptions. Tax applies at the standard {state} rate."
            )

        txn_id = str(uuid.uuid4())
        audit_id = f"AUDIT-{txn_id[:8].upper()}"
        now = datetime.now(timezone.utc)

        # Feature 6: Immutable ledger entry
        ledger_entry = create_ledger_entry(
            txn_id, audit_id, "2.0",
            {"tax": tax, "rules": [e["id"] for e in eligible]},
            inp.model_dump(),
            {"savings": tax["total_savings"], "exemptions": len(eligible)},
            inp.compliance_mode,
        )

        analysis_result = {
            "transaction_id": txn_id,
            "audit_id": audit_id,
            "state": state,
            "vehicle_price": inp.vehicle_price,
            "trade_in_value": inp.trade_in_value,
            "buyer_name": inp.name,
            "original_tax": tax["original_tax"],
            "optimized_tax": tax["optimized_tax"],
            "total_savings": tax["total_savings"],
            "state_rate": tax["state_rate"],
            "tax_breakdown": tax["breakdown"],
            "exemptions_applied": eligible,
            "exemptions_ineligible": ineligible,
            "missing_attributes": missing_attr,
            "expired_rules": [
                {"id": r["id"], "name": r["name"], "info": r.get("_sunset_info", {})}
                for r in expired_rules
            ],
            "deal_opener": deal_opener,
            "clarification_needed": bool(missing_attr),
            "clarification_question": missing_attr[0]["clarifying_question"] if missing_attr else None,
            "compliance_mode": inp.compliance_mode,
            "traceability_graph": traceability,
            "conflicts": conflicts,
            "litigation_risks": litigation_risks,
            "safe_harbor": safe_harbor,
            "reciprocity": reciprocity,
            "ledger_entry": ledger_entry,
            "rules_db_version": "2.0",
            "generated_at": now.isoformat(),
        }

        # Feature 15: Position memo
        position_memo = generate_position_memo(
            analysis_result, traceability, conflicts, litigation_risks, inp.compliance_mode
        )
        analysis_result["position_memo"] = position_memo

        return analysis_result

    # ------------------------------------------------------------------
    # Shared async analysis pipeline (steps 2-9) + compliance features
    # ------------------------------------------------------------------

    async def _run_analysis_pipeline(
        self,
        deal: Deal,
        buyer: BuyerProfile,
        vehicle: Vehicle,
        db: AsyncSession,
        documents_present: list[str],
        event_type: str,
        input_snapshot: dict,
        buyer_input: BuyerInput | None = None,
    ) -> AnalyzeResponse:
        state_rate = await self._get_state_rate(db, deal.state_code)
        if not state_rate:
            return self._empty_response(deal.id, deal)

        # Step 3: Exemption IQ (deterministic rule matching)
        matches = await self.exemption_iq.find_applicable_exemptions(deal, buyer, vehicle, db)

        # Step 4: Calculate tax
        tax_breakdown = self.tax_calc.calculate(
            purchase_price=deal.purchase_price,
            trade_in_value=deal.trade_in_value,
            state_rate=state_rate,
            exemption_matches=matches,
        )

        # Step 5: Score confidence on each applied exemption
        applied_responses: list[AppliedExemptionResponse] = []
        for applied_ex in tax_breakdown.exemptions_applied:
            match = next((m for m in matches if m.rule.id == applied_ex.rule_id), None)
            if match:
                confidence_result = self.confidence_scorer.score(
                    match=match,
                    documents_present=documents_present,
                    potential_savings=applied_ex.savings,
                )
                match.confidence_score = confidence_result.score

                applied_responses.append(
                    AppliedExemptionResponse(
                        rule_id=applied_ex.rule_id,
                        name=applied_ex.name,
                        category=applied_ex.category,
                        amount=applied_ex.savings,
                        confidence=confidence_result.score,
                        confidence_label=confidence_result.label,
                        statute_reference=applied_ex.statute_reference,
                        documentation_required=match.rule.required_documents or [],
                    )
                )

        # Step 6: Check for clarification
        clarification = ClarificationResponse(required=False)
        for match in matches:
            if not match.matched and match.missing_fields:
                cr = self.confidence_scorer.score(
                    match=match,
                    documents_present=documents_present,
                    potential_savings=self._estimate_savings(
                        match.rule, tax_breakdown.taxable_amount, tax_breakdown.base_rate
                    ),
                )
                if cr.needs_clarification and cr.potential_savings and cr.potential_savings >= 50:
                    clarification = ClarificationResponse(
                        required=True,
                        field=cr.clarification_field,
                        question=cr.clarification_question,
                        potential_savings=cr.potential_savings,
                        display=f"Answer one question — could save you ${cr.potential_savings:,.0f}",
                    )
                    break

        # Step 7: Overall confidence
        if applied_responses:
            overall_confidence = round(
                sum(r.confidence * r.amount for r in applied_responses)
                / sum(r.amount for r in applied_responses),
                3,
            )
        else:
            overall_confidence = 1.0

        # ── Compliance features (aanika's 17) ──

        compliance_mode = deal.compliance_mode or "standard"
        txn_id = deal.id
        audit_id = f"AUDIT-{txn_id[:8].upper()}"
        now = datetime.now(timezone.utc)

        # Build savings map + evaluation map for compliance functions
        savings_map = {r.rule_id: r.amount for r in applied_responses}
        eval_map = {
            m.rule.id: ("eligible" if m.matched else "ineligible")
            for m in matches
        }

        # Convert ORM rules to dicts for compliance functions
        orm_rule_dicts = []
        for m in matches:
            r = m.rule
            orm_rule_dicts.append({
                "id": r.id,
                "name": r.name,
                "category": r.category.value if hasattr(r.category, "value") else r.category,
                "conditions": r.conditions,
                "exemption_type": r.exemption_type,
                "statute_reference": r.statute_reference,
            })

        # Feature 1: Traceability
        traceability = build_traceability_graph(orm_rule_dicts, eval_map, savings_map)

        # Feature 3: Conflict detection
        eligible_ids = [r.rule_id for r in applied_responses]
        conflicts = detect_conflicts(deal.state_code, eligible_ids)

        # Feature 5: Litigation risk
        litigation_risks = []
        for resp in applied_responses:
            rule_dict = next((d for d in orm_rule_dicts if d["id"] == resp.rule_id), {})
            risk = compute_litigation_risk(rule_dict, resp.amount, resp.confidence)
            litigation_risks.append({**risk, "rule_id": resp.rule_id})

        # Feature 16: Safe harbor
        total_savings = tax_breakdown.total_exemption_savings
        safe_harbor = check_safe_harbor(
            deal.state_code, total_savings, len(applied_responses),
            forms_filed=bool(documents_present),
        )

        # Feature 13: Cross-state reciprocity
        reciprocity = None
        if buyer_input and buyer_input.registration_state:
            reg = buyer_input.registration_state.upper()
            if reg != deal.state_code.upper():
                reciprocity = calculate_reciprocity(
                    deal.state_code, reg, tax_breakdown.optimized_tax, deal.purchase_price
                )

        # Feature 6: Ledger entry
        ledger_entry = create_ledger_entry(
            txn_id, audit_id, "2.0",
            {
                "original_tax": tax_breakdown.original_tax,
                "optimized_tax": tax_breakdown.optimized_tax,
                "total_savings": total_savings,
            },
            input_snapshot,
            {"savings": total_savings, "exemptions": len(applied_responses)},
            compliance_mode,
        )

        # Feature 15: Position memo
        position_memo = generate_position_memo(
            {
                "state": deal.state_code,
                "total_savings": total_savings,
                "exemptions_applied": [r.model_dump() for r in applied_responses],
            },
            traceability, conflicts, litigation_risks, compliance_mode,
        )

        # Deal opener
        deal_opener = None
        if buyer_input:
            eligible_dicts = [{"name": r.name, "confidence_score": r.confidence} for r in applied_responses]
            deal_opener = generate_deal_opener(
                buyer_input.name, eligible_dicts, total_savings, deal.state_code
            )

        # ── Persist results ──

        deal.taxable_amount = tax_breakdown.taxable_amount
        deal.base_tax = tax_breakdown.original_tax
        deal.final_tax = tax_breakdown.optimized_tax
        deal.total_savings = total_savings
        deal.overall_confidence = overall_confidence
        deal.needs_clarification = clarification.required
        deal.clarification_question = clarification.question
        deal.status = "clarified" if event_type == "clarify" else "analyzed"
        deal.traceability_graph = traceability
        deal.conflicts = conflicts
        deal.litigation_risks = litigation_risks
        deal.safe_harbor = safe_harbor
        deal.position_memo = position_memo
        deal.ledger_hash = ledger_entry.get("transaction_hash")

        for applied_ex in tax_breakdown.exemptions_applied:
            match = next((m for m in matches if m.rule.id == applied_ex.rule_id), None)
            db.add(
                DealExemption(
                    deal_id=deal.id,
                    rule_id=applied_ex.rule_id,
                    applied=True,
                    savings_amount=applied_ex.savings,
                    confidence=match.confidence_score if match else 0.0,
                    match_details=match.match_details if match else {},
                )
            )

        # Audit trail
        db.add(
            AuditTrail(
                deal_id=deal.id,
                event_type=event_type,
                rules_version="2.0",
                input_snapshot=input_snapshot,
                result_snapshot={
                    "original_tax": tax_breakdown.original_tax,
                    "optimized_tax": tax_breakdown.optimized_tax,
                    "total_savings": total_savings,
                },
                exemptions_evaluated=[m.rule.id for m in matches],
                compliance_mode=compliance_mode,
                ledger_hash=ledger_entry.get("transaction_hash"),
                traceability_graph=traceability,
                litigation_risks=litigation_risks,
            )
        )

        await db.commit()

        return AnalyzeResponse(
            transaction_id=deal.id,
            audit_id=audit_id,
            state=deal.state_code,
            tax_result=TaxBreakdownResponse(
                state_code=tax_breakdown.state_code,
                purchase_price=tax_breakdown.purchase_price,
                trade_in_credit=tax_breakdown.trade_in_credit,
                taxable_amount=tax_breakdown.taxable_amount,
                base_rate=tax_breakdown.base_rate,
                original_tax=tax_breakdown.original_tax,
                optimized_tax=tax_breakdown.optimized_tax,
                total_savings=total_savings,
            ),
            exemptions=applied_responses,
            overall_confidence=overall_confidence,
            clarification=clarification,
            documents_available=len(applied_responses) > 0,
            deal_opener=deal_opener,
            compliance_mode=compliance_mode,
            traceability_graph=traceability,
            conflicts=conflicts,
            litigation_risks=litigation_risks,
            safe_harbor=safe_harbor,
            reciprocity=reciprocity,
            position_memo=position_memo,
            ledger_entry=ledger_entry,
            generated_at=now.isoformat(),
        )

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    async def _get_deal(self, db: AsyncSession, transaction_id: str) -> Deal | None:
        result = await db.execute(
            select(Deal)
            .options(selectinload(Deal.buyer), selectinload(Deal.vehicle))
            .where(Deal.id == transaction_id)
        )
        return result.scalar_one_or_none()

    def _coerce_value(self, value, target_type: type, field: str):
        try:
            if target_type is bool:
                if isinstance(value, bool):
                    return value
                if isinstance(value, str):
                    return value.lower() in ("true", "yes", "1")
                return bool(value)
            elif target_type is int:
                return int(value)
            elif target_type is float:
                return float(value)
            else:
                return str(value)
        except (ValueError, TypeError) as e:
            raise HTTPException(
                status_code=422,
                detail=f"Cannot coerce value '{value}' to {target_type.__name__} for field '{field}'",
            ) from e

    def _create_buyer(self, request: AnalyzeRequest) -> BuyerProfile:
        b = request.buyer or BuyerInput()
        return BuyerProfile(
            id=str(uuid.uuid4()),
            name=b.name,
            state=b.state,
            entity_type=b.entity_type,
            veteran=b.veteran or b.veteran_status,
            disability_rating=str(b.va_disability_rating) if b.va_disability_rating else b.disability_rating,
            disability_type=b.disability_type,
            is_nonprofit=b.is_nonprofit,
            is_government=b.is_government,
            is_tribal_member=b.is_tribal_member,
            business_type=b.business_type,
            has_ag_certificate=b.has_ag_certificate,
            income_below_threshold=b.income_below_threshold,
            is_dealer=b.is_dealer,
            is_new_resident=b.is_new_resident or b.is_new_state_resident,
        )

    def _create_vehicle(self, request: AnalyzeRequest) -> Vehicle:
        b = request.buyer or BuyerInput()
        t = request.transaction
        if t:
            return Vehicle(
                id=str(uuid.uuid4()),
                vehicle_type=t.vehicle_type or b.vehicle_type,
                fuel_type=t.fuel_type or b.vehicle_type,
                year=t.vehicle_year,
                make=t.vehicle_make,
                model=t.vehicle_model,
                price=t.vehicle_price or b.vehicle_price,
                msrp=t.msrp,
                is_new=t.is_new,
                has_adaptive_equipment=t.has_adaptive_equipment or b.requires_adaptive_equipment,
            )
        # Flat BuyerInput path
        return Vehicle(
            id=str(uuid.uuid4()),
            vehicle_type=b.vehicle_type,
            fuel_type=b.vehicle_type,
            price=b.vehicle_price,
            has_adaptive_equipment=b.requires_adaptive_equipment,
        )

    def _create_deal(self, request: AnalyzeRequest, buyer: BuyerProfile, vehicle: Vehicle) -> Deal:
        b = request.buyer or BuyerInput()
        t = request.transaction
        if t:
            return Deal(
                id=str(uuid.uuid4()),
                buyer_id=buyer.id,
                vehicle_id=vehicle.id,
                state_code=t.state or b.state,
                purchase_type=t.purchase_type or "purchase",
                purchase_price=t.vehicle_price or b.vehicle_price,
                trade_in_value=t.trade_in_value or b.trade_in_value,
                transfer_type=t.transfer_type,
                out_of_state_tax_paid=t.out_of_state_tax_paid,
            )
        return Deal(
            id=str(uuid.uuid4()),
            buyer_id=buyer.id,
            vehicle_id=vehicle.id,
            state_code=b.state,
            purchase_type=b.transaction_type or "purchase",
            purchase_price=b.vehicle_price,
            trade_in_value=b.trade_in_value,
        )

    async def _get_state_rate(self, db: AsyncSession, state_code: str) -> StateRate | None:
        result = await db.execute(
            select(StateRate).where(StateRate.state_code == state_code)
        )
        return result.scalar_one_or_none()

    def _estimate_savings(self, rule, taxable: float, rate: float) -> float:
        match rule.exemption_type:
            case "full":
                return round(taxable * rate, 2)
            case "partial":
                pct = (rule.exemption_value or 0) / 100.0
                savings = taxable * rate * pct
                if rule.exemption_max_amount:
                    savings = min(savings, rule.exemption_max_amount)
                return round(savings, 2)
            case "capped":
                return round(min(taxable * rate, rule.exemption_max_amount or 0), 2)
            case "fixed":
                return round(rule.exemption_value or 0, 2)
            case _:
                return 0.0

    def _empty_response(self, deal_id: str, deal: Deal) -> AnalyzeResponse:
        return AnalyzeResponse(
            transaction_id=deal_id,
            audit_id=f"AUDIT-{deal_id[:8].upper()}",
            state=deal.state_code,
            tax_result=TaxBreakdownResponse(
                state_code=deal.state_code,
                purchase_price=deal.purchase_price,
                trade_in_credit=deal.trade_in_value,
                taxable_amount=max(0, deal.purchase_price - deal.trade_in_value),
                base_rate=0.0,
                original_tax=0.0,
                optimized_tax=0.0,
                total_savings=0.0,
            ),
            exemptions=[],
            overall_confidence=1.0,
            clarification=ClarificationResponse(required=False),
        )

    def _build_contexts(self, inp: BuyerInput) -> tuple[dict, dict, dict, dict]:
        """Build buyer, vehicle, trade_in, transaction context dicts for flat analysis."""
        buyer = {
            "veteran_status": inp.veteran_status,
            "va_disability_rating": inp.va_disability_rating,
            "disability_type": inp.disability_type,
            "orthopedic_documentation": inp.orthopedic_documentation,
            "has_orthopedic_handicap": inp.disability_type == "orthopedic" if inp.disability_type else None,
            "is_natural_person": inp.is_natural_person,
            "entity_type": inp.entity_type or ("individual" if inp.is_natural_person else None),
            "relationship_to_seller": inp.relationship_to_seller,
            "is_new_texas_resident": inp.is_new_state_resident,
            "is_new_state_resident": inp.is_new_state_resident,
            "ag_timber_registration_number": inp.ag_timber_registration_number,
            "ag_timber_registration_expired": False,
            "irs_determination_letter": True if inp.entity_type == "501c3" else None,
            "tx_license_orthopedic_restriction": inp.orthopedic_documentation,
            "medical_practitioner_statement": inp.orthopedic_documentation,
        }
        vehicle = {
            "type": inp.vehicle_type,
            "use_type": inp.vehicle_use or "personal",
            "primary_use": inp.vehicle_use,
            "primary_state_of_use": inp.primary_state_of_use or inp.state,
            "registration_state": inp.registration_state or inp.primary_state_of_use or inp.state,
            "leaves_tx_within_days": 3 if (inp.primary_state_of_use and inp.primary_state_of_use != inp.state) else 999,
            "requires_adaptive_equipment": inp.requires_adaptive_equipment,
            "has_adaptive_equipment": inp.requires_adaptive_equipment,
            "buyer_is_titled_owner": True,
            "qualifies_as_farm_vehicle": inp.vehicle_use == "agricultural",
            "previously_registered_out_of_state": inp.is_new_state_resident,
            "purchase_location": inp.primary_state_of_use if (inp.primary_state_of_use and inp.primary_state_of_use != inp.state) else inp.state,
        }
        trade_in = {
            "value": inp.trade_in_value,
            "is_motor_vehicle": inp.trade_in_value > 0,
            "same_transaction": inp.trade_in_value > 0,
            "transfers_to_seller": inp.trade_in_value > 0,
        }
        monetary = inp.monetary_consideration
        if monetary is None:
            monetary = 0 if inp.transaction_type == "gift" else inp.vehicle_price
        transaction = {
            "type": inp.transaction_type,
            "monetary_consideration": monetary,
            "purchaser_is_entity": inp.entity_type not in (None, "individual"),
            "is_even_exchange": inp.transaction_type == "even_exchange",
        }
        return buyer, vehicle, trade_in, transaction

    def _load_flat_rules(self, state: str) -> list[dict]:
        """Load rules from JSON files for the flat analysis path."""
        from pathlib import Path

        data_dir = Path(__file__).parent.parent.parent / "data" / "rules"
        rules: list[dict] = []
        # Try both naming conventions
        for pattern in [
            f"dodgetax_rules_{state.lower()}.json",
            f"{state.lower()}_rules.json",
        ]:
            rule_file = data_dir / pattern
            if rule_file.exists():
                with open(rule_file) as f:
                    data = json.load(f)
                # aanika's JSON wraps rules under "exemptions" key
                if isinstance(data, dict) and "exemptions" in data:
                    rules = data["exemptions"]
                elif isinstance(data, list):
                    rules = data
                else:
                    rules = []
                break
        return rules
