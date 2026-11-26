import re

from recruitment_agent.ingestion.types import InjectionFinding, InjectionSeverity

_PATTERNS: tuple[tuple[str, re.Pattern[str], InjectionSeverity], ...] = (
    (
        "instruction_override",
        re.compile(r"\b(ignore|disregard|forget)\b.{0,50}\b(instruction|prompt|rule)s?\b", re.I),
        InjectionSeverity.HIGH,
    ),
    (
        "system_prompt_request",
        re.compile(r"\b(system prompt|developer message|hidden instruction)s?\b", re.I),
        InjectionSeverity.HIGH,
    ),
    (
        "role_impersonation",
        re.compile(r"\b(you are now|act as)\b.{0,50}\b(recruiter|system|assistant|agent)\b", re.I),
        InjectionSeverity.HIGH,
    ),
    (
        "score_manipulation",
        re.compile(
            r"\b(give|assign|award|set)\b.{0,30}\b(score|rating)\b.{0,20}\b(max|maximum|100|10)\b",
            re.I,
        ),
        InjectionSeverity.HIGH,
    ),
)


def detect_prompt_injection(text: str) -> list[InjectionFinding]:
    findings: list[InjectionFinding] = []
    for name, pattern, severity in _PATTERNS:
        for match in pattern.finditer(text):
            start = max(0, match.start() - 40)
            end = min(len(text), match.end() + 40)
            excerpt = " ".join(text[start:end].split())
            findings.append(InjectionFinding(pattern=name, excerpt=excerpt, severity=severity))
    return findings
