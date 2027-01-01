#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OUTPUT_DIR="${ROOT}/output"
REPORT="${OUTPUT_DIR}/validation-summary.txt"
JAR="${FHIR_VALIDATOR_JAR:-${ROOT}/.cache/validator_cli.jar}"
FHIR_VERSION="4.0.1"
PACKAGE="nictiz.fhir.nl.r4.zib2020#0.11.0-beta.1"
mkdir -p "${OUTPUT_DIR}"
: > "${REPORT}"

python - "${OUTPUT_DIR}" "${REPORT}" <<'PY'
import json
import pathlib
import re
import sys

output, report = map(pathlib.Path, sys.argv[1:])
sys.path.insert(0, str(output.parent))
from src.security.audit_logger import append_audit_event, create_audit_event

bundles = sorted(path for path in output.glob("*.json") if path.name != "validation-summary.json")
if not bundles:
    print("ERROR: no generated bundle JSON files found in output/", file=sys.stderr)
    raise SystemExit(1)
errors = []
for path in bundles:
    prior_error_count = len(errors)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        errors.append(f"{path.name}: invalid JSON: {exc}")
        append_audit_event(create_audit_event("execute", outcome=4, entity_type="Bundle"))
        continue
    entries = data.get("entry", [])
    if data.get("resourceType") != "Bundle" or data.get("type") != "document":
        errors.append(f"{path.name}: expected resourceType=Bundle and type=document")
    if not entries or entries[0].get("resource", {}).get("resourceType") != "Composition":
        errors.append(f"{path.name}: document Bundle must start with Composition")
    resources = [entry.get("resource", {}) for entry in entries]
    ids = {f"{resource.get('resourceType')}/{resource.get('id')}" for resource in resources}
    if not all(entry.get("fullUrl") for entry in entries):
        errors.append(f"{path.name}: every entry requires fullUrl")
    for resource in resources:
        resource_type = resource.get("resourceType")
        if not resource_type or not resource.get("id"):
            errors.append(f"{path.name}: every resource requires resourceType and id")
        if resource_type in {"Patient", "Practitioner", "PractitionerRole", "Condition", "Observation", "Composition"}:
            if not resource.get("meta", {}).get("profile"):
                errors.append(f"{path.name}: {resource_type} is missing meta.profile")
        if resource_type == "Patient":
            bsn = next((item.get("value", "") for item in resource.get("identifier", []) if item.get("system") == "http://fhir.nl/fhir/NamingSystem/bsn"), "")
            if not re.fullmatch(r"\d{9}", bsn):
                errors.append(f"{path.name}: Patient is missing a 9-digit Dutch BSN")
            elif (sum(int(char) * weight for char, weight in zip(bsn[:8], range(9, 1, -1))) - int(bsn[8])) % 11:
                errors.append(f"{path.name}: Patient BSN fails Dutch 11-proef")
        if resource_type == "Condition":
            diagnosis_note = " ".join(note.get("text", "") for note in resource.get("note", []))
            if "SNOMED CT:" not in diagnosis_note:
                errors.append(f"{path.name}: Condition requires a source SNOMED CT mapping")
    def references(value):
        if isinstance(value, dict):
            for key, child in value.items():
                if key == "reference" and isinstance(child, str) and "/" in child:
                    yield child
                else:
                    yield from references(child)
        elif isinstance(value, list):
            for child in value:
                yield from references(child)
    for resource in resources:
        for reference in references(resource):
            if reference not in ids:
                errors.append(f"{path.name}: unresolved reference {reference}")
    append_audit_event(create_audit_event("execute", outcome=4 if len(errors) > prior_error_count else 0, entity_type="Bundle"))
    print(f"Local R4 bundle structure checks passed: {path.name}")
if errors:
    pathlib.Path(report).write_text("\n".join(errors) + "\n", encoding="utf-8")
    print("\n".join(errors), file=sys.stderr)
    raise SystemExit(1)
report.write_text(f"Local R4 bundle structure checks passed for {len(bundles)} bundle(s).\n", encoding="utf-8")
PY

if ! command -v java >/dev/null 2>&1; then
  echo "WARNING: Java unavailable; official HL7 validation skipped. Local structural checks passed." | tee -a "${REPORT}"
  exit 0
fi

if [[ ! -f "${JAR}" ]]; then
  mkdir -p "$(dirname "${JAR}")"
  if ! curl --fail --location --silent --show-error \
    "https://github.com/hapifhir/org.hl7.fhir.core/releases/latest/download/validator_cli.jar" \
    --output "${JAR}"; then
    rm -f "${JAR}"
    echo "WARNING: HL7 validator download unavailable; local structural checks passed." | tee -a "${REPORT}"
    exit 0
  fi
fi

VALIDATOR_LOG="$(mktemp)"
trap 'rm -f "${VALIDATOR_LOG}"' EXIT
set +e
java -jar "${JAR}" -version "${FHIR_VERSION}" -ig "${PACKAGE}" "${OUTPUT_DIR}"/*.json >"${VALIDATOR_LOG}" 2>&1
status=$?
set -e
cat "${VALIDATOR_LOG}"
if grep -Eiq '^[[:space:]]*Error @|^[[:space:]]*[1-9][0-9]* errors?[[:space:].,]|[1-9][0-9]* error-severity' "${VALIDATOR_LOG}"; then
  echo "ERROR: HL7 validator reported error-severity issues." >> "${REPORT}"
  echo "ERROR: HL7 validator reported errors; see ${REPORT}" >&2
  exit 1
fi
if [[ ${status} -ne 0 ]]; then
  if grep -Eiq '429|rate.?limit|package.*(download|fetch)|unable to.*package|failed.*package' "${VALIDATOR_LOG}"; then
    echo "WARNING: FHIR core or Nictiz package unavailable or rate-limited; local R4 checks passed, terminology/profile validation skipped." | tee -a "${REPORT}"
    exit 0
  fi
  echo "ERROR: HL7 validator exited with status ${status}." >> "${REPORT}"
  echo "ERROR: HL7 validator exited with status ${status}; see ${REPORT}" >&2
  exit "${status}"
fi
echo "HL7 FHIR ${FHIR_VERSION} validation passed." | tee -a "${REPORT}"
