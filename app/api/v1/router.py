"""V1 API router — aggregates all route modules."""

from fastapi import APIRouter

from app.api.v1.analyze import router as analyze_router
from app.api.v1.audit import router as audit_router
from app.api.v1.buyer import router as buyer_router
from app.api.v1.clarify import router as clarify_router
from app.api.v1.compliance import router as compliance_router
from app.api.v1.documents import router as documents_router
from app.api.v1.recover import router as recover_router
from app.api.v1.rules import router as rules_router
from app.api.v1.scan import router as scan_router

v1_router = APIRouter()

v1_router.include_router(analyze_router)
v1_router.include_router(clarify_router)
v1_router.include_router(rules_router)
v1_router.include_router(audit_router)
v1_router.include_router(documents_router)
v1_router.include_router(scan_router)
v1_router.include_router(buyer_router)
v1_router.include_router(recover_router)
v1_router.include_router(compliance_router)
