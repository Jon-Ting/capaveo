"""Tag request/response schemas."""

import uuid

from pydantic import BaseModel, ConfigDict, Field


class TagCreate(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    color: str = Field(default="#888888", pattern="^#[0-9a-fA-F]{6}$")
    kind: str | None = Field(default="general", pattern="^(general|people)$")


class TagUpdate(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    color: str = Field(default="#888888", pattern="^#[0-9a-fA-F]{6}$")
    kind: str | None = Field(default="general", pattern="^(general|people)$")


class TagOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    color: str
    kind: str | None
