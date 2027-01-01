# nl-gupz-fhir-engine

[**Open the Live Interactive Playground →**](https://chriskaamugaldo.github.io/nl-gupz-fhir-engine/)

Turn Dutch paramedical notes into structured HASP-Paramedicus and FHIR R4-style Verwijsbericht/Eindrapportage bundles, with Nictiz profile metadata and a tamper-evident audit trail. This runnable reference implementation uses synthetic data only; validate mappings against your implementation agreements and the current Nictiz packages before production use.

The playground is a client-side demo in `docs/index.html`. The Pages site currently publishes from the repository root; `index.html` forwards visitors to the playground under `docs/`. To serve the playground directly at the site root instead, set **Settings → Pages → Build and deployment → Deploy from a branch → `main` / `/docs`**. The browser only runs the documented demo checks and never sends patient data to a service.

## Run in under a minute

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
python -m src.cli convert data/synthetic/sample_physio_discharge_valid.json
pytest -q
./scripts/validate_fhir.sh
```

The generated bundle is written to `output/`; audit events are appended to `logs/nen7510_audit.jsonl`. No API key, paid service, or external LLM is required. An optional `GEMINI_API_KEY` enables the reserved enrichment hook, but deterministic rule-based mapping remains the default.

## Workflow

```text
Clinic intake/discharge JSON + note
            |
            v
 HASP structurer (Envelop / Kern / Dossiersamenvatting)
            |
            v
 FHIR bundle builder (Patient, Practitioner, Condition, Observation, Composition)
            |                                |
            v                                v
 output/*.json                       AuditEvent + SHA-256 chain
            |
            v
 HL7 validator_cli.jar + local offline profile/shape checks
```

The parser extracts the administrative routing envelope, active clinical content, and episode summary. The builder emits a document bundle with Nictiz Zib2020 `meta.profile` declarations, Dutch BSN/AGB identifiers, SNOMED CT and LOINC codings. The FastAPI example exposes `/convert`, `/validate`, and read-scoped `/Bundle` endpoints to demonstrate a MedMij-style OAuth2 scope boundary. Setting `GEMINI_API_KEY` opts into sending clinical note text to Google's Gemini API to fill missing treatment-goal, pain, or mobility fields; use only synthetic or appropriately de-identified notes and review all generated output. Without the key there are no external calls.

## API and scopes

```bash
uvicorn src.api.main:app --reload
```

The demo expects a bearer token whose whitespace-separated contents are the granted scopes, for example `Authorization: Bearer Bundle.read patient/*.read`. `/Bundle` requires `Bundle.read`; `/Bundle/{patient_id}` requires `patient/*.read`. This is a scope-enforcement example, **not** an OAuth authorization server or a production MedMij implementation. Use a trusted identity provider and enforce the applicable MedMij, NEN 7510, privacy, and organizational requirements before deployment.

## Validation and audit

`scripts/validate_fhir.sh` uses the official HL7 validator when Java and network access are available, and tries the Nictiz Zib2020 package. If the package cannot be fetched, it clearly reports that profile terminology validation was skipped and performs deterministic offline bundle structure checks. The report is written to `output/validation-summary.txt`. The audit logger stores canonicalized AuditEvent records linked by SHA-256 hashes; protect the log file and its signing/retention environment operationally because a local hash chain alone does not provide external immutability.

The examples are synthetic and intended for engineering evaluation, not clinical use. Confirm the exact GUPZ/HASP-Paramedicus exchange requirements, current Nictiz profile versions, SNOMED/LOINC bindings, and Dutch governance obligations with your integration partners.
