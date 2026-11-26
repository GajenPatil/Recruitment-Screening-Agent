import uuid
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from typing import Any

import jwt
from pydantic import BaseModel

from recruitment_agent.config import Settings


class TokenType(StrEnum):
    ACCESS = "access"
    REFRESH = "refresh"


class TokenClaims(BaseModel):
    sub: uuid.UUID
    role: str
    token_type: TokenType
    iat: datetime
    exp: datetime
    jti: uuid.UUID


def create_token(
    *,
    subject: uuid.UUID,
    role: str,
    token_type: TokenType,
    settings: Settings,
    now: datetime | None = None,
) -> str:
    issued_at = now or datetime.now(UTC)
    lifetime = (
        timedelta(minutes=settings.access_token_ttl_minutes)
        if token_type is TokenType.ACCESS
        else timedelta(days=settings.refresh_token_ttl_days)
    )
    payload: dict[str, Any] = {
        "sub": str(subject),
        "role": role,
        "token_type": token_type,
        "iat": issued_at,
        "exp": issued_at + lifetime,
        "jti": str(uuid.uuid4()),
    }
    return jwt.encode(payload, settings.secret_key.get_secret_value(), algorithm="HS256")


def decode_token(token: str, settings: Settings) -> TokenClaims:
    payload = jwt.decode(token, settings.secret_key.get_secret_value(), algorithms=["HS256"])
    return TokenClaims.model_validate(payload)
