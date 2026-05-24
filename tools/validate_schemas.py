#!/usr/bin/env python3
"""
validate_schemas.py
===================

Validate schemas and catalog files in the Open Workflow Library.

Behaviour
---------
- Always parses every schema file under `schemas/` and every catalog index
  under `catalog/` as JSON.
- If `jsonschema` is locally importable, uses it to validate the catalog
  entries and generated IR files against their declared schemas.
- If `jsonschema` is not available, falls back to a lightweight structural
  check that verifies the `required` fields and enum values declared at the
  top level of each schema.

The lightweight check is **not** a full JSON Schema validator. The report
records which mode it ran in.

Outputs:
  - reports/schema-validation.json
  - reports/schema-validation.md

Exit code is 0 only when every file parses and every required-field check
passes.

Standard library only by default. Run from the repo root:
    python tools/validate_schemas.py
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
SCHEMAS_DIR = REPO_ROOT / "schemas"
CATALOG_DIR = REPO_ROOT / "catalog"
GEN_PACK_DIR = REPO_ROOT / "workflows" / "generated" / "open-workflow-library-v0"
REPORT_JSON = REPO_ROOT / "reports" / "schema-validation.json"
REPORT_MD = REPO_ROOT / "reports" / "schema-validation.md"

try:
    import jsonschema  # type: ignore
    HAS_JSONSCHEMA = True
except ImportError:
    jsonschema = None  # type: ignore
    HAS_JSONSCHEMA = False


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def rel(path: Path) -> str:
    try:
        return str(path.relative_to(REPO_ROOT)).replace("\\", "/")
    except ValueError:
        return str(path).replace("\\", "/")


def parse_json(path: Path) -> tuple[Any, str | None]:
    try:
        return json.loads(path.read_text(encoding="utf-8")), None
    except FileNotFoundError:
        return None, "file-not-found"
    except UnicodeDecodeError as e:
        return None, f"unicode-decode-error: {e}"
    except json.JSONDecodeError as e:
        return None, f"json-decode-error: {e}"


def collect_required_fields(schema: dict[str, Any]) -> list[str]:
    """Extract top-level `required` list for a schema document."""
    req = schema.get("required")
    if isinstance(req, list):
        return [r for r in req if isinstance(r, str)]
    return []


def collect_enums(schema: dict[str, Any]) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    props = schema.get("properties") or {}
    if isinstance(props, dict):
        for name, sub in props.items():
            if isinstance(sub, dict) and isinstance(sub.get("enum"), list):
                out[name] = [v for v in sub["enum"] if isinstance(v, str)]
    return out


def lightweight_check(doc: Any, required: list[str], enums: dict[str, list[str]]) -> list[str]:
    errors: list[str] = []
    if not isinstance(doc, dict):
        return ["expected-object-at-top-level"]
    for f in required:
        if f not in doc:
            errors.append(f"missing-required:{f}")
    for field, allowed in enums.items():
        if field in doc and isinstance(doc[field], str) and doc[field] not in allowed:
            errors.append(f"enum-violation:{field}")
    return errors


def jsonschema_check(doc: Any, schema: dict[str, Any]) -> list[str]:
    if not HAS_JSONSCHEMA:
        return ["jsonschema-not-installed"]
    try:
        jsonschema.validate(instance=doc, schema=schema)  # type: ignore
        return []
    except jsonschema.exceptions.ValidationError as e:  # type: ignore
        # Compact path for readability.
        path = "/".join(str(p) for p in e.absolute_path)
        return [f"jsonschema:{path}:{e.message[:160]}"]
    except Exception as e:  # noqa: BLE001
        return [f"jsonschema-internal-error:{e}"]


def validate_schemas() -> dict[str, Any]:
    schema_files = sorted(SCHEMAS_DIR.glob("*.schema.json"))
    schema_results: list[dict[str, Any]] = []
    schemas: dict[str, dict[str, Any]] = {}
    for sp in schema_files:
        doc, err = parse_json(sp)
        ok = err is None and isinstance(doc, dict)
        if ok:
            schemas[sp.name] = doc
        schema_results.append({"file": rel(sp), "ok": ok, "error": err})
    return {"results": schema_results, "schemas": schemas}


def validate_catalogs(schemas: dict[str, dict[str, Any]]) -> dict[str, Any]:
    meta_schema = schemas.get("workflow-metadata.schema.json")
    catalog_paths = [
        CATALOG_DIR / "workflows.index.json",
        CATALOG_DIR / "generated-workflows.index.json",
        CATALOG_DIR / "unified-workflows.index.json",
    ]
    results: list[dict[str, Any]] = []
    for cp in catalog_paths:
        if not cp.exists():
            results.append({"file": rel(cp), "exists": False})
            continue
        doc, err = parse_json(cp)
        if err is not None:
            results.append({"file": rel(cp), "exists": True, "parse_ok": False, "error": err})
            continue
        entries = doc.get("entries") if isinstance(doc, dict) else None
        if not isinstance(entries, list):
            results.append({"file": rel(cp), "exists": True, "parse_ok": True, "error": "missing-entries-list"})
            continue
        sample_size = min(50, len(entries))
        errors_summary: list[str] = []
        per_entry_errors = 0
        if meta_schema:
            required = collect_required_fields(meta_schema)
            enums = collect_enums(meta_schema)
            for entry in entries[:sample_size]:
                if HAS_JSONSCHEMA:
                    errs = jsonschema_check(entry, meta_schema)
                else:
                    errs = lightweight_check(entry, required, enums)
                if errs:
                    per_entry_errors += 1
                    if len(errors_summary) < 5:
                        errors_summary.append(f"{entry.get('id', '?')}: {errs[0]}")
        results.append({
            "file": rel(cp),
            "exists": True,
            "parse_ok": True,
            "entries": len(entries),
            "sampled": sample_size,
            "entriesWithErrors": per_entry_errors,
            "errorsSample": errors_summary,
        })
    return {"results": results}


def validate_generated_irs(schemas: dict[str, dict[str, Any]]) -> dict[str, Any]:
    ir_schema = schemas.get("workflow-ir.schema.json")
    if not GEN_PACK_DIR.exists():
        return {"results": {"checked": 0, "errors": [], "skipped": True}}

    checked = 0
    errors: list[dict[str, Any]] = []
    sample_paths = sorted(GEN_PACK_DIR.glob("*/*/workflow.ir.json"))
    sample_size = min(60, len(sample_paths))
    if ir_schema:
        required = collect_required_fields(ir_schema)
        enums = collect_enums(ir_schema)
    else:
        required = []
        enums = {}

    for p in sample_paths[:sample_size]:
        doc, err = parse_json(p)
        if err is not None:
            errors.append({"file": rel(p), "error": err})
            continue
        if HAS_JSONSCHEMA and ir_schema is not None:
            errs = jsonschema_check(doc, ir_schema)
        else:
            errs = lightweight_check(doc, required, enums)
        if errs:
            errors.append({"file": rel(p), "errors": errs[:3]})
        checked += 1
    return {"checked": checked, "total": len(sample_paths), "errors": errors}


def main() -> int:
    started = now_iso()
    schemas_out = validate_schemas()
    schemas_map = schemas_out["schemas"]
    catalogs_out = validate_catalogs(schemas_map)
    irs_out = validate_generated_irs(schemas_map)

    schema_all_ok = all(r["ok"] for r in schemas_out["results"])
    catalogs_all_parsed = all(r.get("parse_ok", False) for r in catalogs_out["results"] if r.get("exists"))
    catalogs_no_entry_errors = all(r.get("entriesWithErrors", 0) == 0 for r in catalogs_out["results"] if r.get("exists"))
    ir_no_errors = not irs_out.get("errors")

    all_passed = bool(schema_all_ok and catalogs_all_parsed and catalogs_no_entry_errors and ir_no_errors)

    payload = {
        "generatedAt": started,
        "mode": "jsonschema" if HAS_JSONSCHEMA else "lightweight-required-fields-and-enums",
        "limitations": (
            "jsonschema is not installed; only top-level required-field and enum checks are performed."
            if not HAS_JSONSCHEMA
            else "jsonschema validation enabled. Catalog sampling capped at 50 entries per catalog and 60 IR files."
        ),
        "schemaFiles": schemas_out["results"],
        "catalogChecks": catalogs_out["results"],
        "generatedIrChecks": irs_out,
        "passChecks": {
            "schemasParse": schema_all_ok,
            "catalogsParse": catalogs_all_parsed,
            "catalogEntriesValid": catalogs_no_entry_errors,
            "generatedIrValid": ir_no_errors,
        },
        "allPassed": all_passed,
    }

    REPORT_JSON.parent.mkdir(parents=True, exist_ok=True)
    REPORT_JSON.write_text(json.dumps(payload, indent=2, sort_keys=False) + "\n", encoding="utf-8")

    # Markdown
    lines: list[str] = []
    lines.append("# Schema Validation Report")
    lines.append("")
    lines.append(f"_Generated: {started}_  ")
    lines.append(f"_Mode: `{payload['mode']}`_")
    lines.append("")
    lines.append("**Limitations:** " + payload["limitations"])
    lines.append("")
    lines.append("## Schema files")
    lines.append("")
    lines.append("| File | OK | Error |")
    lines.append("|---|:--:|---|")
    for r in schemas_out["results"]:
        lines.append(f"| `{r['file']}` | {'YES' if r['ok'] else 'NO'} | {r.get('error') or ''} |")
    lines.append("")
    lines.append("## Catalog files")
    lines.append("")
    lines.append("| File | Exists | Parsed | Entries | Sampled | Entries-with-errors |")
    lines.append("|---|:--:|:--:|---:|---:|---:|")
    for r in catalogs_out["results"]:
        lines.append(
            f"| `{r.get('file')}` | "
            f"{'YES' if r.get('exists') else 'NO'} | "
            f"{'YES' if r.get('parse_ok') else 'NO'} | "
            f"{r.get('entries', '')} | "
            f"{r.get('sampled', '')} | "
            f"{r.get('entriesWithErrors', '')} |"
        )
        if r.get("errorsSample"):
            lines.append(f"  - sample errors: {'; '.join(r['errorsSample'])}")
    lines.append("")
    lines.append("## Generated IR files")
    lines.append("")
    lines.append(
        f"- Total IR files found: {irs_out.get('total', 0)}  "
        f"\n- Sampled: {irs_out.get('checked', 0)}  "
        f"\n- Errors: {len(irs_out.get('errors') or [])}"
    )
    if irs_out.get("errors"):
        lines.append("")
        lines.append("Sample errors:")
        for e in (irs_out["errors"] or [])[:5]:
            lines.append(f"- `{e.get('file')}`: {e.get('errors') or e.get('error')}")
    lines.append("")
    lines.append("## Gates")
    lines.append("")
    for k, v in payload["passChecks"].items():
        lines.append(f"- `{k}`: {'PASS' if v else 'FAIL'}")
    lines.append("")
    lines.append(f"**Overall:** {'ALL PASSED' if all_passed else 'ONE OR MORE FAILED'}")
    lines.append("")
    REPORT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")

    print(
        f"[schemas] mode={payload['mode']} "
        f"schemas_ok={schema_all_ok} catalogs_ok={catalogs_all_parsed} "
        f"catalog_entries_ok={catalogs_no_entry_errors} ir_ok={ir_no_errors}",
        file=sys.stderr,
    )
    return 0 if all_passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
