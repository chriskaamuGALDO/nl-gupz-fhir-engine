"""Build a FHIR R4 document Bundle from structured HASP-Paramedicus data."""

from __future__ import annotations

import html
import json
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from fhir.resources.R4B.bundle import Bundle

from src.parser.hasp_structurer import HaspDocument

PROFILE_PATIENT = "http://nictiz.nl/fhir/StructureDefinition/nl-core-Patient"
PROFILE_PRACTITIONER_ROLE = (
    "http://nictiz.nl/fhir/StructureDefinition/nl-core-HealthProfessional-PractitionerRole"
)
PROFILE_CONDITION = "http://nictiz.nl/fhir/StructureDefinition/zib-Problem"
PROFILE_PAIN = "http://nictiz.nl/fhir/StructureDefinition/zib-PainScore"
PROFILE_COMPOSITION = "http://nictiz.nl/fhir/StructureDefinition/nl-core-Composition"
BSN_SYSTEM = "http://fhir.nl/fhir/NamingSystem/bsn"
AGB_SYSTEM = "http://fhir.nl/fhir/NamingSystem/agb-z"


def _narrative(text: str) -> dict[str, str]:
    return {"status": "generated", "div": f'<div xmlns="http://www.w3.org/1999/xhtml">{html.escape(text)}</div>'}


def build_bundle(document: HaspDocument) -> dict[str, Any]:
    """Return a validated R4-compatible document Bundle."""
    patient_id, practitioner_id = str(uuid4()), str(uuid4())
    condition_id, observation_id, composition_id = (str(uuid4()) for _ in range(3))
    patient_ref = f"Patient/{patient_id}"
    practitioner_ref = f"Practitioner/{practitioner_id}"
    condition_ref = f"Condition/{condition_id}"
    observation_ref = f"Observation/{observation_id}"
    now = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    p = document.patient
    practitioner = document.practitioner
    kern = document.kern
    diagnosis = kern["diagnosis"]
    summary = document.dossiersamenvatting
    is_discharge = document.envelop["message_type"] == "eindrapportage"

    patient_resource = {
        "resourceType": "Patient",
        "id": patient_id,
        "meta": {"profile": [PROFILE_PATIENT]},
        "identifier": [{"system": BSN_SYSTEM, "value": str(p["bsn"])}],
        "name": [{"text": str(p.get("name", "Synthetische patient"))}],
        "gender": p.get("gender", "unknown"),
    }
    if p.get("birth_date"):
        patient_resource["birthDate"] = p["birth_date"]

    practitioner_resource = {
        "resourceType": "Practitioner",
        "id": practitioner_id,
        "meta": {"profile": ["http://nictiz.nl/fhir/StructureDefinition/nl-core-HealthProfessional-Practitioner"]},
        "name": [{"text": str(practitioner["name"])}],
    }
    practitioner_role_id = str(uuid4())
    practitioner_role_ref = f"PractitionerRole/{practitioner_role_id}"
    practitioner_role_resource = {
        "resourceType": "PractitionerRole",
        "id": practitioner_role_id,
        "meta": {"profile": [PROFILE_PRACTITIONER_ROLE]},
        "identifier": [{"system": AGB_SYSTEM, "value": str(practitioner.get("agb_code", document.envelop["sender_agb"]))}],
        "practitioner": {"reference": f"urn:uuid:{practitioner_id}"},
    }
    condition_resource = {
        "resourceType": "Condition",
        "id": condition_id,
        "meta": {"profile": [PROFILE_CONDITION]},
        "clinicalStatus": {"coding": [{"system": "http://terminology.hl7.org/CodeSystem/condition-clinical", "code": "active"}]},
        "verificationStatus": {"coding": [
            {"system": "http://snomed.info/sct", "code": "410605003", "display": "aanwezigheid bevestigd"},
            {"system": "http://terminology.hl7.org/CodeSystem/condition-ver-status", "code": "confirmed", "display": "Confirmed"},
        ]},
        "category": [{"coding": [{"system": "http://snomed.info/sct", "code": "282291009", "display": "Diagnosis interpretation"}]}],
        "code": {"coding": [
            {"system": "http://snomed.info/sct", "code": str(diagnosis["snomed_code"]), "display": diagnosis["display"]},
            {"system": "http://hl7.org/fhir/sid/icd-10-nl", "code": "M54.5", "display": "Low back pain"},
        ], "text": diagnosis["display"]},
        "subject": {"reference": f"urn:uuid:{patient_id}"},
    }
    observation_resource = {
        "resourceType": "Observation",
        "id": observation_id,
        "meta": {"profile": [PROFILE_PAIN]},
        "status": "final",
        "category": [{"coding": [{"system": "http://terminology.hl7.org/CodeSystem/observation-category", "code": "survey"}]}],
        "code": {"coding": [
            {"system": "http://snomed.info/sct", "code": "225908003", "display": "Pain assessment"},
            {"system": "http://loinc.org", "code": "72514-3", "display": "Pain severity - 0-10 verbal numeric rating [Score] - Reported"},
        ]},
        "subject": {"reference": f"urn:uuid:{patient_id}"},
        "effectiveDateTime": now,
        "note": [{"text": str(kern.get("mobility") or "No mobility observation supplied")}],
        "method": {"coding": [{"system": "urn:oid:2.16.840.1.113883.2.4.3.11.60.40.4.9.1", "code": "NRS", "display": "NRS"}]},
    }
    if kern["pain_score"] is None:
        observation_resource["dataAbsentReason"] = {
            "coding": [{"system": "http://terminology.hl7.org/CodeSystem/data-absent-reason", "code": "unknown"}]
        }
    else:
        observation_resource["valueInteger"] = int(kern["pain_score"])

    sections = [
        {
            "title": "Kern",
            "code": {"text": "Kern"},
            "text": _narrative(
                f"Diagnosis: {diagnosis['display']}. Treatment goal: {kern['treatment_goal']}. "
                f"Pain score: {kern['pain_score']}. Mobility: {kern['mobility']}."
            ),
            "entry": [{"reference": f"urn:uuid:{condition_id}"}, {"reference": f"urn:uuid:{observation_id}"}],
        },
        {
            "title": "Dossiersamenvatting",
            "code": {"text": "Dossiersamenvatting"},
            "text": _narrative(
                f"Sessions: {summary['total_sessions']}. Interventions: {', '.join(summary['interventions'])}. "
                f"Outcome: {summary['clinical_outcome']}. Recommendation: {summary['discharge_recommendation']}."
            ),
        },
    ]
    composition_resource = {
        "resourceType": "Composition",
        "id": composition_id,
        "meta": {"profile": [PROFILE_COMPOSITION]},
        "status": "final",
        "type": {"coding": [{"system": "http://loinc.org", "code": "81218-0", "display": "Discharge summary - recommended C-CDA R2.1 sections"}]},
        "subject": {"reference": f"urn:uuid:{patient_id}"},
        "date": now,
        "author": [{"reference": f"urn:uuid:{practitioner_role_id}"}],
        "title": "Eindrapportage" if is_discharge else "Verwijsbericht",
        "section": sections,
    }
    envelop_section = {
        "title": "Envelop",
        "code": {"text": "Envelop"},
        "text": _narrative(
            f"Message type: {document.envelop['message_type']}; sender AGB: {document.envelop['sender_agb']}; "
            f"receiver AGB: {document.envelop['receiver_agb']}."
        ),
    }
    composition_resource["section"].insert(0, envelop_section)
    bundle = {
        "resourceType": "Bundle",
        "type": "document",
        "timestamp": now,
        "identifier": {"system": "urn:ietf:rfc:3986", "value": f"urn:uuid:{document.envelop['message_id']}"},
        "entry": [
            {"fullUrl": f"urn:uuid:{composition_id}", "resource": composition_resource},
            {"fullUrl": f"urn:uuid:{patient_id}", "resource": patient_resource},
            {"fullUrl": f"urn:uuid:{practitioner_id}", "resource": practitioner_resource},
            {"fullUrl": f"urn:uuid:{practitioner_role_id}", "resource": practitioner_role_resource},
            {"fullUrl": f"urn:uuid:{condition_id}", "resource": condition_resource},
            {"fullUrl": f"urn:uuid:{observation_id}", "resource": observation_resource},
        ],
    }
    try:
        validated = Bundle.parse_obj(bundle)
    except Exception as exc:
        raise ValueError(f"FHIR bundle construction failed: {exc}") from exc
    return json.loads(validated.json(exclude_none=True))
