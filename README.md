# nl-gupz-fhir-engine
nl-gupz-fhir-engine is an open-source, drop-in compliance layer for Dutch paramedical EHRs. It turns unstructured therapy notes into legally compliant HL7 FHIR R4 Bundles (Verwijsbericht, Eindrapportage), with Nictiz Zib2020 profiles, MedMij PGO API readiness, and NEN 7510 tamper-evident audit trails.

Why I built nl-gupz-fhir-engine;

Clinical Documentation Trap: Healthcare providers already lose 30% to 44% of consultation time to manual EHR data entry. Forcing therapists to manually fill out dozens of rigid Dutch Zib2020 fields causes massive user frustration and churn—yet sending unstructured notes gets rejected by GPs, insurers, and MedMij PGOs.

nl-gupz-fhir-engine eliminates both bottlenecks at once:
• Zero-Friction Structuring: Automatically parses raw therapist notes into the official 3-part HASP-Paramedicus clinical model (Envelop, Kern, and Dossiersamenvatting).
• Automated Compliance Gating: Maps clinical findings to SNOMED CT / LOINC codes and Nictiz Zib2020 profiles, blocking invalid payloads via automated HL7 FHIR Validator CI/CD checks before they ever reach a GP or PGO.
• Built-In Audit & PGO Readiness: Automatically generates hash-chained NEN 7510 AuditEvent logs and enforces MedMij OAuth2 access scopes out of the box.

How It Differs From Existing Technologies


Capability	Generic Open-Source FHIR Tools (e.g., HAPI FHIR, base Medplum)	Legacy Enterprise Middleware (e.g., Rhapsody, Mirth Consultancies)	nl-gupz-fhir-engine (This Solution)
Dutch Nictiz Zib2020 & HASP Support
	Built for global/US FHIR; fails on Dutch Zib2020 profiles, BSN validation, and Envelop/Kern splits.	Requires custom mapping from scratch for every Dutch standard.	Native out of the box—pre-configured for Nictiz Zib2020, Dutch AGB/BSN identifiers, and HASP-Paramedicus workflows.
Therapist Note -> FHIR Structuring
	Expects clean, pre-structured FHIR JSON as input.	Moves messages between servers; does not structure messy clinical notes.	Built-in HASP parser converts raw clinic notes into structured Verwijsbericht & Eindrapportage bundles.
Cost & Setup Time for Startups
	Free, but costs 4–8 weeks of senior engineering time to adapt to Dutch rules.	€15,000–€50,000+ in licensing and Dutch health-IT consulting fees.	$0 open-source microservice—runs in 30 seconds inside GitHub Codespaces or Docker with zero vendor lock-in.
NEN 7510 & MedMij Security
	Requires manual implementation of audit logging and PGO scope filters.	Complex enterprise configuration required.	Pre-wired with immutable SHA-256 AuditEvent logging and MedMij Bearer scope validation.

How It Differs From Existing TechnologiesExport to Sheets
