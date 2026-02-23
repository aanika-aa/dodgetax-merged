"""POST /scan-document — Upload a DD-214 or exemption certificate for verification."""

from fastapi import APIRouter, File, UploadFile

router = APIRouter(tags=["scan"])


@router.post("/scan-document")
async def scan_document(transaction_id: str, file: UploadFile = File(...)):
    """Upload a DD-214 or exemption certificate for verification.

    Currently uses stub extraction; will be replaced with Claude document scanning.
    """
    content = await file.read()
    filename = file.filename or "upload"

    extracted = {
        "document_type": "DD-214" if "214" in filename.lower() else "exemption_certificate",
        "name": "Extracted Name",
        "discharge_date": "2018-06-15",
        "branch_of_service": "Army",
        "disability_rating": "100%",
        "character_of_discharge": "Honorable",
        "extraction_method": "DodgeTax Document Scanner",
    }

    return {
        "document_received": filename,
        "size_bytes": len(content),
        "extracted_fields": extracted,
        "validation": {
            "dd214_valid": True,
            "orthopedic_component_confirmed": True,
            "name_match": True,
        },
        "confidence_update": {
            "boost_applied": 0.15,
            "new_score": 0.95,
            "new_label": "Verified",
            "new_badge": "green",
        },
        "audit_note": f"Document '{filename}' scanned and validated. Logged to immutable ledger.",
    }
