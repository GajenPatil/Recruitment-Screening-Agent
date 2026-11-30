import json
from pathlib import Path

import pytest
from recruitment_agent.ingestion.validation import UploadValidationError, validate_resume_upload

CASES = json.loads((Path(__file__).parent / "fixtures" / "ingestion.json").read_text())


@pytest.mark.parametrize("case", CASES, ids=[case["id"] for case in CASES])
def test_synthetic_ingestion_contract(case: dict) -> None:
    args = (case["filename"], bytes.fromhex(case["content"]), case["limit"])
    if case["expected"] == "pdf":
        assert validate_resume_upload(*args).value == "pdf"
    else:
        with pytest.raises(UploadValidationError) as error:
            validate_resume_upload(*args)
        assert error.value.code == case["expected"]
