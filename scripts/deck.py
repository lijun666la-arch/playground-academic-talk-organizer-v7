"""Inspect, build, and render editable, source-mapped academic briefings."""
import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from zipfile import ZipFile

from evidence import verify_evidence
from rehearsal import check_brief, check_written_facts, timed_pages


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read_deck(path):
    from pptx import Presentation

    if path.suffix.lower() != ".potx":
        return Presentation(str(path))
    source_type = "application/vnd.openxmlformats-officedocument.presentationml.template.main+xml"
    target_type = "application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"
    stream = io.BytesIO()
    with ZipFile(path) as source, ZipFile(stream, "w") as target:
        for entry in source.infolist():
            data = source.read(entry)
            if entry.filename == "[Content_Types].xml":
                data = data.replace(source_type.encode(), target_type.encode())
            target.writestr(entry, data)
    stream.seek(0)
    return Presentation(stream)


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest() if hasattr(hashlib, "file_digest") else hashlib.sha256(stream.read()).hexdigest()


def write_json(path, data):
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def describe(shape):
    data = {"shape_id": shape.shape_id, "name": shape.name}
    if shape.is_placeholder:
        data.update(placeholder=shape.placeholder_format.idx, kind=str(shape.placeholder_format.type))
    if shape.has_text_frame:
        data["text"] = shape.text
    return data


def inspect(path):
    deck = read_deck(path)
    return {
        "size_emu": [deck.slide_width, deck.slide_height],
        "masters": [
            [{"name": layout.name, "part": str(layout.part.partname),
              "placeholders": [describe(shape) for shape in layout.placeholders]}
             for layout in master.slide_layouts]
            for master in deck.slide_masters
        ],
        "slides": [
            {"slide": index, "slide_id": slide.slide_id, "layout": str(slide.slide_layout.part.partname),
             "shapes": [describe(shape) for shape in slide.shapes]}
            for index, slide in enumerate(deck.slides, 1)
        ],
    }


def validate(plan, path):
    require(plan["mode"] in {"create", "edit"}, "mode must be create or edit")
    require(bool(plan["case_id"] and plan["audience"] and plan["goal"]), "case_id, audience and goal are required")
    pages = plan["pages"]
    require(len(pages) == plan["slide_count"] > 0, "page count does not match slide_count")
    require(isinstance(plan["duration_seconds"], int) and plan["duration_seconds"] > 0, "invalid duration_seconds")
    reserve = plan.get("qa_reserve_seconds", 0)
    require(isinstance(reserve, int) and reserve >= 0, "invalid qa_reserve_seconds")
    sources = plan["sources"]
    for source in sources.values():
        require((path.parent / source).is_file(), f"source missing: {source}")
    for index, page in enumerate(pages, 1):
        require(isinstance(page["seconds"], int) and page["seconds"] > 0, f"slide {index}: invalid seconds")
        require(page["claim"].strip() and page["notes"].strip(), f"slide {index}: missing claim or notes")
        if not page.get("evidence"):
            require(page.get("unverified_reason", "").strip(), f"slide {index}: missing evidence or explicit reason")
        for item in page.get("evidence", []):
            require(item["source"] in sources and item["locator"].strip() and item["supports"].strip(),
                    f"slide {index}: incomplete evidence reference")
    require(sum(page["seconds"] for page in pages) + reserve <= plan["duration_seconds"], "talk and Q&A exceed time budget")
    for item in plan.get("qa", []):
        require(1 <= item["slide"] <= len(pages), "Q&A slide out of range")
        require(all(item[key].strip() for key in ("question", "answer", "boundary")), "incomplete Q&A")


def fill(slide, bindings, base):
    from PIL import Image

    require(bool(bindings), "each new slide requires content bindings")
    for key, item in bindings.items():
        shape = slide.placeholders[int(key)]
        if isinstance(item, str):
            shape.text_frame.text = item
        elif "image" in item:
            image = base / item["image"]
            with Image.open(image) as asset:
                width, height = asset.size
            require(abs((width / height) / (shape.width / shape.height) - 1) <= .08,
                    f"placeholder {key} would crop the source figure")
            placed = shape.insert_picture(str(image))
            placed._element.xpath(".//p:cNvPr")[0].set("descr", item["alt"])
        elif "rows" in item:
            rows = item["rows"]
            require(rows and rows[0] and all(len(row) == len(rows[0]) for row in rows), "invalid table rows")
            if hasattr(shape, "insert_table"):
                table = shape.insert_table(len(rows), len(rows[0])).table
            else:
                from pptx.enum.shapes import PP_PLACEHOLDER

                require(shape.placeholder_format.type == PP_PLACEHOLDER.OBJECT,
                        f"placeholder {key} does not support tables")
                table = slide.shapes.add_table(len(rows), len(rows[0]), shape.left, shape.top,
                                               shape.width, min(shape.height, len(rows) * 570000)).table
                shape._element.getparent().remove(shape._element)
            for row_index, row in enumerate(rows):
                for cell_index, value in enumerate(row):
                    table.cell(row_index, cell_index).text = str(value)
        else:
            raise ValueError(f"unknown binding for placeholder {key}")


def edit_text(slide, edits, slide_number):
    for edit in edits:
        shape = next((item for item in slide.shapes if item.shape_id == edit["shape_id"]), None)
        require(shape is not None and shape.has_text_frame, f"slide {slide_number}: text shape unavailable")
        old, new = edit["old"], edit["new"]
        require(old and old != new, f"slide {slide_number}: invalid replacement")
        visible = shape.text
        match = visible.find(old)
        require(match >= 0 and visible.find(old, match + 1) < 0,
                f"slide {slide_number}: expected exactly one visible match")
        require("\n" not in old + new and "\v" not in old + new,
                f"slide {slide_number}: replacement must stay within a paragraph and line")
        for paragraph in shape.text_frame.paragraphs:
            # Fields and line breaks delimit contiguous runs. They must remain intact.
            groups = [[]]
            for element in paragraph._p:
                if element.tag.endswith("}r"):
                    groups[-1].append(element)
                elif element.tag.endswith(("}br", "}fld")):
                    groups.append([])
            wrappers = {run._r: run for run in paragraph.runs}
            for elements in groups:
                runs = [wrappers[element] for element in elements]
                text = "".join(run.text for run in runs)
                start = text.find(old)
                if start >= 0:
                    replace_in_runs(runs, start, old, new)
                    break
            else:
                continue
            break
        else:
            raise ValueError(f"slide {slide_number}: match crosses a field, line, or paragraph boundary")


def replace_in_runs(runs, start, old, new):
    end = start + len(old)
    offset = 0
    touched = []
    for run in runs:
        right = offset + len(run.text)
        if max(start, offset) < min(end, right):
            touched.append((run, max(0, start - offset), min(end, right) - offset))
        offset = right
    for index, (run, left, right) in enumerate(touched):
        # Keep all original formatting runs. Consume replacement characters in
        # the original covered lengths, with any additional text in the final run.
        count = right - left if index < len(touched) - 1 else len(new)
        run.text = run.text[:left] + new[:count] + run.text[right:]
        new = new[count:]


def add_notes(slide, page):
    frame = slide.notes_slide.notes_text_frame
    require(frame is not None, "notes master has no body placeholder")
    lines = [f"{page['seconds']} s", page["notes"]]
    if page.get("transition"):
        lines.append(page["transition"])
    for item in page.get("evidence", []):
        source = f"{item['evidence_id']} · {item['source']}" if item.get("evidence_id") else item["source"]
        lines.append(f"[{source}] {item['locator']} — {item['supports']}")
    if page.get("unverified_reason"):
        lines.append(page["unverified_reason"])
    frame.text = "\n".join(lines)


def slide_state(slide):
    notes = slide.notes_slide.notes_text_frame if slide.has_notes_slide else None
    return slide._element.xml, notes.text if notes is not None else None


def template_state(deck):
    parts = [part for master in deck.slide_masters
             for part in (master.part, *(layout.part for layout in master.slide_layouts))]
    return {(str(part.partname), part.blob) for part in parts}, (deck.slide_width, deck.slide_height)


def build(path, output):
    plan = json.loads(path.read_text(encoding="utf-8"))
    validate(plan, path)
    check_brief(plan)
    timing = timed_pages(plan)
    locator_results = verify_evidence(plan, path.parent)
    base = (path.parent / plan["base"]).resolve()
    require(output.resolve() != base, "output must be a separate copy")
    deck = read_deck(base)
    template = template_state(deck)
    pages = plan["pages"]
    create = plan["mode"] == "create"
    if create:
        slides = deck.slides._sldIdLst
        for item in list(slides):
            deck.part.drop_rel(item.rId)
            slides.remove(item)
    else:
        require(len(deck.slides) == len(pages), "edit requires one plan page per original slide")
    before = [slide_state(slide) for slide in deck.slides] if not create else []
    notes_actions = []
    for index, page in enumerate(pages):
        if create:
            master, layout = page["layout"]
            require(master >= 0 and layout >= 0, "layout indexes must be nonnegative")
            slide = deck.slides.add_slide(deck.slide_masters[master].slide_layouts[layout])
            fill(slide, page["bindings"], path.parent)
            add_notes(slide, page)
            notes_actions.append("created")
        else:
            slide = deck.slides[index]
            edits = page.get("edits", [])
            edit_text(slide, edits, index + 1)
            replace_notes = page.get("replace_notes", bool(edits))
            require(type(replace_notes) is bool, "replace_notes must be a boolean")
            if replace_notes:
                add_notes(slide, page)
                notes_actions.append("replaced")
            else:
                notes_actions.append("preserved")
            if not edits:
                require(slide_state(slide)[0] == before[index][0], "untargeted slide contents changed")
            if not replace_notes:
                require(slide_state(slide)[1] == before[index][1], "preserved notes changed")
    output.parent.mkdir(parents=True, exist_ok=True)
    require(output.suffix == ".pptx", "output must end with .pptx")
    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        candidate = Path(temp) / output.name
        deck.save(candidate)
        written = read_deck(candidate)
        require(len(written.slides) == len(pages), "saved slide count mismatch")
        require(template_state(written) == template, "master, layout or slide size changed")
        for expected, actual in zip(deck.slides, written.slides):
            require(expected.slide_layout.part.partname == actual.slide_layout.part.partname,
                    "saved layout association changed")
            require(slide_state(expected) == slide_state(actual), "saved slide content or notes changed")
        written_facts = check_written_facts(pages, written.slides)
        os.replace(candidate, output)
    report = {
        "case_id": plan["case_id"], "mode": plan["mode"], "audience": plan["audience"], "goal": plan["goal"],
        "base": plan["base"], "base_sha256": digest(base), "pptx": output.name, "sha256": digest(output),
        "source_sha256": {key: digest(path.parent / value) for key, value in plan["sources"].items()},
        "locator_checks": locator_results, "delivered_fact_checks": written_facts,
        "talk_timing_review": {
            "estimated_seconds": round(sum(item["estimated_seconds"] for item in timing), 1),
            "underfilled_pages": [index for index, item in enumerate(timing, 1) if item["underfilled"]],
        } if any(item is not None for item in timing) else None,
        **{key: plan[key] for key in ("success_criteria", "claim_ceiling", "audience_profile",
                                     "deferred_content", "duration_seconds") if key in plan},
        "sources": plan["sources"], "talk_seconds": sum(page["seconds"] for page in pages),
        "qa_reserve_seconds": plan.get("qa_reserve_seconds", 0), "qa": plan.get("qa", []),
        "slides": [
            {"slide": index, "layout": slide.slide_layout.name, "layout_part": str(slide.slide_layout.part.partname),
             "notes_action": notes_actions[index - 1], "actual_notes": slide_state(slide)[1],
             "timing": timing[index - 1],
             **{key: page[key] for key in ("claim", "seconds", "evidence", "transition", "selection_reason",
                                            "unverified_reason", "edits", "replace_notes", "role", "visual", "audience_takeaway", "fact_bindings") if key in page}}
            for index, (slide, page) in enumerate(zip(written.slides, pages), 1)
        ],
    }
    write_json(output.with_suffix(".evidence.json"), report)
    return report


def render(path, output):
    office = shutil.which("soffice") or shutil.which("libreoffice")
    require(office, "no LibreOffice renderer found")
    deck = read_deck(path)
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as temp:
        staging = Path(temp)
        cmd = [office, f"-env:UserInstallation={(staging / 'profile').as_uri()}", "--headless",
               "--convert-to", "pdf:impress_pdf_Export", "--outdir", str(staging), str(path.resolve())]
        run = subprocess.run(cmd, capture_output=True, text=True, timeout=75)
        pdf = staging / f"{path.stem}.pdf"
        require(run.returncode == 0 and pdf.is_file(), f"Office export failed: {run.stderr or run.stdout}")
        info = shutil.which("pdfinfo")
        png = shutil.which("pdftoppm")
        count = None
        if info:
            metadata = subprocess.check_output([info, str(pdf)], text=True, timeout=15)
            count = int(next(line.split(":")[1] for line in metadata.splitlines() if line.startswith("Pages:")))
        previews = []
        if png:
            subprocess.run([png, "-r", "115", "-png", str(pdf), str(staging / "page")],
                           check=True, timeout=60)
            previews = sorted(staging.glob("page-*.png"), key=lambda p: int(p.stem.rsplit("-", 1)[1]))
            require(previews, "PDF rasterizer produced no pages")
            require(count in (None, len(previews)), "PDF page count differs from rasterizer")
            count = len(previews)
        require(count in (None, len(deck.slides)), "rendered page count differs from PPTX")
        fonts = shutil.which("pdffonts")
        font_report = subprocess.check_output([fonts, str(pdf)], text=True, timeout=15) if fonts else None
        final_pdf = output / pdf.name
        shutil.copyfile(pdf, final_pdf)
        names = []
        for number, image in enumerate(previews, 1):
            name = f"{path.stem}-slide-{number:02}.png"
            shutil.copyfile(image, output / name)
            names.append(name)
    version = subprocess.check_output([office, "--version"], text=True, timeout=15).strip()
    report = {"pptx": path.name, "pptx_sha256": digest(path), "pdf": final_pdf.name,
              "pdf_sha256": digest(final_pdf), "rendered_pages": count, "previews": names,
              "preview_sha256": {name: digest(output / name) for name in names},
              "renderer": version, "pdf_fonts": font_report, "visual_review": "pending"}
    write_json(output / f"{path.stem}.render.json", report)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("inspect", "build", "render"):
        command = commands.add_parser(name)
        command.add_argument("input", type=Path)
        if name != "inspect":
            command.add_argument("output", type=Path)
    args = parser.parse_args()
    try:
        action = {"inspect": inspect, "build": build, "render": render}[args.command]
        paths = (args.input,) if args.command == "inspect" else (args.input, args.output)
        print(json.dumps(action(*paths), indent=2, ensure_ascii=False))
    except (ValueError, OSError, TypeError, AttributeError, KeyError, IndexError, ImportError, subprocess.SubprocessError) as error:
        parser.exit(1, f"{args.command}: {type(error).__name__}: {error}\n")


if __name__ == "__main__":
    main()
