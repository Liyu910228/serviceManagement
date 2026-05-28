from __future__ import annotations

from pydantic import BaseModel, Field


class LoginRequest(BaseModel):
    username: str
    password: str


class LoginResponse(BaseModel):
    token: str
    username: str


class ServerCreate(BaseModel):
    name: str = Field(min_length=1)
    host: str = Field(min_length=1)
    port: int = Field(default=22, ge=1, le=65535)
    username: str = Field(min_length=1)
    auth_type: str = Field(default="password", pattern="^(password|private_key)$")
    tags: list[str] = []
    description: str = ""
    sync_interval_minutes: int | None = Field(default=None)


class ServerUpdate(ServerCreate):
    pass


class CredentialUpdate(BaseModel):
    password: str | None = None
    private_key: str | None = None
    passphrase: str | None = None


class SyncRequest(BaseModel):
    trigger_type: str = "manual"


class ServiceNoteUpdate(BaseModel):
    note: str = ""


class CopyServiceRequest(BaseModel):
    service_key: str = Field(min_length=1)
