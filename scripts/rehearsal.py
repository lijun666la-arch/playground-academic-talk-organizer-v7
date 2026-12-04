"""Check timing and trace selected facts into the written briefing."""
from decimal import Decimal
import re

from evidence import normalize


def require(condition, message):
    if not condition:
        raise ValueError(message)


def require_text(value, message):
    require(isinstance(value, str) and value.strip(), message)


def timed_pages(plan):
    timing = plan.get("delivery_timing")
    if timing is None:
        return [None] * len(plan["pages"])
    rates = {name: timing.get(name, default) for name, default in
             (("words_per_minute", 150), ("han_chars_per_minute", 240))}
    require(all(type(rate) in (int, float) and 0 < rate < float("inf") for rate in rates.values()),
            "delivery_timing rates must be positive finite numbers")
    threshold = timing.get("underfill_ratio", 0.70)
    require(type(threshold) in (int, float) and 0 <= threshold <= 1, "invalid underfill_ratio")
    result = []
    for index, page in enumerate(plan["pages"], 1):
        speech = " ".join((page["notes"], page.get("transition", "")))
        han = re.findall(r"[\u3400-\u9fff]", speech)
        words = re.findall(r"[^\W_]+(?:['’-][^\W_]+)*", re.sub(r"[\u3400-\u9fff]", " ", speech))
        overhead = page.get("read_pause_seconds", 0)
        require(type(overhead) in (int, float) and 0 <= overhead <= page["seconds"],
                f"slide {index}: invalid read/pause time")
        speech_seconds = 60 * (len(han) / rates["han_chars_per_minute"] + len(words) / rates["words_per_minute"])
        total = speech_seconds + overhead
        require(total <= page["seconds"],
                f"slide {index}: estimated {total:.1f}s exceeds {page['seconds']}s including reading and pauses")
        result.append({"estimated_seconds": round(total, 1), "read_pause_seconds": overhead,
                       "budget_seconds": page["seconds"], "han_chars": len(han), "words": len(words),
                       "underfilled": total < threshold * page["seconds"],
                       "rates": rates})
    return result


def check_brief(plan):
    if plan.get("story_review") != "linked":
        return
    pages = plan["pages"]
    criteria = plan["success_criteria"]
    require(isinstance(criteria, list) and criteria, "linked story requires observable success criteria")
    for item in criteria:
        require_text(item["check"], "missing success criterion")
        refs = item["slides"]
        require(isinstance(refs, list) and refs and all(type(n) is int and 1 <= n <= len(pages) for n in refs),
                "success criterion references absent slides")
    for index, page in enumerate(pages, 1):
        for key in ("role", "audience_takeaway", "selection_reason"):
            require_text(page.get(key), f"slide {index}: linked story requires {key}")
        if index < len(pages):
            require_text(page.get("transition"), f"slide {index}: missing transition to next slide")
    for item in plan.get("deferred_content", []):
        for key in ("topic", "reason", "destination"):
            require_text(item.get(key), f"content decision requires {key}")
    for item in plan.get("qa", []):
        require_text(item.get("audience_concern"), "Q&A requires the listener's underlying concern")


def expected_value(evidence, binding):
    anchor = evidence["locator_check"]
    if anchor["kind"] == "csv_cell":
        return str(anchor["value"])
    quote = anchor.get("quote", "")
    if anchor["kind"] in {"text", "pdf_page"} and quote and "source_column" in binding:
        cells = [part.strip() for part in quote.strip().strip("|").split("|")]
        column = binding["source_column"]
        require("|" in quote and "\n" not in quote and type(column) is int and 1 <= column <= len(cells),
                "source_column must select a cell in a single quoted pipe-delimited row")
        return cells[column - 1]
    require(anchor["kind"] in {"text", "pdf_page"} and quote.strip(),
            "a machine-checkable value needs a verified cell or exact source quotation")
    return quote.strip()


def select_value(slide, target):
    kind = target["kind"]
    if kind == "notes":
        frame = slide.notes_slide.notes_text_frame if slide.has_notes_slide else None
        lines = frame.text.splitlines() if frame is not None else []
        if lines and re.fullmatch(r"\d+ s", lines[0]):
            lines.pop(0)
            for index, line in enumerate(lines):
                if re.match(r"^\[[^]]+\] .* — ", line):
                    lines = lines[:index]
                    break
        return "\n".join(lines)
    if kind == "text":
        if "placeholder" in target:
            shape = slide.placeholders[target["placeholder"]]
        else:
            shape = next((shape for shape in slide.shapes if shape.shape_id == target["shape_id"]), None)
        require(shape is not None and shape.has_text_frame, "text target is absent")
        return shape.text
    if kind == "table_cell":
        tables = [shape.table for shape in slide.shapes if shape.has_table]
        table, row, column = (target[name] for name in ("table", "row", "column"))
        require(all(type(n) is int and n >= 1 for n in (table, row, column)), "table coordinates are 1-based")
        return tables[table - 1].cell(row - 1, column - 1).text
    if kind == "chart_value":
        charts = [shape.chart for shape in slide.shapes if shape.has_chart]
        chart, series, point = (target[name] for name in ("chart", "series", "point"))
        require(all(type(n) is int and n >= 1 for n in (chart, series, point)), "chart coordinates are 1-based")
        return str(charts[chart - 1].series[series - 1].values[point - 1])
    raise ValueError(f"unknown slide target: {kind}")


def check_written_facts(pages, slides):
    results = []
    failures = []
    for index, (page, slide) in enumerate(zip(pages, slides), 1):
        evidence = {entry.get("evidence_id"): entry for entry in page.get("evidence", [])}
        for binding in page.get("fact_bindings", []):
            evidence_id = binding["evidence_id"]
            target = binding["target"]
            try:
                expected = expected_value(evidence[evidence_id], binding)
                actual = select_value(slide, target)
                if target["kind"] == "chart_value":
                    matched = Decimal(actual) == Decimal(expected)
                elif target["kind"] in {"text", "notes"}:
                    matched = bool(re.search(r"(?<![\w.+−-])" + re.escape(normalize(expected)) +
                                             r"(?![\w.%])", normalize(actual)))
                else:
                    matched = normalize(actual) == normalize(expected)
                require(matched, f"source {expected!r} does not match delivered {target['kind']} ({actual[:140]!r})")
            except (ValueError, KeyError, IndexError, AttributeError, ArithmeticError, TypeError) as error:
                failures.append(f"slide {index}, {evidence_id}, target {target}: {error}")
                continue
            results.append({"slide": index, "evidence_id": evidence_id, "target": target,
                            "source_value": expected, "verified_value": expected if target["kind"] == "notes" else actual})
    require(not failures, "PPTX fact checks failed:\n" + "\n".join(failures))
    return results
