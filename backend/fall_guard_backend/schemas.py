from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


FeedbackLabel = Literal[
    "confirmed_fall",
    "acceptable_rapid_motion",
    "false_alarm",
    "uncertain",
]


class LoginRequest(BaseModel):
    password: str = Field(min_length=1, max_length=1024)


class FeedbackRequest(BaseModel):
    label: FeedbackLabel
    note: str = Field(default="", max_length=2000)


class ResolveRequest(BaseModel):
    note: str = Field(default="", max_length=2000)


class NotificationTestRequest(BaseModel):
    channel: str = Field(default="all", max_length=64)


class SettingsUpdate(BaseModel):
    threshold: float | None = Field(default=None, ge=0.0, le=1.0)
    confirm_span_seconds: float | None = Field(default=None, gt=0.0, le=30.0)
    merge_gap_seconds: float | None = Field(default=None, gt=0.0, le=30.0)
    cooldown_seconds: float | None = Field(default=None, gt=0.0, le=3600.0)
    household_dedup_seconds: float | None = Field(default=None, gt=0.0, le=3600.0)
    pre_roll_seconds: float | None = Field(default=None, ge=0.0, le=300.0)
    post_roll_seconds: float | None = Field(default=None, ge=0.0, le=300.0)
    retention_days: int | None = Field(default=None, ge=1, le=3650)

