import uuid

from fastapi import APIRouter, HTTPException, Request, status
from jwt import InvalidTokenError
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from recruitment_agent.models import User, UserRole
from recruitment_agent.passwords import hash_password, verify_password
from recruitment_agent.security import TokenType, create_token, decode_token

router = APIRouter(prefix="/auth", tags=["authentication"])


class Credentials(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=12, max_length=128)

    @field_validator("email")
    @classmethod
    def validate_email(cls, value: str) -> str:
        normalized = value.strip().lower()
        if "@" not in normalized or normalized.startswith("@") or normalized.endswith("@"):
            raise ValueError("A valid email address is required")
        return normalized


class RefreshRequest(BaseModel):
    refresh_token: str


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"  # noqa: S105
    user_id: uuid.UUID
    role: UserRole


def _tokens(user: User, request: Request) -> TokenResponse:
    return TokenResponse(
        access_token=create_token(
            subject=user.id,
            role=user.role.value,
            token_type=TokenType.ACCESS,
            settings=request.app.state.settings,
        ),
        refresh_token=create_token(
            subject=user.id,
            role=user.role.value,
            token_type=TokenType.REFRESH,
            settings=request.app.state.settings,
        ),
        user_id=user.id,
        role=user.role,
    )


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
async def register(payload: Credentials, request: Request) -> TokenResponse:
    if not request.app.state.settings.allow_public_registration:
        raise HTTPException(status_code=403, detail="Public registration is disabled")
    async with request.app.state.session_factory() as session:
        user = User(
            email=payload.email,
            password_hash=hash_password(payload.password),
            role=UserRole.RECRUITER,
        )
        session.add(user)
        try:
            await session.commit()
        except IntegrityError:
            await session.rollback()
            raise HTTPException(
                status_code=409, detail="An account with this email already exists"
            ) from None
        await session.refresh(user)
        return _tokens(user, request)


@router.post("/login", response_model=TokenResponse)
async def login(payload: Credentials, request: Request) -> TokenResponse:
    async with request.app.state.session_factory() as session:
        user = await session.scalar(select(User).where(User.email == payload.email))
        if user is None or not verify_password(payload.password, user.password_hash):
            raise HTTPException(status_code=401, detail="Invalid email or password")
        return _tokens(user, request)


@router.post("/refresh", response_model=TokenResponse)
async def refresh(payload: RefreshRequest, request: Request) -> TokenResponse:
    try:
        claims = decode_token(payload.refresh_token, request.app.state.settings)
        if claims.token_type is not TokenType.REFRESH:
            raise InvalidTokenError("Refresh token required")
    except (InvalidTokenError, ValueError):
        raise HTTPException(status_code=401, detail="Invalid refresh token") from None
    async with request.app.state.session_factory() as session:
        user = await session.get(User, claims.sub)
        if user is None or user.role.value != claims.role:
            raise HTTPException(status_code=401, detail="Invalid refresh token")
        return _tokens(user, request)
