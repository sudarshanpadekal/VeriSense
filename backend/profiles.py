from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator

from auth import get_current_user, public_user
from database import get_database


router = APIRouter(prefix="/api/profile", tags=["profile"])


class ProfileUpdate(BaseModel):
    model_config = ConfigDict(populate_by_name=True, str_strip_whitespace=True)

    full_name: str = Field(alias="fullName", min_length=1, max_length=120)
    age: int | None = Field(default=None, ge=1, le=120)
    gender: str | None = Field(default=None, max_length=60)
    occupation: str = Field(min_length=1, max_length=120)
    education_level: str = Field(alias="educationLevel", min_length=1, max_length=120)
    country: str = Field(min_length=1, max_length=100)

    @field_validator("full_name", "occupation", "education_level", "country")
    @classmethod
    def require_nonempty_text(cls, value):
        if not value.strip():
            raise ValueError("This field is required.")
        return value.strip()

    @field_validator("gender")
    @classmethod
    def normalize_gender(cls, value):
        if not value:
            return None
        return value.strip() or None


@router.get("")
def get_profile(user=Depends(get_current_user)):
    return public_user(user)


@router.put("")
def update_profile(request: ProfileUpdate, user=Depends(get_current_user)):
    database = get_database()
    updated = database.users.find_one_and_update(
        {"_id": user["_id"]},
        {
            "$set": {
                "fullName": request.full_name,
                "profile": {
                    "age": request.age,
                    "gender": request.gender,
                    "occupation": request.occupation,
                    "educationLevel": request.education_level,
                    "country": request.country,
                },
                "updatedAt": datetime.now(timezone.utc),
            }
        },
        return_document=True,
    )
    if not updated:
        raise HTTPException(status_code=404, detail="User profile not found.")
    return public_user(updated)
