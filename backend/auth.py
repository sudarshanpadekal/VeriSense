import base64
import hashlib
import hmac
import os
import re
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Cookie, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator
from pymongo.errors import DuplicateKeyError

from database import get_database


router = APIRouter(prefix="/api/auth", tags=["authentication"])
SESSION_COOKIE_NAME = "verisense_session"
SESSION_MAX_AGE_SECONDS = 60 * 60 * 24 * 7
_EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_SCRYPT_N = 2**15
_SCRYPT_R = 8
_SCRYPT_P = 1
_SCRYPT_MAX_MEMORY = 64 * 1024 * 1024


class RegisterRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    full_name: str = Field(alias="fullName", min_length=1, max_length=120)
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=8, max_length=128)

    @field_validator("full_name")
    @classmethod
    def clean_full_name(cls, value):
        value = value.strip()
        if not value:
            raise ValueError("Full name is required.")
        return value

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value):
        value = value.strip().lower()
        if not _EMAIL_PATTERN.fullmatch(value):
            raise ValueError("Enter a valid email address.")
        return value


def _hash_password(password):
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=_SCRYPT_N,
        r=_SCRYPT_R,
        p=_SCRYPT_P,
        dklen=64,
        maxmem=_SCRYPT_MAX_MEMORY,
    )
    salt_text = base64.urlsafe_b64encode(salt).decode("ascii")
    digest_text = base64.urlsafe_b64encode(digest).decode("ascii")
    return f"scrypt${_SCRYPT_N}${_SCRYPT_R}${_SCRYPT_P}${salt_text}${digest_text}"


def _verify_password(password, encoded_hash):
    try:
        algorithm, n, r, p, salt_text, expected_text = encoded_hash.split("$")
        if (
            algorithm != "scrypt"
            or int(n) != _SCRYPT_N
            or int(r) != _SCRYPT_R
            or int(p) != _SCRYPT_P
        ):
            return False
        salt = base64.urlsafe_b64decode(salt_text.encode("ascii"))
        expected = base64.urlsafe_b64decode(expected_text.encode("ascii"))
        actual = hashlib.scrypt(
            password.encode("utf-8"),
            salt=salt,
            n=_SCRYPT_N,
            r=_SCRYPT_R,
            p=_SCRYPT_P,
            dklen=len(expected),
            maxmem=_SCRYPT_MAX_MEMORY,
        )
        return hmac.compare_digest(actual, expected)
    except (AttributeError, ValueError, TypeError):
        return False


def _token_hash(token):
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _start_session(database, user_id, response):
    token = secrets.token_urlsafe(32)
    expires_at = datetime.now(timezone.utc) + timedelta(
        seconds=SESSION_MAX_AGE_SECONDS
    )
    database.sessions.insert_one({
        "userId": user_id,
        "tokenHash": _token_hash(token),
        "createdAt": datetime.now(timezone.utc),
        "expiresAt": expires_at,
    })
    secure_cookie = os.getenv("SESSION_COOKIE_SECURE", "false").strip().lower() in {
        "1",
        "true",
        "yes",
    }
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        httponly=True,
        secure=secure_cookie,
        samesite="lax",
        max_age=SESSION_MAX_AGE_SECONDS,
        path="/",
    )


def public_user(user):
    profile = user.get("profile", {})
    profile_complete = bool(
        profile.get("occupation")
        and profile.get("educationLevel")
        and profile.get("country")
    )
    return {
        "id": str(user["_id"]),
        "fullName": user["fullName"],
        "email": user["email"],
        "profile": profile,
        "profileComplete": profile_complete,
    }


def get_current_user(
    session_token: str | None = Cookie(default=None, alias=SESSION_COOKIE_NAME),
):
    if not session_token:
        raise HTTPException(status_code=401, detail="Authentication required.")

    database = get_database()
    session = database.sessions.find_one({
        "tokenHash": _token_hash(session_token),
        "expiresAt": {"$gt": datetime.now(timezone.utc)},
    })
    if not session:
        raise HTTPException(status_code=401, detail="Session is invalid or expired.")

    user = database.users.find_one({"_id": session["userId"]})
    if not user:
        raise HTTPException(status_code=401, detail="Session is invalid or expired.")
    return user


@router.post("/register", status_code=201)
def register(request: RegisterRequest, response: Response):
    database = get_database()
    if database.users.find_one({"email": request.email}, {"_id": 1}):
        raise HTTPException(status_code=409, detail="An account with this email already exists.")

    user = {
        "fullName": request.full_name,
        "email": request.email,
        "passwordHash": _hash_password(request.password),
        "profile": {
            "age": None,
            "gender": None,
            "occupation": "",
            "educationLevel": "",
            "country": "",
        },
        "createdAt": datetime.now(timezone.utc),
        "updatedAt": datetime.now(timezone.utc),
    }
    try:
        result = database.users.insert_one(user)
    except DuplicateKeyError as exc:
        raise HTTPException(
            status_code=409,
            detail="An account with this email already exists.",
        ) from exc

    user["_id"] = result.inserted_id
    _start_session(database, result.inserted_id, response)
    return public_user(user)


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value):
        value = value.strip().lower()
        if not _EMAIL_PATTERN.fullmatch(value):
            raise ValueError("Enter a valid email address.")
        return value


@router.post("/login")
def login(request: LoginRequest, response: Response):
    database = get_database()
    user = database.users.find_one({"email": request.email})
    if not user or not _verify_password(request.password, user.get("passwordHash")):
        raise HTTPException(status_code=401, detail="Invalid email or password.")

    _start_session(database, user["_id"], response)
    return public_user(user)


@router.post("/logout", status_code=204)
def logout(
    response: Response,
    session_token: str | None = Cookie(default=None, alias=SESSION_COOKIE_NAME),
):
    response.delete_cookie(
        key=SESSION_COOKIE_NAME,
        httponly=True,
        secure=os.getenv("SESSION_COOKIE_SECURE", "false").strip().lower()
        in {"1", "true", "yes"},
        samesite="lax",
        path="/",
    )
    if session_token:
        database = get_database()
        database.sessions.delete_one({"tokenHash": _token_hash(session_token)})


@router.get("/me")
def get_me(user=Depends(get_current_user)):
    return public_user(user)
