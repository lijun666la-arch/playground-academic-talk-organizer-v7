"""Audit result.json against the supplied case and cross-check actual artifacts."""
import argparse
import json
from pathlib import Path
import sys

from claims import review_coverage

from deck import digest, read_deck, require, slide_state


TYPES = {"object", "array", "string", "integer", "number", "boolean", "null"}
SCHEMA_KEYS = {"$schema", "$ref", "properties", "required", "oneOf", "anyOf", "allOf", "$defs"}


def validate_contract(contract, result):
    if isinstance(contract, list):
        require(all(isinstance(name, str) and name for name in contract), "unsupported output_contract list")
        schema = {"type": "object", "required": contract}
    elif isinstance(contract, dict) and SCHEMA_KEYS.intersection(contract):
        schema = contract
    elif isinstance(contract, dict) and isinstance(contract.get("type"), (str, list)):
        schema = contract
    elif isinstance(contract, dict) and contract:
        properties = {}
        required = []
        for name, spec in contract.items():
            if isinstance(spec, str):
                spec = {"type": spec} if spec in TYPES else {"description": spec}
            require(isinstance(spec, dict) and spec, f"unsupported field specification: {name}")
            required_flag = spec.get("required", True)
            spec = dict(spec)
            if isinstance(required_flag, bool):
                spec.pop("required", None)
                if required_flag:
                    required.append(name)
            else:
                required.append(name)
            require(any(k in spec for k in ("type", "description", "enum", "const", "properties", "items", "$ref")),
                    f"unsupported field specification: {name}")
            properties[name] = spec
        schema = {"type": "object", "properties": properties, "required": required}
    else:
        raise ValueError("Unsupported output_contract format. Map it explicitly with --schema.")
    try:
        from jsonschema.validators import validator_for
    except ImportError:
        check_basic_schema(schema, result)
        return "basic_schema_and_required_fields"
    validator = validator_for(schema)
    validator.check_schema(schema)
    error = next(iter(validator(schema).iter_errors(result)), None)
    if error:
        raise ValueError(f"{error.json_path}: {error.message}")
    return "schema_and_required_fields"


def check_basic_schema(schema, value, path="$"):
    annotations = {"$schema", "title", "description", "default", "examples"}
    supported = {"type", "properties", "required", "items", "additionalProperties", "enum", "const"}
    unsupported = schema.keys() - annotations - supported
    require(not unsupported, f"{path}: install jsonschema to validate {', '.join(sorted(unsupported))}")
    matches = {"object": isinstance(value, dict), "array": isinstance(value, list),
               "string": isinstance(value, str), "integer": type(value) is int,
               "number": type(value) in (int, float), "boolean": type(value) is bool, "null": value is None}
    kinds = schema.get("type")
    if kinds is not None:
        kinds = [kinds] if isinstance(kinds, str) else kinds
        require(isinstance(kinds, list) and kinds and all(k in TYPES for k in kinds), f"{path}: invalid schema type")
        require(any(matches[k] for k in kinds), f"{path}: expected {' or '.join(kinds)}")
    if "const" in schema:
        require(type(value) is type(schema["const"]) and value == schema["const"], f"{path}: const does not match")
    if "enum" in schema:
        require(any(type(value) is type(item) and value == item for item in schema["enum"]),
                f"{path}: value not in enum")
    if isinstance(value, dict):
        missing = set(schema.get("required", [])) - value.keys()
        require(not missing, f"{path}: missing required fields: {', '.join(sorted(missing))}")
        properties = schema.get("properties", {})
        extra = schema.get("additionalProperties", True)
        for key, item in value.items():
            rule = properties.get(key, extra)
            require(rule is not False, f"{path}.{key}: additional property not allowed")
            if isinstance(rule, dict):
                check_basic_schema(rule, item, f"{path}.{key}")
    if isinstance(value, list) and "items" in schema:
        require(isinstance(schema["items"], dict), f"{path}: install jsonschema for this items rule")
        for index, item in enumerate(value):
            check_basic_schema(schema["items"], item, f"{path}[{index}]")


def artifact(root, rel):
    path = (root / rel).resolve()
    require(path.is_relative_to(root) and path.is_file() and path.stat().st_size > 0,
            f"artifact missing, empty, or outside output: {rel}")
    return path


def signature(path, expected):
    with path.open("rb") as stream:
        require(stream.read(len(expected)) == expected, f"incorrect file signature: {path.name}")


def field_value(result, field):
    value = result
    for name in field.split("."):
        value = value[int(name)] if isinstance(value, list) else value[name]
    return value


def declared_artifact(root, result, paths, role_field, suffix):
    if role_field:
        return artifact(root, field_value(result, role_field))
    matches = {path for path in paths if path.name.lower().endswith(suffix)}
    require(len(matches) == 1, f"declare one {suffix} artifact via an explicit role field")
    return matches.pop()


def audit(case_file, result_file, pptx_name, fields, schema_file, partial_reason,
          pptx_field=None, pdf_field=None, evidence_field=None, require_visual_review=False,
          claim_review_field=None, claim_source_root=None, claim_review=None, require_claim_review=False):
    case = json.loads(case_file.read_text(encoding="utf-8"))
    result = json.loads(result_file.read_text(encoding="utf-8"))
    require(isinstance(result, dict) and result.get("case_id") == case["case_id"],
            "result case_id differs from input")
    contract = json.loads(schema_file.read_text(encoding="utf-8")) if schema_file else case["output_contract"]
    check = validate_contract(contract, result)
    root = result_file.resolve().parent
    named = dict.fromkeys([*fields, *(field for field in (pptx_field, pdf_field, evidence_field, claim_review_field) if field)])
    checked_paths = [artifact(root, field_value(result, field)) for field in named]
    paths = [p.relative_to(root).as_posix() for p in checked_paths]
    report = {"case_id": case["case_id"], "contract_check": check, "declared_paths_checked": paths,
              "schema_source": str(schema_file or case_file)}
    if partial_reason:
        report.update(status="partial", reason=partial_reason)
        if not pptx_name and not pptx_field and not any(p.suffix.lower() == ".pptx" for p in checked_paths):
            return report
    pptx = declared_artifact(root, result, checked_paths, pptx_field, ".pptx")
    require(pptx.suffix.lower() == ".pptx", "expected editable PPTX")
    if pptx_name:
        require(pptx == artifact(root, pptx_name), "PPTX named on command line differs from result.json")
    slides = list(read_deck(pptx).slides)
    ev_path = artifact(root, pptx.with_suffix(".evidence.json").relative_to(root))
    if not partial_reason or evidence_field:
        require(ev_path == declared_artifact(root, result, checked_paths, evidence_field, ".evidence.json"),
                "evidence map declared in result.json differs from the PPTX evidence map")
    ev = json.loads(ev_path.read_text())
    require(ev["case_id"] == result["case_id"] and ev["pptx"] == pptx.name and ev["sha256"] == digest(pptx),
            "evidence map does not match the delivered PPTX")
    require(len(ev["slides"]) == len(slides), "evidence map page count differs from delivered PPTX")
    for index, (row, slide) in enumerate(zip(ev["slides"], slides), 1):
        require(row["slide"] == index and row["layout_part"] == str(slide.slide_layout.part.partname)
                and row["actual_notes"] == slide_state(slide)[1],
                f"evidence map, notes or layout differs on slide {index}")
    report.update(pptx=pptx.name, slides=len(slides), evidence_map_verified=True)
    require(not (claim_review_field and claim_review), "choose a claim review field or a relative file path")
    if require_claim_review and not partial_reason:
        require(claim_review_field or claim_review, "final acceptance requires a claim review")
    if claim_review_field or claim_review:
        require(claim_source_root, "supply --claim-source-root to verify original evidence")
        review_path = artifact(root, field_value(result, claim_review_field) if claim_review_field else claim_review)
        review = json.loads(review_path.read_text(encoding="utf-8"))
        coverage = review_coverage(pptx, ev, review, claim_source_root)
        if not partial_reason:
            require(coverage["status"] == "coverage_passed", "claim review contains unresolved statements")
        report["claim_review"] = {key: coverage[key] for key in ("status", "checked_units", "classification_counts")}

    if partial_reason:
        return report
    render_name = pptx.with_suffix(".render.json").relative_to(root)
    render = json.loads(artifact(root, render_name).read_text())
    require(render["pptx"] == pptx.name and render["pptx_sha256"] == ev["sha256"],
            "render record does not match the delivered PPTX")
    pdf = artifact(root, pptx.parent.relative_to(root) / render["pdf"])
    require(pdf == declared_artifact(root, result, checked_paths, pdf_field, ".pdf"),
            "PDF declared in result.json differs from the rendered PPTX")
    require(digest(pdf) == render["pdf_sha256"], "PDF hash differs from render record")
    signature(pdf, b"%PDF-")
    require(render["rendered_pages"] == len(slides), "verified PDF page count must match PPTX")
    previews = render["previews"]
    require(not previews or len(set(previews)) == len(previews) == len(slides), "preview list must cover each slide")
    for name in previews:
        preview = artifact(root, pptx.parent.relative_to(root) / name)
        signature(preview, b"\x89PNG\r\n\x1a\n")
        require(digest(preview) == render["preview_sha256"][name], f"stale preview: {name}")
    review = render["visual_review"]
    visually_reviewed = (isinstance(review, dict) and
                         review.get("pages_inspected") == list(range(1, len(slides) + 1)) and
                         review.get("findings") == [])
    if require_visual_review:
        require(visually_reviewed, "visual review is pending or has unresolved findings")
    report.update(status="passed" if visually_reviewed else "pending_visual_review", structural_status="passed",
                  pdf=pdf.name, preview_count=len(previews), visual_review=review)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", type=Path)
    parser.add_argument("result", type=Path)
    parser.add_argument("--pptx")
    parser.add_argument("--artifact-field", action="append", default=[])
    parser.add_argument("--pptx-field")
    parser.add_argument("--pdf-field")
    parser.add_argument("--evidence-field")
    parser.add_argument("--require-visual-review", action="store_true")
    parser.add_argument("--claim-review-field")
    parser.add_argument("--claim-review", help="relative claim review path inside output when the case has no field")
    parser.add_argument("--require-claim-review", action="store_true")
    parser.add_argument("--claim-source-root", type=Path)
    parser.add_argument("--schema", type=Path)
    parser.add_argument("--partial-reason")
    args = parser.parse_args()
    try:
        report = audit(args.case, args.result, args.pptx, args.artifact_field, args.schema, args.partial_reason,
                       args.pptx_field, args.pdf_field, args.evidence_field, args.require_visual_review,
                       args.claim_review_field, args.claim_source_root, args.claim_review, args.require_claim_review)
    except (ValueError, TypeError, KeyError, IndexError, OSError, ImportError) as error:
        print(f"audit: {error}", file=sys.stderr)
        return 1
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
