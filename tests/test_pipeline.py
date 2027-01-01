"""Pipeline and audit-chain behavior tests."""

import json

import pytest

from src.fhir_builder.zib2020_mapper import build_bundle
from src.parser.hasp_structurer import structure_intake
from src.security.audit_logger import append_audit_event, create_audit_event, verify_audit_chain
from src.parser.hasp_structurer import llm_enrichment_hook

ROOT = __import__("pathlib").Path(__file__).resolve().parents[1]


def load_sample(name: str) -> dict:
    return json.loads((ROOT / "data" / "synthetic" / name).read_text(encoding="utf-8"))


def test_valid_sample_maps_to_document_bundle() -> None:
    structured = structure_intake(load_sample("sample_physio_discharge_valid.json"))
    bundle = build_bundle(structured)
    assert bundle["resourceType"] == "Bundle"
    assert bundle["type"] == "document"
    assert bundle["entry"][0]["resource"]["resourceType"] == "Composition"
    patient = next(entry["resource"] for entry in bundle["entry"] if entry["resource"]["resourceType"] == "Patient")
    assert patient["identifier"][0]["value"] == "999999990"
    assert "http://nictiz.nl/fhir/StructureDefinition/nl-core-Patient" in patient["meta"]["profile"]
    condition = next(entry["resource"] for entry in bundle["entry"] if entry["resource"]["resourceType"] == "Condition")
    assert condition["code"]["coding"][0]["code"] == "279039007"
    assert condition["subject"]["reference"].startswith("urn:uuid:")
    observation = next(entry["resource"] for entry in bundle["entry"] if entry["resource"]["resourceType"] == "Observation")
    assert observation["code"]["coding"][0]["code"] == "225908003"


def test_invalid_sample_has_human_readable_rejection() -> None:
    with pytest.raises(ValueError, match="BSN"):
        structure_intake(load_sample("sample_physio_discharge_invalid.json"))
    invalid_code = load_sample("sample_physio_discharge_valid.json")
    invalid_code["clinical"]["diagnosis"]["snomed_code"] = ""
    with pytest.raises(ValueError, match="SNOMED CT"):
        structure_intake(invalid_code)


def test_audit_hash_chain_detects_tampering(tmp_path) -> None:
    path = tmp_path / "audit.jsonl"
    event = create_audit_event("create")
    assert event["action"] == "C"
    assert event["outcome"] == "0"
    append_audit_event(event, path)
    append_audit_event(create_audit_event("read"), path)
    assert verify_audit_chain(path)
    records = path.read_text(encoding="utf-8").splitlines()
    record = json.loads(records[0])
    record["event"]["outcome"] = 8
    records[0] = json.dumps(record)
    path.write_text("\n".join(records) + "\n", encoding="utf-8")
    assert not verify_audit_chain(path)


def test_llm_hook_is_offline_without_api_key(monkeypatch) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    document = structure_intake(load_sample("sample_physio_discharge_valid.json"))
    assert llm_enrichment_hook(document) is document
