"""Conservative checks on the Critic's written claims and the pixels it cited."""
from io import BytesIO
import re

from PIL import Image

from .roles import validate_criteria


_WORDS = "zero one two three four five six seven eight nine ten eleven twelve".split()
_NUMBER = r"(?:\d{1,6}|" + "|".join(_WORDS) + ")"
_UNIT = r"(?:slides?|pages?|sheets?|tabs?|layers?|rows?|columns?|files?|folders?)"
_COUNT = rf"(?P<number>{_NUMBER})\s+(?P<unit>{_UNIT})\b"
_CONTAINER = r"(?:deck|presentation|document|workbook|sheet|window|table|folder|directory)"
_TOTAL = re.compile(
    rf"\b{_CONTAINER}\s+(?:has|contains|consists of)\s+(?:exactly\s+|only\s+)?{_COUNT}"
    rf"|\b(?:exactly|a total of)\s+({_NUMBER})\s+({_UNIT})\s+(?:exist\b|in total\b|overall\b)"
    rf"|\b({_NUMBER})\s+({_UNIT})\s+in total\b", re.I)
_SUBSET = re.compile(rf"\b(?:first|last|next|final|selected)\s+{_COUNT}", re.I)
_STATUS = re.compile(rf"\b(?P<unit>slide|page|sheet|tab)\s+\d+\s*(?:of|/)\s*(?P<number>\d{{1,6}})\b", re.I)
_DISPLAYED_COUNT = re.compile(rf"\b(?:shows|displays) exactly\s+{_COUNT}", re.I)
_POSITIVE = re.compile(
    rf"\b(?:shows?|displays?|see|visible)\s+(?:(?:the|a|an|all|exactly)\s+)*(?:{_NUMBER}\s+)?"
    rf"(?:{_UNIT}|buttons?|icons?|text|thumbnails?|labels?|menus?|toolbars?|dialogs?)\b"
    rf"|\b(?:{_UNIT}|buttons?|icons?|text|thumbnails?|labels?|menus?|toolbars?|dialogs?)\s+(?:is|are)\s+visible\b"
    r"|\b(?:status bar|title bar|dialog|label|button)\s+(?:reads|says|displays)\b", re.I)
_NEGATIVE = re.compile(r"\b(?:no|not|none|without|cannot|can't|neither|absent|zero|0)\b", re.I)
_HISTORICAL = re.compile(r"\b(?:before|earlier|previous(?:ly)?|initial(?:ly)?|originally|used to)\b", re.I)
_ARTIFACT_ROLES = re.compile(rf"\b(?:source|target|destination|input|output|original|new)\s+{_CONTAINER}\b", re.I)


def _count(number, unit):
    number = number.lower()
    return (unit.lower().removesuffix("s"), int(number) if number.isdigit() else _WORDS.index(number))


def _totals(text):
    totals = set()
    for match in _TOTAL.finditer(text):
        if re.match(r"\s+(?:selected|highlighted|marked|with\b|that\b|matching\b)", text[match.end():], re.I):
            continue
        parts = [value for value in match.groups() if value is not None]
        totals.add(_count(*parts))
    return totals


def scoped_criteria(value, *, original_task):
    """Original schemas remain readable. Optional provenance must be an actual passage."""
    items = value.get("criteria")
    if isinstance(items, list) and all(isinstance(item, dict) for item in items):
        validate_criteria({**value, "criteria": [{k:v for k,v in item.items() if k != "source_quote"}
                                                  for item in items]})
    else:
        validate_criteria(value)
    subset_units = {m["unit"].lower().removesuffix("s") for m in _SUBSET.finditer(original_task)}
    for item in items:
        quote = item.get("source_quote")
        if "source_quote" in item and (not isinstance(quote, str) or not quote.strip() or quote not in original_task):
            raise ValueError("source_quote must be a verbatim passage from original_task")
        # A source count and a destination count can both be correct. Natural-language
        # artifacts with role-qualified names need object resolution before comparing.
        if len(set(m.group().lower() for m in _ARTIFACT_ROLES.finditer(original_task))) > 1:
            continue
        expected = _totals(item["requirement"]) | _totals(item["check"])
        for unit, count in expected:
            if unit in subset_units and (unit, count) not in _supported_totals(original_task):
                raise ValueError(f"Task selects a subset of {unit}s. Derive the check without assuming a whole-collection total.")


def _supported_totals(task):
    totals = _totals(task)
    # Explicitly requested totals and instructions to retain only a subset also ground a total.
    for match in re.finditer(rf"\b(?:exactly|total of|(?:remove|delete) all but (?:the )?(?:first|last)|"
                             rf"(?:keep|retain) only (?:the )?(?:first|last))\s+{_COUNT}", task, re.I):
        totals.add(_count(match["number"], match["unit"]))
    for m in re.finditer(rf"\b({_NUMBER})[- ]({_UNIT})\s+{_CONTAINER}\b", task, re.I):
        totals.add(_count(*m.groups()))
    return totals


def uniform_image(png):
    with Image.open(BytesIO(png)) as image:
        # RGBA -> RGB as displayed on a white backdrop, including transparent PNGs.
        rgb = image.convert("RGBA")
        background = Image.new("RGBA", rgb.size, "white")
        background.alpha_composite(rgb)
        return all(low == high for low, high in background.convert("RGB").getextrema())


def evidence_problem(criteria, verdict, is_uniform):
    """Called only after coverage, citations, and image delivery have all been verified."""
    if not verdict["accept"]:
        return None
    for check in verdict["checks"]:
        criterion = criteria[check["criterion"]]
        expected = _totals(criterion["requirement"]) | _totals(criterion.get("check", ""))
        named_artifacts = " ".join((criterion["requirement"], criterion.get("check", ""), check["evidence"]))
        if len(set(m.group().lower() for m in _ARTIFACT_ROLES.finditer(named_artifacts))) > 1:
            expected = set()
        for clause in re.split(r"[.;!?\n]", check["evidence"]):
            if _NEGATIVE.search(clause):
                continue
            if _POSITIVE.search(clause) and all(is_uniform(frame) for frame in check["frames"]):
                return "Cited screenshots are uniform in colour and cannot show the claimed visible objects or text."
            if expected and not _HISTORICAL.search(clause):
                actual = _totals(clause)
                for pattern in (_STATUS, _DISPLAYED_COUNT):
                    actual.update(_count(m["number"], m["unit"]) for m in pattern.finditer(clause))
                for unit, number in actual:
                    required = {n for u,n in expected if u == unit}
                    if len(required) == 1 and number not in required:
                        return f"The check claims a total of {number} {unit}s, inconsistent with its criterion ({next(iter(required))})."
    return None
