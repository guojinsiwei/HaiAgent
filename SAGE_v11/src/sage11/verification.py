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


_EXTREME = r"(?:highest|lowest|largest|smallest|greatest|fewest|most|least|maximum|minimum)"
_RANK = re.compile(rf"\b{_EXTREME}\b", re.I)
_VIEWPORT = re.compile(r"\b(?:visible|on.screen|currently displayed|this page|current page)\b", re.I)
_LOCAL_RANK = re.compile(
    rf"\b{_EXTREME}\s+(?:currently\s+)?visible\b|"
    rf"\b{_EXTREME}\b(?:\s+[\w-]+){{0,3}}\s+(?:among|of|on)\s+(?:the\s+)?"
    r"(?:visible|currently displayed|this page|current page)\b", re.I)
_COVERAGE = re.compile(
    r"\b(?:showing|displays?|compared|examined|checked)\s+(?:all\s+(?:\d+\s+)?(?:entries|items|rows|results)|"
    r"the (?:entire|complete) (?:list|collection|table))\b", re.I)
_SORT = re.compile(r"\b(?:sorted|ordered|ranked)\s+(?:(?:ascending|descending)\s+)?by\s+"
                   r"(?P<field>[^.,;:()]{1,60}?)(?=\s+(?:in|ascending|descending|from|with|and|at)\b|[.,;:()]|$)", re.I)
_TENTATIVE = re.compile(r"\b(?:not|never|cannot|unsorted|if|could|should|would|will)\b", re.I)
_FIRST = re.compile(r"\b(?:first|leading|topmost)\b|\bat the top\b", re.I)
_LAST = re.compile(r"\b(?:last|trailing|bottommost)\b|\bat the bottom\b", re.I)
_DIMENSION = re.compile(
    r"\b(?P<left>width|height)\s+(?:is\s+)?(?P<relation>greater than|exceeds|less than|<|>)\s+"
    r"(?P<right>width|height)\b(?:\s+units)?[,\s]+"
    r"(?:consistent with|confirming|indicating|implying)\s+(?:a\s+)?(?P<orientation>portrait|landscape)\b",
    re.I)


def _ordered_extreme(requirement, clauses):
    rank = _RANK.search(requirement)
    if not rank:
        return False
    maximize = rank.group().casefold() in {"highest", "largest", "greatest", "most", "maximum"}
    def words(text):
        return {w.removesuffix("s") for w in re.findall(r"[a-z]+", text.casefold())}

    metric = re.split(r"\b(?:in|among|from|of|on|within|is|at|for|that)\b|[.,;!?]",
                      requirement[rank.end():], maxsplit=1, flags=re.I)[0]
    for index, clause in enumerate(clauses):
        order = _SORT.search(clause)
        if not order or _TENTATIVE.search(clause):
            continue
        field = words(order["field"]) - {"the", "a", "number", "count", "or"}
        if not field or not field.issubset(words(metric)):
            continue
        descending = bool(re.search(r"\bdescending\b", clause[order.start():], re.I))
        ascending = bool(re.search(r"\bascending\b", clause[order.start():], re.I))
        if ascending == descending:
            continue
        # In reverse order, the extreme must be at the opposite end. A sort itself
        # does not establish which row was actually chosen. Check the associated
        # clause or its immediate continuation for the selected row's position.
        following = clauses[index+1] if index+1 < len(clauses) else ""
        position = clause + ("" if _TENTATIVE.search(following) else ". " + following)
        first, last = bool(_FIRST.search(position)), bool(_LAST.search(position))
        if first != last and first == (descending == maximize):
            return True
    return False


def _review_scope_issue(criteria, verdict, original_task):
    summary = verdict.get("evidence", "")
    for check in verdict["checks"]:
        criterion = criteria[check["criterion"]]
        scope = original_task or criterion.get("source_quote", criterion["requirement"])
        if (_RANK.search(scope) and not _VIEWPORT.search(scope)
                and _RANK.search(criterion["requirement"]) and _LOCAL_RANK.search(check["evidence"])):
            # An extreme on screen is also the global extreme when the whole collection was
            # covered or sorted. A model describing an absent or future sort supplies no evidence.
            clauses = re.split(r"[.;!?\n]", check["evidence"] + ". " + summary)
            full = any(_COVERAGE.search(c) and not _TENTATIVE.search(c) and not _VIEWPORT.search(c)
                       for c in clauses)
            if not full and not _ordered_extreme(criterion["requirement"], clauses):
                return ("The comparison only covers visible entries. Inspect the requested sort and "
                        "leading entry or verify the full comparison set.")

    # Only consider an explicit implication between two dimension labels and the orientation.
    # Bare numbers can be coordinates, cursor positions or measurements of another object.
    statements = [summary, *(c["evidence"] for c in verdict["checks"])]
    for statement in statements:
        for clause in re.split(r"[.;!?\n]", statement):
            if _HISTORICAL.search(clause) or re.search(r"\b(?:not|never|incorrectly|if)\b", clause, re.I):
                continue
            for match in _DIMENSION.finditer(clause):
                left, relation, right, orientation = (x.casefold() for x in match.groups())
                if left == right:
                    continue
                longer = left if relation in {"greater than", "exceeds", ">"} else right
                if (longer == "width") != (orientation == "landscape"):
                    return ("The stated dimension relationship conflicts with the claimed orientation. "
                            "Inspect the target object's labeled dimensions and orientation in its settings.")
    return None


def evidence_problem(criteria, verdict, is_uniform, *, original_task=None):
    """Called only after coverage, citations, and image delivery have all been verified."""
    if not verdict["accept"]:
        return None
    issue = _review_scope_issue(criteria, verdict, original_task)
    if issue:
        return issue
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
