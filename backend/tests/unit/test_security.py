import uuid

from recruitment_agent.config import Settings
from recruitment_agent.security import TokenType, create_token, decode_token


def test_access_token_round_trip() -> None:
    settings = Settings(
        _env_file=None, APP_SECRET_KEY="test-secret-key-that-is-at-least-32-characters"
    )
    subject = uuid.uuid4()
    token = create_token(
        subject=subject,
        role="recruiter",
        token_type=TokenType.ACCESS,
        settings=settings,
    )
    claims = decode_token(token, settings)
    assert claims.sub == subject
    assert claims.role == "recruiter"
    assert claims.token_type is TokenType.ACCESS
