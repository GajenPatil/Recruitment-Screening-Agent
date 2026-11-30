import re

from recruitment_agent.ingestion.types import ExtractedBlock


def blind_resume_blocks(blocks: list[ExtractedBlock], name: str) -> list[ExtractedBlock]:
    """Remove explicit identity fields before building the scoring index."""
    name_parts = re.findall(r"[^\W\d_]+", name, re.UNICODE)
    name_pattern = (
        r"\b" + r"[\s_.-]+".join(map(re.escape, name_parts)) + r"\b" if name_parts else None
    )
    cleaned = []
    in_education = False
    for block in blocks:
        lines = []
        for line in block.text.splitlines():
            heading = line.strip(" #*:\t").lower()
            if re.fullmatch(
                r"(?:higher )?education|academic (?:background|qualifications)", heading
            ):
                in_education = True
                continue
            if re.fullmatch(
                r"(?:technical |core )?skills|(?:work |professional )?experience|"
                r"projects|certifications|professional summary|employment history",
                heading,
            ):
                in_education = False
            if in_education or re.match(
                r"^[\s#*|-]*(?:name|full name|gender|sex|pronouns|photo|picture|college|"
                r"university|school|education)\s*[:|]",
                line,
                re.I,
            ):
                continue
            line = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", line)
            line = re.sub(r"\b[\w.+-]+@[\w.-]+\.\w+\b", "[contact removed]", line)
            line = re.sub(
                r"\b(?:male|female|nonbinary|non-binary|he|she|him|her|his|hers|mr|mrs|ms)\b",
                "[redacted]",
                line,
                flags=re.I,
            )
            if name_pattern:
                line = re.sub(name_pattern, "[candidate]", line, flags=re.I)
            if re.search(
                r"\b(?:university|college|polytechnic|institute of technology)\b", line, re.I
            ):
                continue
            if line.strip():
                lines.append(line)
        if lines:
            cleaned.append(block.model_copy(update={"text": "\n".join(lines)}))
    return cleaned
