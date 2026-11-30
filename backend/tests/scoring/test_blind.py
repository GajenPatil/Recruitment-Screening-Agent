from recruitment_agent.ingestion.types import ExtractedBlock
from recruitment_agent.scoring.blind import blind_resume_blocks


def test_blind_screening_removes_identity_fields_before_scoring() -> None:
    blocks = [
        ExtractedBlock(
            block_index=0,
            text="Aarav Mehta\nGender: Male\n![Aarav photo](portrait.png)\nEducation",
        ),
        ExtractedBlock(block_index=1, text="Example College\nDegree"),
        ExtractedBlock(block_index=2, text="Technical skills\nPython, SQL"),
    ]

    text = "\n".join(block.text for block in blind_resume_blocks(blocks, "Aarav_Mehta"))

    assert "Python, SQL" in text
    for private_text in ("Aarav", "Mehta", "Male", "portrait.png", "Example College", "Degree"):
        assert private_text not in text
