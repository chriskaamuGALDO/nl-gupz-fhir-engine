"""Command-line entrypoint for conversion and validation."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

import typer

from src.fhir_builder.zib2020_mapper import build_bundle
from src.parser.hasp_structurer import structure_intake
from src.security.audit_logger import append_audit_event, create_audit_event

app = typer.Typer(help="Convert Dutch paramedical notes into FHIR bundles.")


@app.command()
def convert(
    input_file: Path = typer.Argument(..., exists=True, readable=True, help="HASP input JSON"),
    output_file: Optional[Path] = typer.Option(None, "--output", "-o", help="Bundle output path"),
) -> None:
    """Structure input JSON and write a FHIR document Bundle."""
    try:
        raw = json.loads(input_file.read_text(encoding="utf-8"))
        bundle = build_bundle(structure_intake(raw))
    except (json.JSONDecodeError, ValueError) as exc:
        append_audit_event(create_audit_event("create", outcome=4, entity_type="Bundle"))
        typer.secho(f"Ongeldige invoer / Invalid input: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=1) from exc
    destination = output_file or Path("output") / f"{bundle['identifier']['value'].rsplit(':', 1)[-1]}.json"
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(bundle, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    append_audit_event(create_audit_event("create", entity_type="Bundle"))
    typer.echo(f"Wrote {destination}")


@app.command()
def validate(bundle_file: Path = typer.Argument(..., exists=True, readable=True)) -> None:
    """Perform local bundle shape validation."""
    bundle = json.loads(bundle_file.read_text(encoding="utf-8"))
    entries = bundle.get("entry", [])
    valid = bundle.get("resourceType") == "Bundle" and bool(entries) and entries[0].get("resource", {}).get("resourceType") == "Composition"
    append_audit_event(create_audit_event("execute", outcome=0 if valid else 4, entity_type="Bundle"))
    if not valid:
        typer.secho("Ongeldige FHIR Bundle / Invalid FHIR Bundle", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=1)
    typer.echo("Local FHIR Bundle checks passed.")


if __name__ == "__main__":
    app()
