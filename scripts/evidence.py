"""Verify source anchors and page-to-question links in a briefing plan."""
import csv
from functools import lru_cache
import json
from pathlib import Path
import re
import shutil
import subprocess
import unicodedata


def normalize(value):
    return " ".join(unicodedata.normalize("NFC", value).split()).casefold()


@lru_cache(maxsize=32)
def pdf_pages(path):
    for module in ("pypdf", "PyPDF2"):
        try:
            reader = __import__(module).PdfReader(str(path))
        except ImportError:
            continue
        return len(reader.pages)
    tool = shutil.which("pdfinfo")
    if tool:
        info = subprocess.check_output([tool, str(path)], text=True, timeout=15)
        match = re.search(r"^Pages:\s+(\d+)\s*$", info, re.MULTILINE)
        if match:
            return int(match[1])
    raise ValueError("PDF page verification requires pypdf or pdfinfo")


@lru_cache(maxsize=64)
def pdf_text(path, page):
    tool = shutil.which("pdftotext")
    if tool:
        return subprocess.check_output([tool, "-f", str(page), "-l", str(page),
                                        str(path), "-"], timeout=15).decode("utf-8")
    for module in ("pypdf", "PyPDF2"):
        try:
            reader = __import__(module).PdfReader(str(path))
        except ImportError:
            continue
        return reader.pages[page - 1].extract_text() or ""
    raise ValueError("PDF quotation verification requires pypdf or pdftotext")


def check_locator(path, check):
    kind = check["kind"]
    if kind == "text":
        quote = normalize(check["quote"])
        if not quote or quote not in normalize(path.read_text(encoding="utf-8-sig")):
            raise ValueError("source quotation not found")
        return "text_anchor_verified"
    if kind == "csv_cell":
        row, column = check["row"], check["column"]
        if type(row) is not int or type(column) is not int or min(row, column) < 1:
            raise ValueError("CSV row and column must be positive 1-based integers")
        with path.open(encoding="utf-8-sig", newline="") as stream:
            rows = list(csv.reader(stream, delimiter="\t" if path.suffix.lower() == ".tsv" else ","))
        if row > len(rows) or column > len(rows[row - 1]) or rows[row - 1][column - 1] != str(check["value"]):
            raise ValueError("CSV cell coordinates or value do not match source")
        return "table_cell_verified"
    if kind == "pdf_page":
        page = check["page"]
        if type(page) is not int or not 1 <= page <= pdf_pages(path):
            raise ValueError("PDF physical page is out of range")
        if "quote" in check:
            quote = normalize(check["quote"])
            if not quote or quote not in normalize(pdf_text(path, page)):
                raise ValueError("quotation not found on cited PDF page")
            return "pdf_page_and_anchor_verified"
        return "pdf_page_exists"
    if kind == "manual":
        if not check["reason"].strip() or not check["method"].strip():
            raise ValueError("manual check requires a method and a reason for using it")
        return "manual_review_declared"
    raise ValueError(f"unsupported locator check: {kind}")


def verify_evidence(plan, base):
    strict = plan.get("evidence_policy") == "checked"
    if plan.get("evidence_policy") not in (None, "checked"):
        raise ValueError("unsupported evidence_policy")
    sources = plan["sources"]
    known = {}
    records = []
    for page_number, page in enumerate(plan["pages"], 1):
        for record in page.get("evidence", []):
            evidence_id = record.get("evidence_id")
            check = record.get("locator_check")
            if strict and (not evidence_id or not check or not record.get("strength", "").strip()):
                raise ValueError(f"slide {page_number}: evidence ID, locator check and strength are required")
            if evidence_id:
                signature = json.dumps([record["source"], record["locator"], check], sort_keys=True)
                if evidence_id in known and known[evidence_id][0] != signature:
                    raise ValueError(f"{evidence_id}: reused for a different source or locator")
                known.setdefault(evidence_id, (signature, set()))[1].add(page_number)
            try:
                status = check_locator((base / sources[record["source"]]).resolve(), check) if check else "not_checked"
            except (ValueError, OSError, TypeError, KeyError, subprocess.SubprocessError) as error:
                raise ValueError(f"slide {page_number}, {evidence_id or record['locator']}: {error}") from error
            records.append({"slide": page_number, "evidence_id": evidence_id, "status": status})
    for index, item in enumerate(plan.get("qa", []), 1):
        refs = item.get("evidence_ids", [])
        if strict and (not isinstance(refs, list) or not refs):
            raise ValueError(f"Q&A {index}: evidence_ids must identify evidence on the cited slide")
        for evidence_id in refs:
            if evidence_id not in known or item["slide"] not in known[evidence_id][1]:
                raise ValueError(f"Q&A {index}: {evidence_id} is absent from slide {item['slide']}")
    return records
