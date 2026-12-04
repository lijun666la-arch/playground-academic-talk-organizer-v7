"""Inventory and review the claim-bearing objects in the delivered PPTX."""
import argparse
from collections import Counter
import json
from pathlib import Path
import re
import subprocess
import sys

from deck import digest, read_deck, require, slide_state
from evidence import check_locator
from support import verify_support


SENTENCES = re.compile(r"(?<=[。！？])|(?<=[.!?])\s+(?=[A-Z0-9])")
KINDS = {"supported", "inference", "proposal", "non_claim", "unverified"}
RENDER_REVIEW = "inspected"


def paragraphs(frame):
    for paragraph in frame.paragraphs:
        for line in paragraph.text.split("\v"):
            yield from (part.strip() for part in SENTENCES.split(line) if part.strip())


def chart_contents(chart):
    chart_space = chart._chartSpace
    for series_index, series in enumerate(chart_space.xpath(".//c:ser"), 1):
        for part in ("tx", "cat", "val", "xVal", "yVal", "bubbleSize"):
            for pos, value in enumerate(series.xpath(f"./c:{part}//c:v"), 1):
                if value.text and value.text.strip():
                    yield f"series{series_index}/{part}{pos}", value.text.strip()
    for pos, value in enumerate(chart_space.xpath(".//a:t"), 1):
        if value.text and value.text.strip():
            yield f"label{pos}", value.text.strip()


def shape_contents(shapes, prefix=""):
    from pptx.enum.shapes import MSO_SHAPE_TYPE
    from pptx.oxml.ns import qn

    for shape in shapes:
        shape_id = f"{prefix}s{shape.shape_id}"
        if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
            yield from shape_contents(shape.shapes, f"{shape_id}/")
            continue
        if shape.has_text_frame:
            for index, content in enumerate(paragraphs(shape.text_frame), 1):
                yield f"{shape_id}/text{index}", "text", content
        if shape.has_table:
            for row, item in enumerate(shape.table.rows, 1):
                for col, cell in enumerate(item.cells, 1):
                    if cell.is_spanned:
                        continue
                    for index, content in enumerate(paragraphs(cell.text_frame), 1):
                        yield f"{shape_id}/r{row}c{col}/{index}", "table_cell", content
        if shape.has_chart:
            for pos, content in chart_contents(shape.chart):
                yield f"{shape_id}/chart/{pos}", "chart_token", content
        if not shape.has_text_frame and not shape.has_table:
            node = next(shape._element.iter(qn("p:cNvPr")), None)
            alt = (node.get("descr") or node.get("title")) if node is not None else None
            yield f"{shape_id}/visual", "visual_review", f"{shape.name} ({shape.shape_type})" + (f": {alt}" if alt else "")
        if shape.has_text_frame and any(element.tag.endswith(("}oMath", "}oMathPara"))
                                        for element in shape._element.iter()):
            yield f"{shape_id}/formula", "visual_review", f"{shape.name}: embedded equation"


def generated_note_metadata(page):
    if page["notes_action"] not in {"created", "replaced"}:
        return set()
    lines = {f"{page['seconds']} s"}
    for record in page.get("evidence", []):
        src = f"{record['evidence_id']} · {record['source']}" if record.get("evidence_id") else record["source"]
        lines.add(f"[{src}] {record['locator']} — {record['supports']}")
    return lines


def inventory(pptx, evidence):
    deck_sha = digest(pptx)
    require(evidence["sha256"] == deck_sha, "evidence map is stale for this PPTX")
    deck = read_deck(pptx)
    require(len(deck.slides) == len(evidence["slides"]), "page count differs from evidence map")
    units = []
    for page_number, (slide, row) in enumerate(zip(deck.slides, evidence["slides"]), 1):
        require(row["slide"] == page_number and row["actual_notes"] == slide_state(slide)[1],
                f"slide {page_number}: stale notes in evidence map")
        for location, kind, value in shape_contents(slide.shapes):
            units.append({"id": f"p{page_number}/{location}", "slide": page_number, "kind": kind, "text": value})
        note_lines = []
        metadata = generated_note_metadata(row)
        if slide.has_notes_slide:
            frame = slide.notes_slide.notes_text_frame
            if frame is not None:
                for paragraph in frame.paragraphs:
                    for part in paragraph.text.split("\v"):
                        if part.strip() not in metadata:
                            note_lines.extend(s.strip() for s in SENTENCES.split(part) if s.strip())
        for index, text in enumerate(note_lines, 1):
            units.append({"id": f"p{page_number}/notes/{index}", "slide": page_number, "kind": "notes", "text": text})
    return {"case_id": evidence["case_id"], "pptx_sha256": deck_sha, "slides": len(deck.slides), "units": units}


def review_coverage(pptx, evidence, review, source_root):
    extracted = inventory(pptx, evidence)
    require(review["case_id"] == extracted["case_id"] and review["pptx_sha256"] == extracted["pptx_sha256"],
            "claim review belongs to a different case or PPTX revision")
    require(isinstance(review["reviewer"], str) and review["reviewer"].strip(), "record who performed the review")
    for key in ("audience_fit_rationale", "timing_rationale", "selection_rationale"):
        require(isinstance(review.get(key), str) and review[key].strip(), f"missing review conclusion: {key}")
    require(review.get("rendered_pages_reviewed") == list(range(1, extracted["slides"] + 1)),
            "record actual visual review of all pages and template layers")
    by_id = {}
    for entry in review["units"]:
        require(entry["id"] not in by_id, f"duplicate unit: {entry['id']}")
        by_id[entry["id"]] = entry
    missing = {item["id"] for item in extracted["units"]} - by_id.keys()
    unexpected = by_id.keys() - {item["id"] for item in extracted["units"]}
    require(not missing and not unexpected, f"unreviewed or stale units: {', '.join(sorted(missing | unexpected))}")
    page_evidence = {row["slide"]: {item["evidence_id"]: item for item in row.get("evidence", [])
                                    if item.get("evidence_id")} for row in evidence["slides"]}
    verified = {}
    source_paths = {}
    rows = []
    for unit in extracted["units"]:
        entry = by_id[unit["id"]]
        require(entry["text"] == unit["text"], f"{unit['id']}: text changed since review")
        units_claims = entry["claims"]
        require(isinstance(units_claims, list) and units_claims, f"{unit['id']}: review classification missing")
        if unit["kind"] == "visual_review":
            require(entry.get("visual_review") == RENDER_REVIEW, f"{unit['id']}: inspect the visual and its embedded labels")
        covered_chars = set()
        claims = []
        for claim in units_claims:
            span, classification = claim["span"], claim["classification"]
            require(isinstance(span, str) and span.strip() and span in unit["text"],
                    f"{unit['id']}: claim span must quote actual content")
            start = unit["text"].find(span)
            require(unit["text"].find(span, start + 1) == -1, f"{unit['id']}: use an unambiguous span")
            covered_chars.update(range(start, start + len(span)))
            require(classification in KINDS, f"{unit['id']}: invalid claim classification")
            require(isinstance(claim["reason"], str) and claim["reason"].strip(),
                    f"{unit['id']}: explain the classification and content decision")
            refs = claim.get("evidence_ids", [])
            require(isinstance(refs, list), f"{unit['id']}: evidence IDs must be a list")
            if classification in {"supported", "inference"}:
                require(refs, f"{unit['id']}: scientific claim requires source evidence")
            if classification == "inference":
                require(isinstance(claim.get("limit"), str) and claim["limit"].strip(),
                        f"{unit['id']}: inference requires a stated limit")
            source_records = []
            for evidence_id in refs:
                require(evidence_id in page_evidence[unit["slide"]], f"{unit['id']}: missing evidence {evidence_id}")
                proof = page_evidence[unit["slide"]][evidence_id]
                require(proof.get("strength", "").strip(), f"{evidence_id}: missing evidence strength")
                key = (unit["slide"], evidence_id)
                if key not in verified:
                    source_id = proof["source"]
                    if source_id not in source_paths:
                        path = (source_root / evidence["sources"][source_id]).resolve()
                        require(digest(path) == evidence["source_sha256"][source_id], f"source changed: {path.name}")
                        source_paths[source_id] = path
                    verified[key] = check_locator(source_paths[source_id], proof["locator_check"])
                source_records.append({"evidence_id": evidence_id, "source": evidence["sources"][proof["source"]],
                                       "locator": proof["locator"], "locator_check": proof["locator_check"],
                                       "check_result": verified[key], "strength": proof["strength"],
                                       "limit": proof.get("limit")})
            try:
                support_checks = verify_support(claim, source_records)
            except (ValueError, KeyError, TypeError, ArithmeticError) as error:
                raise ValueError(f"{unit['id']}: {error}") from error
            claims.append({**claim, "sources": source_records, "support_results": support_checks})
        uncovered = [c for i, c in enumerate(unit["text"]) if c.isalnum() and i not in covered_chars]
        require(not uncovered, f"{unit['id']}: part of {unit['text']!r} is unclassified")
        rows.append({**unit, "claims": claims, **({"visual_review": RENDER_REVIEW} if unit["kind"] == "visual_review" else {})})
    counts = Counter(claim["classification"] for row in rows for claim in row["claims"])
    return {**{key: review[key] for key in ("case_id", "pptx_sha256", "reviewer", "audience_fit_rationale",
                                            "timing_rationale", "selection_rationale", "rendered_pages_reviewed")},
            "status": "incomplete" if counts["unverified"] else "coverage_passed",
            "checked_units": len(rows), "classification_counts": dict(counts), "units": rows}


def markdown_review(report, evidence):
    def cell(text):
        return str(text).replace("|", "\\|").replace("\n", "<br>")

    lines = [f"# 逐条成稿审阅 · {report['case_id']}", "",
             f"- 验收状态：{report['status']}，审阅 {report['checked_units']} 个成稿对象。",
             f"- 听众适配：{report['audience_fit_rationale']}",
             f"- 汇报时长：{report['timing_rationale']}",
             f"- 取舍依据：{report['selection_rationale']}", ""]
    deferred = evidence.get("deferred_content", [])
    if deferred:
        lines.extend(["## 移出正片的内容", ""])
        for entry in deferred:
            lines.append(f"- {entry['topic']} → {entry['destination']}。{entry['reason']}")
        lines.append("")
    for page in evidence["slides"]:
        num = page["slide"]
        lines.extend([f"## 第 {num} 页", "", page.get("claim", ""), "",
                      f"取舍理由：{page.get('selection_reason', '')}", "",
                      "| 成稿对象与原句 | 结论类别 | 来源摘录、定位及强度 | 取舍理由与限制 |",
                      "| --- | --- | --- | --- |"])
        for unit in report["units"]:
            if unit["slide"] != num:
                continue
            for claim in unit["claims"]:
                citations = []
                for src in claim["sources"]:
                    anchor = src["locator_check"]
                    quote = anchor.get("quote") or anchor.get("value")
                    citations.append(f"{src['evidence_id']} · {src['source']} · {src['locator']} "
                                     f"〔{src['strength']}〕" + (f" · {quote}" if quote is not None else " · 见原件"))
                reasons = claim["reason"]
                if claim.get("limit"):
                    reasons += " 限制：" + claim["limit"]
                columns = [f"{unit['id']} · {claim['span']}", claim["classification"],
                           " / ".join(citations) or "—", reasons]
                lines.append("| " + " | ".join(cell(c) for c in columns) + " |")
        lines.append("")
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("presentation", type=Path)
    parser.add_argument("evidence", type=Path)
    parser.add_argument("--review", type=Path)
    parser.add_argument("--source-root", type=Path)
    parser.add_argument("--markdown", type=Path)
    args = parser.parse_args()
    try:
        evidence = json.loads(args.evidence.read_text(encoding="utf-8"))
        if args.review:
            require(args.source_root, "--source-root is required to verify original evidence")
            review = json.loads(args.review.read_text(encoding="utf-8"))
            result = review_coverage(args.presentation, evidence, review, args.source_root)
            if args.markdown:
                args.markdown.write_text(markdown_review(result, evidence), encoding="utf-8")
        else:
            result = inventory(args.presentation, evidence)
    except (ValueError, KeyError, TypeError, IndexError, OSError, AttributeError, subprocess.SubprocessError) as error:
        print(f"claims: {error}", file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return int(result.get("status") == "incomplete")


if __name__ == "__main__":
    sys.exit(main())
