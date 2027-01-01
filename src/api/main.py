"""FastAPI conversion and MedMij-style scope-protected read endpoints."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Security
from fastapi.security import OAuth2PasswordBearer, SecurityScopes
from pydantic import BaseModel

from src.fhir_builder.zib2020_mapper import build_bundle
from src.parser.hasp_structurer import structure_intake
from src.security.audit_logger import append_audit_event, create_audit_event

app = FastAPI(title="nl-gupz-fhir-engine", version="0.1.0")
oauth2_scheme = OAuth2PasswordBearer(
    tokenUrl="/token",
    scopes={"Bundle.read": "Read synthetic FHIR Bundles", "patient/*.read": "Read synthetic patient data"},
)
BUNDLE_DIR = Path("output")


class ConvertRequest(BaseModel):
    data: dict[str, Any]


class ValidateRequest(BaseModel):
    bundle: dict[str, Any]


def require_scopes(security_scopes: SecurityScopes, token: str = Depends(oauth2_scheme)) -> str:
    """Demo token parser: bearer token is a space-separated scope list."""
    granted = set(token.split())
    missing = set(security_scopes.scopes) - granted
    if missing:
        raise HTTPException(
            status_code=403,
            detail=f"Insufficient scope; required: {' '.join(sorted(missing))}",
            headers={"WWW-Authenticate": f'Bearer scope="{security_scopes.scope_str}"'},
        )
    return token


@app.post("/convert")
def convert(request: ConvertRequest) -> dict[str, Any]:
    try:
        bundle = build_bundle(structure_intake(request.data))
        BUNDLE_DIR.mkdir(parents=True, exist_ok=True)
        output_path = BUNDLE_DIR / f"{bundle['identifier']['value'].rsplit(':', 1)[-1]}.json"
        output_path.write_text(json.dumps(bundle, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        append_audit_event(create_audit_event("create", entity_type="Bundle"))
        return {"bundle": bundle, "output": str(output_path)}
    except ValueError as exc:
        append_audit_event(create_audit_event("create", outcome=4, entity_type="Bundle"))
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.post("/validate")
def validate(request: ValidateRequest) -> dict[str, Any]:
    bundle = request.bundle
    issues: list[str] = []
    if bundle.get("resourceType") != "Bundle" or bundle.get("type") != "document":
        issues.append("Expected a FHIR document Bundle")
    entries = bundle.get("entry") or []
    if not entries or entries[0].get("resource", {}).get("resourceType") != "Composition":
        issues.append("A document Bundle must begin with a Composition")
    append_audit_event(create_audit_event("execute", outcome=4 if issues else 0, entity_type="Bundle"))
    return {"valid": not issues, "issues": issues}


@app.get("/Bundle")
def list_bundles(_: str = Security(require_scopes, scopes=["Bundle.read"])) -> dict[str, Any]:
    append_audit_event(create_audit_event("read", entity_type="Bundle"))
    bundles = [json.loads(path.read_text(encoding="utf-8")) for path in sorted(BUNDLE_DIR.glob("*.json"))] if BUNDLE_DIR.exists() else []
    return {"resourceType": "Bundle", "type": "searchset", "entry": [{"resource": item} for item in bundles]}


@app.get("/Bundle/{patient_id}")
def read_patient_bundle(
    patient_id: str, _: str = Security(require_scopes, scopes=["patient/*.read"])
) -> dict[str, Any]:
    append_audit_event(create_audit_event("read", entity_type="Bundle"))
    for path in sorted(BUNDLE_DIR.glob("*.json")):
        bundle = json.loads(path.read_text(encoding="utf-8"))
        if any(
            entry.get("resource", {}).get("resourceType") == "Patient"
            and entry.get("resource", {}).get("id") == patient_id
            for entry in bundle.get("entry", [])
        ):
            return bundle
    raise HTTPException(status_code=404, detail="Bundle not found")
