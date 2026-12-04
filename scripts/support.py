"""Check document-grounded numeric, sample, comparison, and causal claims."""
from decimal import Decimal
import re
import unicodedata


NUMBER = re.compile(r"(?<![\w.])[+−-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:[eE][+−-]?\d+)?")
SAMPLE = re.compile(r"(?i)(\d+(?:,\d{3})*)\s+(?:(?:baseline|scheduled|fixed|pilot|nominal|experimental|treatment|control)\s+)*(plant|patient|participant|sample|lot|batch|animal|specimen|cell|site|subject)s?\b")
CN_SAMPLE = re.compile(r"(\d+)\s*(?:株|名|例|批|个|只|份)?\s*(植物|患者|受试者|样本|原料|批次|动物|细胞|地点)")
CAUSE = re.compile(r"(?i)\b(?:caused|causes|cause of|led to|leads to|because of|due to|attributable to)\b|导致|造成|归因于")
NEGATIVE = re.compile(r"(?i)\b(?:not|no|cannot|unclear|unknown|unproven|may|might|whether|didn't|doesn't|unresolved|without)\b|未|不能|尚|不可|不确定|是否|可能")
ENTITY_ALIASES = {"植物": "plant", "患者": "patient", "受试者": "subject", "样本": "sample",
                  "原料": "lot", "批次": "batch", "动物": "animal", "细胞": "cell", "地点": "site"}
WORDS = {"zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
         "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13,
         "fourteen": 14, "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18,
         "nineteen": 19, "twenty": 20}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def normalized(text):
    return " ".join(unicodedata.normalize("NFKC", text).split()).casefold()


def number(text):
    return Decimal(text.replace(",", "").replace("−", "-"))


def numbers(text):
    return [number(item.group()) for item in NUMBER.finditer(text)]


def sample_pairs(text):
    text = re.sub(r"\b(" + "|".join(WORDS) + r")\b(?=\s+\w+s?\b)",
                  lambda m: str(WORDS[m.group().lower()]), text, flags=re.I)
    pairs = {(number(n), entity.casefold()) for n, entity in SAMPLE.findall(text)}
    return pairs | {(number(n), ENTITY_ALIASES[entity]) for n, entity in CN_SAMPLE.findall(text)}


def tokens_for_claim(text):
    values = numbers(text)
    if values:
        return values
    return [Decimal(WORDS[m.group().lower()]) for m in re.finditer(
        r"\b(" + "|".join(WORDS) + r")\b", text, re.I)]


def source_text(source):
    proof = source["locator_check"]
    if proof["kind"] == "csv_cell":
        return str(proof["value"])
    return proof.get("quote", "")


def tabular(source, column):
    proof = source["locator_check"]
    if proof["kind"] == "csv_cell":
        require(column is None, "CSV evidence already selects a column")
        return str(proof["value"])
    quote = source_text(source)
    require(quote.strip().startswith("|") and "\n" not in quote, "numeric column needs a single anchored table row")
    cells = [part.strip() for part in quote.strip().strip("|").split("|")]
    require(type(column) is int and 1 <= column <= len(cells), "source column is out of range")
    return cells[column - 1]


def mention(text, fragment):
    return bool(re.search(r"(?<!\w)" + re.escape(normalized(fragment)) + r"(?!\w)", normalized(text)))


UNIT_PATTERNS = {
    "kwh": r"\b(?:kwh|kilowatt[- ]hours?)\b|千瓦时",
    "kw": r"\b(?:kw|kilowatts?)\b(?![- ]hours?\b)|千瓦(?!时)",
    "%": r"%|\bpercent\b|百分之",
    "kg": r"\b(?:kg|kilograms?)\b|千克|公斤",
    "mg": r"\b(?:mg|milligrams?)\b|毫克",
}


def checked_units(text):
    return {name for name, pattern in UNIT_PATTERNS.items() if re.search(pattern, text, re.I)}


def named_table_values(span, excerpts):
    """Bind exact group names to adjacent values when one anchored row is unambiguous."""
    rows = [[x.strip() for x in text.strip().strip("|").split("|")]
            for text in excerpts if text.strip().startswith("|") and "\n" not in text]
    if len(rows) != 2:
        return None
    data_rows = [row for row in rows if len(row) > 2 and all(NUMBER.fullmatch(cell) for cell in row[1:])]
    if len(data_rows) != 1:
        return None
    values = data_rows[0]
    header = next(row for row in rows if row is not values)
    if len(header) != len(values):
        return None
    matches = []
    for label, expected in zip(header[1:], values[1:]):
        label = re.sub(r"\s*\([^()]*\)\s*$", "", label)
        match = re.search(r"(?<!\w)" + re.escape(label) +
                          r"(?!\w)\s*(?:used|was|were|=|:|为|是|用了)?\s*(" + NUMBER.pattern + r")", span, re.I)
        if match:
            matches.append((label, number(match.group(1)), number(expected)))
    if len(matches) < 2:
        return None
    for label, actual, expected in matches:
        require(actual == expected, f"named comparison {label!r}: source value is {expected}, not {actual}")
    return {"kind": "named_comparator_values", "groups": [[label,str(expected)] for label,_,expected in matches]}


def verify_support(claim, sources):
    """Return performed checks. Text judgment still requires a reviewer."""
    span = unicodedata.normalize("NFKC", claim["span"])
    if claim["classification"] not in {"supported", "inference"}:
        # These markers are only review states; they do not support an asserted fact.
        return []
    anchors = {item["evidence_id"]: item for item in sources}
    excerpts = [source_text(item) for item in sources]
    derived = set()
    outcomes = []
    for transcription in claim.get("manual_source_excerpts", []):
        evidence_id = transcription["evidence_id"]
        proof = anchors[evidence_id]
        require(proof["check_result"] in {"manual_review_declared", "pdf_page_exists"},
                "a manual transcription requires evidence located for visual inspection")
        require(all(isinstance(transcription.get(key), str) and transcription[key].strip()
                    for key in ("text", "location")), "manual transcription needs verbatim text and visual location")
        excerpts.append(transcription["text"])
        outcomes.append({"kind": "reviewed_transcription", "evidence_id": evidence_id,
                         "location": transcription["location"], "text": transcription["text"]})
    matched_groups = named_table_values(span, excerpts)
    if matched_groups:
        outcomes.append(matched_groups)
    for test in claim.get("support_checks", []):
        kind = test["kind"]
        if kind in {"ordered_values", "difference"}:
            source = anchors[test["evidence_id"]]
            columns = test["columns"]
            require(len(columns) == 2 and columns[0] != columns[1], "choose two distinct source columns")
            left, right = [number(tabular(source, col)) for col in columns]
            expected = [left, right] if kind == "ordered_values" else [left - right]
            selected = test.get("claim_fragment", span)
            require(selected in span and tokens_for_claim(selected) == expected,
                    f"{kind} differs from source order/calculation: expected {expected}")
            if kind == "difference":
                derived.update(expected)
            if "group" in test:
                group = test["group"]
                require(mention(span, group) and mention(source_text(source), group),
                        f"comparison condition {group!r} differs from source")
            if "header_evidence_id" in test:
                header = anchors[test["header_evidence_id"]]
                names = [tabular(header, col) for col in columns]
                names = [re.sub(r"\s*\([^()]*\)\s*$", "", name) for name in names]
                claims = [normalized(span).find(normalized(name)) for name in names]
                require(0 <= claims[0] < claims[1], f"comparison groups must appear in source order: {names}")
            outcomes.append({"kind": kind, "evidence_id": test["evidence_id"], "values": [str(v) for v in expected]})
        elif kind == "quote_support":
            excerpt = test["excerpt"]
            require(isinstance(excerpt, str) and excerpt.strip() and
                    normalized(excerpt) in normalized(source_text(anchors[test["evidence_id"]])),
                    "review excerpt is absent from the verified source anchor")
            outcomes.append({"kind": kind, "evidence_id": test["evidence_id"], "excerpt": excerpt})
        else:
            raise ValueError(f"unsupported claim check: {kind}")
    claims_numbers = set(numbers(span))
    anchored = {v for excerpt in excerpts for v in numbers(excerpt)}
    missing = claims_numbers - anchored - derived
    require(not missing, f"numbers absent from cited evidence or verified calculation: {', '.join(map(str, sorted(missing)))}")
    if claims_numbers:
        outcomes.append({"kind": "numeric_anchors", "values": [str(v) for v in sorted(claims_numbers)]})
    checked = checked_units(span)
    available_units = {unit for excerpt in excerpts for unit in checked_units(excerpt)}
    require(checked <= available_units, f"measurement unit absent from cited evidence: {', '.join(sorted(checked - available_units))}")
    if checked:
        outcomes.append({"kind": "unit_anchors", "units": sorted(checked)})
    spans = sample_pairs(span)
    entities = {item for excerpt in excerpts for item in sample_pairs(excerpt)}
    require(spans <= entities, "sample count refers to a different or unsupported entity")
    if spans:
        outcomes.append({"kind": "sample_entities", "values": [[str(n), text] for n,text in sorted(spans)]})
    if CAUSE.search(span) and not NEGATIVE.search(span):
        basis_id = claim.get("causal_basis_id")
        basis = source_text(anchors[basis_id]) if basis_id in anchors else ""
        require(basis and CAUSE.search(basis) and not NEGATIVE.search(basis),
                "asserted causation lacks an affirmative causal source; qualify or mark unresolved")
        outcomes.append({"kind":"causal_source_anchor", "evidence_id":basis_id})
    return outcomes
