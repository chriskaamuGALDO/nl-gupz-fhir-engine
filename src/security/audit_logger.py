"""FHIR AuditEvent creation and a tamper-evident SHA-256 append-only chain."""

from __future__ import annotations

import hashlib
import json
import os
import threading
import fcntl
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_LOCK = threading.Lock()
_GENESIS = "0" * 64


def create_audit_event(action: str, outcome: int = 0, entity_type: str = "Bundle") -> dict[str, Any]:
    """Create a minimal FHIR R4 AuditEvent with non-identifying synthetic metadata."""
    now = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    action_codes = {"create": "C", "read": "R", "update": "U", "delete": "D", "execute": "E"}
    subtype_codes = {"create": "create", "read": "read", "update": "update", "delete": "delete", "execute": "operation"}
    return {
        "resourceType": "AuditEvent",
        "type": {"system": "http://terminology.hl7.org/CodeSystem/audit-event-type", "code": "rest"},
        "subtype": [{"system": "http://hl7.org/fhir/restful-interaction", "code": subtype_codes.get(action, "operation")}],
        "action": action_codes.get(action, "E"),
        "recorded": now,
        "outcome": str(outcome),
        "agent": [{"requestor": True, "who": {"display": "nl-gupz-fhir-engine service"}}],
        "source": {"observer": {"display": "nl-gupz-fhir-engine"}},
        "entity": [{
            "type": {
                "system": "http://terminology.hl7.org/CodeSystem/audit-entity-type",
                "code": "2",
                "display": "System Object",
            },
            "what": {"display": entity_type},
            "name": "synthetic health-data operation",
        }],
    }


def append_audit_event(event: dict[str, Any], path: str | Path | None = None) -> str:
    """Append an event linked to the prior record; return the new record hash."""
    log_path = Path(path or os.getenv("NEN7510_AUDIT_LOG", "logs/nen7510_audit.jsonl"))
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with _LOCK:
        previous = _GENESIS
        with log_path.open("a+", encoding="utf-8") as stream:
            fcntl.flock(stream.fileno(), fcntl.LOCK_EX)
            stream.seek(0)
            for line in stream:
                if line.strip():
                    previous = json.loads(line)["hash"]
            event_bytes = json.dumps(event, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
            digest = hashlib.sha256(previous.encode() + b"\n" + event_bytes).hexdigest()
            record = {"event": event, "previous_hash": previous, "hash": digest}
            stream.seek(0, os.SEEK_END)
            stream.write(json.dumps(record, sort_keys=True, ensure_ascii=False) + "\n")
            stream.flush()
            fcntl.flock(stream.fileno(), fcntl.LOCK_UN)
    return digest


def verify_audit_chain(path: str | Path) -> bool:
    """Return whether every record hash correctly links to the preceding record."""
    previous = _GENESIS
    log_path = Path(path)
    if not log_path.exists():
        return True
    with log_path.open(encoding="utf-8") as stream:
        for line in stream:
            if not line.strip():
                continue
            record = json.loads(line)
            event_bytes = json.dumps(record["event"], sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
            expected = hashlib.sha256(previous.encode() + b"\n" + event_bytes).hexdigest()
            if record.get("previous_hash") != previous or record.get("hash") != expected:
                return False
            previous = expected
    return True
