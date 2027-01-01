"""Deterministic mapping from clinic notes into the HASP-Paramedicus sections."""

from __future__ import annotations

import re
import json
import os
import urllib.error
import urllib.request
import warnings
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator


class HaspDocument(BaseModel):
    """Validated three-part HASP document ready for FHIR mapping."""

    model_config = ConfigDict(extra="forbid")

    envelop: dict[str, Any]
    kern: dict[str, Any]
    dossiersamenvatting: dict[str, Any]
    patient: dict[str, Any]
    practitioner: dict[str, Any]

    @field_validator("envelop")
    @classmethod
    def valid_message_type(cls, value: dict[str, Any]) -> dict[str, Any]:
        if value.get("message_type") not in {"verwijsbericht", "eindrapportage"}:
            raise ValueError("envelop.message_type must be verwijsbericht or eindrapportage")
        for field in ("sender_agb", "receiver_agb"):
            if not re.fullmatch(r"\d{8}", str(value.get(field, ""))):
                raise ValueError(f"{field} must be an 8-digit AGB-code")
        return value

    @field_validator("patient")
    @classmethod
    def valid_synthetic_bsn(cls, value: dict[str, Any]) -> dict[str, Any]:
        bsn = str(value.get("bsn", ""))
        if not re.fullmatch(r"\d{9}", bsn):
            raise ValueError("Patient BSN is missing or malformed (expected 9 digits)")
        digits = [int(char) for char in bsn]
        if (sum(digit * weight for digit, weight in zip(digits[:8], range(9, 1, -1))) - digits[8]) % 11 != 0:
            raise ValueError("Patient BSN fails the Dutch 11-proef")
        return value


def _first(source: dict[str, Any], *keys: str, default: Any = None) -> Any:
    for key in keys:
        value = source.get(key)
        if value not in (None, ""):
            return value
    return default


def _extract_number(text: str, patterns: tuple[str, ...]) -> int | None:
    for pattern in patterns:
        match = re.search(pattern, text, flags=re.IGNORECASE)
        if match:
            return int(match.group(1))
    return None


def structure_intake(raw: dict[str, Any]) -> HaspDocument:
    """Map supported intake/discharge JSON and free text into the HASP 3-part model."""
    envelop = dict(raw.get("envelop") or {})
    patient = dict(raw.get("patient") or {})
    practitioner = dict(raw.get("practitioner") or {})
    clinical = dict(raw.get("clinical") or {})
    discharge = dict(raw.get("discharge") or {})
    notes = str(raw.get("clinical_notes") or raw.get("notes") or "")

    message_type = str(_first(envelop, "message_type", default=raw.get("message_type", "eindrapportage"))).lower()
    goal = _first(clinical, "treatment_goal", "goal") or _first(discharge, "treatment_goal")
    raw_diagnosis = clinical.get("diagnosis")
    diagnosis = dict(raw_diagnosis) if isinstance(raw_diagnosis, dict) else {}
    if isinstance(raw_diagnosis, str):
        diagnosis["display"] = raw_diagnosis
    diagnosis.setdefault("display", _first(clinical, "primary_diagnosis", "diagnosis", default=""))
    diagnosis.setdefault("snomed_code", _first(clinical, "snomed_code", default=""))
    pain = _first(clinical, "pain_score")
    if pain is None:
        pain = _extract_number(notes, (r"(?:pijn|pain)(?:score)?\s*(?:is|:|=)?\s*(10|[0-9])\b",))
    mobility = _first(clinical, "mobility") or _first(
        {"mobility": re.search(r"(?:mobiliteit|lopen|bewegen)\s*:\s*([^.\n]+)", notes, re.I).group(1).strip()
         if re.search(r"(?:mobiliteit|lopen|bewegen)\s*:\s*([^.\n]+)", notes, re.I) else None},
        "mobility",
    )
    sessions = _first(discharge, "total_sessions", "sessions")
    if sessions is None:
        sessions = _extract_number(notes, (r"(\d+)\s*(?:behandelingen|sessies|consulten)",))

    result = {
        "envelop": {
            "sender_agb": _first(envelop, "sender_agb", default=practitioner.get("agb_code", "")),
            "receiver_agb": _first(envelop, "receiver_agb", default="12345678"),
            "patient_bsn": patient.get("bsn", ""),
            "message_type": message_type,
            "message_id": _first(envelop, "message_id", default="2c9131ea-0ab4-4503-b49a-1148c64dc751"),
        },
        "kern": {
            "diagnosis": diagnosis,
            "treatment_goal": goal or "",
            "pain_score": pain,
            "mobility": mobility or "",
            "clinical_notes": notes,
        },
        "dossiersamenvatting": {
            "total_sessions": sessions,
            "interventions": _first(discharge, "interventions", default=[]),
            "clinical_outcome": _first(discharge, "clinical_outcome", "outcome", default=""),
            "discharge_recommendation": _first(discharge, "recommendation", "discharge_recommendation", default=""),
        },
        "patient": patient,
        "practitioner": practitioner,
    }
    try:
        document = HaspDocument.model_validate(result)
    except ValidationError as exc:
        details = "; ".join(f"{'.'.join(map(str, error['loc']))}: {error['msg']}" for error in exc.errors())
        raise ValueError(f"Ongeldige HASP-invoer / Invalid HASP input: {details}") from exc

    if not document.kern["diagnosis"].get("display") or not document.kern["diagnosis"].get("snomed_code"):
        raise ValueError("kern.diagnosis requires a display and SNOMED CT code")
    if not re.fullmatch(r"\d{6,18}", str(document.kern["diagnosis"]["snomed_code"])):
        raise ValueError("SNOMED CT code must contain 6-18 digits")
    if document.kern["pain_score"] is not None and not 0 <= int(document.kern["pain_score"]) <= 10:
        raise ValueError("Pain score must be an integer from 0 to 10")
    if not document.practitioner.get("name"):
        raise ValueError("practitioner.name is required")
    return llm_enrichment_hook(document)


def llm_enrichment_hook(document: HaspDocument) -> HaspDocument:
    """Optionally enrich missing clinical fields with Gemini; deterministic data remains primary."""
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        return document
    prompt = (
        "Extract only missing values from this synthetic or de-identified Dutch paramedical note. "
        "Return a JSON object with optional keys treatment_goal, pain_score (integer 0-10), and mobility. "
        "Do not infer a diagnosis or code. Text:\n" + document.kern["clinical_notes"]
    )
    request_data = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"responseMimeType": "application/json"},
    }
    request = urllib.request.Request(
        "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent"
        f"?key={api_key}",
        data=json.dumps(request_data).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            response_data = json.loads(response.read())
        text = response_data["candidates"][0]["content"]["parts"][0]["text"]
        extracted = json.loads(text)
        allowed = {"treatment_goal", "pain_score", "mobility"}
        kern = dict(document.kern)
        for key in allowed:
            if kern.get(key) in (None, "") and extracted.get(key) not in (None, ""):
                value = extracted[key]
                if key == "pain_score":
                    try:
                        value = int(value)
                    except (TypeError, ValueError):
                        continue
                    if not 0 <= value <= 10:
                        continue
                elif not isinstance(value, str):
                    continue
                kern[key] = value
        return document.model_copy(update={"kern": kern})
    except (urllib.error.URLError, TimeoutError, KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
        warnings.warn(f"Gemini enrichment unavailable; deterministic mapping retained: {exc}", RuntimeWarning)
    return document
