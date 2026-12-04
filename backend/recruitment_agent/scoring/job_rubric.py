"""Build a role-specific baseline without an external model or a saved draft."""
import re

from recruitment_agent.scoring.schemas import RubricCriterion

_HEADINGS = {
    "required": (
        r"(?:required|essential|minimum|mandatory|must[ -]have)(?: technical)?"
        r"(?: skills| qualifications| requirements| experience)?"
        r"(?: (?:and|&) responsibilities)?"
        r"|what you(?:'ll| will) need|requirements|qualifications"
    ),
    "duties": r"(?:key |main |core |job )?responsibilities|duties|what you(?:'ll| will) do",
    "ignore": (
        r"(?:preferred|desirable|nice[ -]to[ -]have|bonus|optional)"
        r"(?: skills| qualifications| requirements| experience)?"
        r"|benefits|compensation|about (?:us|the company)|how to apply"
        r"|equal opportunity(?: statement)?"
    ),
    "context": r"about the role|role overview|job description|role summary|overview|summary",
}
_ROW_MARKER = re.compile(r"^(?:[-*•–—]\s*|\d+[.)]\s+)")
_OPTIONAL_LINE = re.compile(
    r"\b(?:preferred|optional|desirable|nice[ -]to[ -]have|a plus|not required)\b", re.I
)


def baseline_criteria(title: str, description: str) -> list[RubricCriterion]:
    sections: dict[str, list[str]] = {"required": [], "duties": [], "context": []}
    section = "context"
    for raw in description.splitlines():
        line = raw.strip().strip("# ").replace("**", "").strip()
        line = _ROW_MARKER.sub("", line)
        if not line:
            continue
        label, separator, detail = line.partition(":")
        label = label.strip().replace("’", "'").casefold()
        heading = next(
            (key for key, pattern in _HEADINGS.items() if re.fullmatch(pattern, label)), None
        )
        if heading:
            section = heading
            line = detail.strip() if separator else ""
        if section != "ignore" and line and line.casefold() != title.strip().casefold():
            sections[section].extend(
                part.strip() for part in line.split(";")
                if part.strip() and not _OPTIONAL_LINE.search(part)
            )

    required = list(dict.fromkeys(sections["required"]))
    duties = list(dict.fromkeys(sections["duties"]))
    rows: list[tuple[str, str, bool]] = []
    if required:
        for index, requirement in enumerate(required[:4], start=1):
            name = " ".join(requirement.split()[:9]).rstrip(".,;:")[:100]
            rows.append((f"{index}. {name}", requirement, True))
        if len(required) > 4:
            rows.append(("Additional requirements", "; ".join(required[4:]), True))
        if duties:
            rows.append(("Role responsibilities", "; ".join(duties), False))
    elif duties:
        rows.append(("Role responsibilities", "; ".join(duties), False))
    else:
        description_context = "; ".join(sections["context"])
        rows.append((
            "Role requirements",
            description_context or f"Look for direct resume evidence of work relevant to {title}.",
            False,
        ))

    duties_weight = 25 if required and duties else 0
    weighted_count = len(rows) - bool(duties_weight)
    weight, remainder = divmod(100 - duties_weight, weighted_count)
    return [
        RubricCriterion(
            name=name,
            description=detail[:1000],
            weight=duties_weight if index == weighted_count else weight + (index < remainder),
            required=must_have,
        )
        for index, (name, detail, must_have) in enumerate(rows)
    ]
