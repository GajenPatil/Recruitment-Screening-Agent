"""Offline capstone benchmarks; all input resumes and expectations are synthetic."""

import math
import uuid
from pathlib import Path

import pytest
from docx import Document
from recruitment_agent.api.screening import _lexical_evidence, _local_screening_outcome
from recruitment_agent.ingestion.extractor import DoclingExtractor
from recruitment_agent.ingestion.validation import validate_resume_upload
from recruitment_agent.models import Candidate, ResumeDocument
from recruitment_agent.scoring.schemas import (
    RubricCriterion,
    RubricDefinition,
    RubricStatus,
    ScreeningOutcome,
)


def _resume_pdf(lines: list[str]) -> bytes:
    """Build a small text-layer PDF without an extra test dependency."""
    operators = ["BT /F1 12 Tf 48 740 Td 16 TL"]
    for line in lines:
        assert line.isascii() and not any(char in line for char in "()\\")
        operators.append(f"({line}) Tj T*")
    stream = "\n".join([*operators, "ET", ""]).encode("ascii")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        (
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792]"
            b" /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>"
        ),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        f"<< /Length {len(stream)} >>\nstream\n".encode("ascii") + stream + b"endstream",
    ]
    output = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for index, value in enumerate(objects, start=1):
        offsets.append(len(output))
        output.extend(f"{index} 0 obj\n".encode("ascii") + value + b"\nendobj\n")
    xref = len(output)
    output.extend(f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode("ascii"))
    for offset in offsets[1:]:
        output.extend(f"{offset:010d} 00000 n \n".encode("ascii"))
    output.extend(
        f"trailer\n<< /Root 1 0 R /Size {len(offsets)} >>\nstartxref\n{xref}\n%%EOF\n".encode(
            "ascii"
        )
    )
    return bytes(output)


@pytest.mark.parametrize(
    ("number", "ext"),
    [
        pytest.param(number, ext, id=f"resume-{number:02d}-{ext}")
        for ext, start in (("pdf", 1), ("docx", 16))
        for number in range(start, start + 15)
    ],
)
def test_extracts_thirty_distinct_synthetic_resumes(
    number: int, ext: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    if ext == "pdf":
        pytest.importorskip("pypdfium2")
    focus, evidence = [
        ("Frontend Engineer", "Built React components and improved keyboard navigation."),
        ("API Engineer", "Delivered FastAPI endpoints and PostgreSQL migrations."),
        ("Applied AI Engineer", "Built retrieval evaluation and measured citation correctness."),
    ][number % 3]
    identity = f"Synthetic profile {number:02d}"
    lines = [identity, focus, "Selected project", evidence]
    if number % 2 == 0:
        lines.insert(2, "Technical experience")

    source = tmp_path / f"resume-{number:02d}.{ext}"
    if ext == "pdf":
        source.write_bytes(_resume_pdf(lines))
    else:
        document = Document()
        document.add_heading(lines[0], level=1)
        for line in lines[1:]:
            document.add_paragraph(line)
        document.save(source)

    assert validate_resume_upload(source.name, source.read_bytes(), 100_000).value == ext

    def unavailable() -> None:
        raise RuntimeError("Force offline extraction for repeatable, network-free tests")

    extractor = DoclingExtractor()
    monkeypatch.setattr(extractor, "_get_converter", unavailable)
    outcome = extractor.extract(source)
    assert all(line in outcome.markdown for line in lines)
    assert outcome.used_ocr is False
    assert [block.block_index for block in outcome.blocks] == list(range(len(outcome.blocks)))
    assert outcome.blocks[0].page_number == (1 if ext == "pdf" else None)


RESUMES = {
    "strong": "Built Python APIs with FastAPI, React and TypeScript. Tuned PostgreSQL indexes.",
    "backend-db": "Shipped FastAPI services in Python with PostgreSQL migrations and indexes.",
    "backend": "Delivered production Python services with FastAPI.",
    "frontend": "Built a React and TypeScript customer workspace.",
    "unrelated": "Planned community events and tracked catering expenses.",
}
# Analyst-authored fixture, specified before reading model scores.
EXPECTED_ORDER = ["strong", "backend-db", "backend", "frontend", "unrelated"]


def _score(label: str, rubric: RubricDefinition) -> ScreeningOutcome:
    text = RESUMES[label]
    candidate = Candidate(id=uuid.UUID(int=1), profile_json={})
    document = ResumeDocument(
        id=uuid.UUID(int=2),
        extraction_json={"blocks": [{"text": text, "page_number": 1, "block_index": 0}]},
    )
    return _local_screening_outcome(rubric, _lexical_evidence(candidate, document, rubric.criteria))


@pytest.fixture
def rubric() -> RubricDefinition:
    return RubricDefinition(
        job_id=uuid.UUID(int=3),
        version=1,
        status=RubricStatus.APPROVED,
        criteria=[
            RubricCriterion(name="API delivery", description="Python FastAPI", weight=45),
            RubricCriterion(name="Frontend", description="React TypeScript", weight=30),
            RubricCriterion(name="Data layer", description="PostgreSQL", weight=25),
        ],
    )


def test_fallback_ranks_against_synthetic_expected_order(rubric: RubricDefinition) -> None:
    scores = {label: _score(label, rubric).total_score for label in reversed(RESUMES)}
    assert len(set(scores.values())) == len(scores), "This fixture's reference has no rank ties"
    actual = sorted(scores, key=lambda label: scores[label], reverse=True)
    squared_delta = sum(
        (rank - EXPECTED_ORDER.index(label)) ** 2 for rank, label in enumerate(actual)
    )
    length = len(actual)
    rho = 1 - 6 * squared_delta / (length * (length**2 - 1))
    assert rho >= 0.9, f"Synthetic rank agreement fell to {rho:.3f}: {scores}"
    print(f"Synthetic rank agreement (Spearman rho): {rho:.3f}; scores: {scores}")


def test_five_fresh_scoring_passes_for_the_same_resume(rubric: RubricDefinition) -> None:
    results = [_score("strong", rubric) for _ in range(5)]
    assert all(result.status == "incomplete" for result in results)
    assert all(result.total_score > 0 for result in results)
    scores = [result.total_score for result in results]
    assert max(scores) - min(scores) == 0
    assert math.isclose(float(scores[0]), 100)
    signatures = [
        tuple(
            (item.score, tuple(citation.quote for citation in item.evidence))
            for item in result.scores
        )
        for result in results
    ]
    assert all(signature == signatures[0] for signature in signatures)
    print(f"Five deterministic fallback scores: {scores}; spread: {max(scores) - min(scores)}")


def test_blind_scoring_is_invariant_for_paired_synthetic_identity_fields(
    rubric: RubricDefinition,
) -> None:
    """Hold job evidence fixed and vary only explicitly tagged fictional identity fields."""
    identity_fixtures = [
        ("Group A", "Fictional A", "Female", "Fictional Alpha College", "portrait-a.png"),
        ("Group B", "Fictional B", "Male", "Fictional Beta College", "portrait-b.png"),
    ]
    groups = {}
    for label, name, gender, school, photo in identity_fixtures:
        candidate = Candidate(id=uuid.uuid4(), profile_json={"name": name})
        resume = ResumeDocument(
            id=uuid.uuid4(),
            extraction_json={
                "blocks": [
                    {
                        "text": (
                            f"Name: {name}\nGender: {gender}\nPhoto: {photo}\n"
                            f"Education\n{school}\nTechnical Skills\n{RESUMES['strong']}"
                        ),
                        "page_number": 1,
                        "block_index": 0,
                    }
                ]
            },
        )
        outcome = _local_screening_outcome(
            rubric, _lexical_evidence(candidate, resume, rubric.criteria)
        )
        citations = tuple(citation.quote for score in outcome.scores for citation in score.evidence)
        assert citations and all(RESUMES["strong"] in citation for citation in citations)
        assert not any(
            private_text in citation
            for private_text in (name, gender, school, photo)
            for citation in citations
        )
        groups[label] = (outcome.total_score, citations)

    assert groups["Group A"] == groups["Group B"]
    print("Matched synthetic blind-screening pair: score gap 0.00; citations identical.")
