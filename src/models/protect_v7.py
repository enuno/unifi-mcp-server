"""UniFi Protect v7 device and alarm models (Phase 5a).

Slim permissive models for the Protect v7.3.68 surface: sirens, speakers,
fobs, relays, bridges, link stations, alarm hubs, arm profiles, users, and
ULP (UniFi Identity) users. All models allow extra fields — the Protect API
returns far more than we model, and unknown fields must not break parsing.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class _ProtectV7Base(BaseModel):
    """Common fields shared by all Protect v7 device records."""

    id: str | None = Field(None, description="Record identifier")
    name: str | None = Field(None, description="Display name")
    model_key: str | None = Field(None, alias="modelKey", description="Protect model key")

    model_config = ConfigDict(populate_by_name=True, extra="allow")


class ProtectModelUpdateMessage(_ProtectV7Base):
    """A model create/update/remove envelope from WS /v1/subscribe/updates."""

    type: Literal["add", "update", "remove"] = Field(description="Update operation")
    item: dict[str, Any] = Field(description="Created, updated, or removed model payload")


class ProtectSiren(_ProtectV7Base):
    """UniFi Protect siren."""

    volume: int | None = Field(None, description="Siren volume (1-100)")


class ProtectSpeaker(_ProtectV7Base):
    """UniFi Protect speaker."""

    volume: int | None = Field(None, description="Speaker volume (0-100)")
    mic_volume: int | None = Field(None, alias="micVolume", description="Mic volume (0-100)")
    is_mic_enabled: bool | None = Field(
        None, alias="isMicEnabled", description="Whether the microphone is enabled"
    )


class ProtectFobKeypadSettings(BaseModel):
    """On-device keypad feedback settings of a fob (Protect 7.4.110 ``fobKeypadSettings``).

    Only meaningful when the fob's ``featureFlags.hasKeypad`` is true. The
    pinned 7.4.110 specification marks all four fields required on the read
    model; they are optional here so an older console that omits the two
    indicator flags (7.4.96 has neither) still parses. The fob ``PATCH`` body
    accepts only ``name``, so these settings are read-only through this API.
    """

    beep_enabled: bool | None = Field(
        None, alias="beepEnabled", description="Whether a keypress beeps"
    )
    beep_volume: int | None = Field(
        None, alias="beepVolume", ge=0, le=100, description="Keypress beep volume, 0-100%"
    )
    arm_indicator_enabled: bool | None = Field(
        None,
        alias="armIndicatorEnabled",
        description="Whether the Arm key blinks while its arm profile is armed (7.4.110)",
    )
    night_indicator_enabled: bool | None = Field(
        None,
        alias="nightIndicatorEnabled",
        description="Whether the Night key blinks while its arm profile is armed (7.4.110)",
    )

    model_config = ConfigDict(populate_by_name=True, extra="allow")


class ProtectFob(_ProtectV7Base):
    """UniFi Protect key fob."""

    keypad_settings: ProtectFobKeypadSettings | None = Field(
        None, alias="keypadSettings", description="Keypad feedback settings (read-only)"
    )


class ProtectRelay(_ProtectV7Base):
    """UniFi Protect relay."""


class ProtectBridge(_ProtectV7Base):
    """UniFi Protect bridge."""


class ProtectLinkStation(_ProtectV7Base):
    """UniFi Protect link station."""


class ProtectAlarmHub(_ProtectV7Base):
    """UniFi Protect alarm hub."""


class ProtectArmSchedule(BaseModel):
    """Arm schedule entry within an arm profile."""

    mode: str | None = Field(None, description="Arm mode for the schedule window")
    start_cron: str | None = Field(
        None, alias="startCron", description="Cron expression for window start"
    )
    end_cron: str | None = Field(
        None, alias="endCron", description="Cron expression for window end"
    )

    model_config = ConfigDict(populate_by_name=True, extra="allow")


#: Protect 7.4.110 ``pin_codes``: at most 50 entries per profile.
EXTERNAL_ARM_PIN_CODES_MAX = 50


class ProtectExternalArmPinCode(BaseModel):
    """One entry of an external arm profile's ``pin_codes`` (Protect 7.4.110).

    Request-only: the console never returns PIN values, and the tools strip
    any PIN-bearing key from responses. ``code`` is a credential and is
    redacted from audit records and dry-run previews.
    """

    title: str = Field(
        min_length=1,
        max_length=100,
        pattern=r"\S",
        description="PIN title, unique within the profile ignoring case",
    )
    code: str = Field(
        min_length=4,
        max_length=4,
        pattern=r"^\d{4}$",
        description="Four-digit PIN, unique within the profile",
    )

    model_config = ConfigDict(extra="forbid")


class ProtectExternalArmProfilePins(BaseModel):
    """The PIN fields of an external arm profile create or patch request.

    ``pin_codes`` is the Protect 7.4.110 field; ``pin_code`` is the deprecated
    single-PIN field it supersedes (4-6 digits, stored as one PIN titled
    "PIN 1"). The specification forbids sending both in one request.
    """

    pin_code: str | None = Field(
        None,
        pattern=r"^\d{4,6}$",
        description="Deprecated single PIN of 4-6 digits; use pin_codes",
    )
    pin_codes: list[ProtectExternalArmPinCode] | None = Field(
        None,
        max_length=EXTERNAL_ARM_PIN_CODES_MAX,
        description="PINs that arm and disarm the profile (at most 50)",
    )

    model_config = ConfigDict(extra="forbid")

    @model_validator(mode="after")
    def _check_pins(self) -> ProtectExternalArmProfilePins:
        if self.pin_code is not None and self.pin_codes is not None:
            raise ValueError("pin_code and pin_codes cannot be sent together")
        if self.pin_codes:
            titles = [entry.title.casefold() for entry in self.pin_codes]
            if len(set(titles)) != len(titles):
                raise ValueError("pin_codes titles must be unique, ignoring case")
            codes = [entry.code for entry in self.pin_codes]
            if len(set(codes)) != len(codes):
                raise ValueError("pin_codes codes must be unique")
        return self


class ProtectExternalArmProfile(_ProtectV7Base):
    """External Alarm Manager arm profile (Protect 7.4.96, 7.4.110 read fields)."""

    title: str | None = Field(None, description="Profile title")
    alarm_ids: list[str] | None = Field(None, description="Alarm IDs bound to this profile")
    created_at: str | None = Field(None, description="Creation timestamp")
    state: str | None = Field(
        None,
        description="Arm state: disarmed, arming, armed, breaching, or breached",
    )
    state_set_at: str | None = Field(None, description="When the current state was set")
    state_promotion_due_at: str | None = Field(
        None, description="When the current transitional state is due to promote"
    )
    activation_delay: int | None = Field(None, description="Arm delay in seconds")
    deactivation_delay: int | None = Field(None, description="Disarm delay in seconds")
    schedule: dict[str, Any] | None = Field(None, description="Weekly arm schedule")
    has_pin: bool | None = Field(None, description="Whether a PIN is configured")
    arms_without_pin: bool | None = Field(
        None, description="Whether the profile can be armed without a PIN (Protect 7.4.110)"
    )
    skips_pin_lockout: bool | None = Field(
        None, description="Whether the profile is exempt from PIN lockout (Protect 7.4.110)"
    )


class ProtectArmProfile(_ProtectV7Base):
    """UniFi Protect arm profile."""

    automations: list[str] | None = Field(
        None, description="Automation IDs associated with this profile"
    )
    schedules: list[ProtectArmSchedule] | None = Field(None, description="Arm schedules")
    record_everything: bool | None = Field(
        None, alias="recordEverything", description="Record everything while armed"
    )
    activation_delay: int | None = Field(
        None, alias="activationDelay", description="Activation delay in milliseconds"
    )


class ProtectUser(_ProtectV7Base):
    """UniFi Protect user."""


class ProtectUlpUser(_ProtectV7Base):
    """UniFi Identity (ULP) user."""


class ProtectPosTransactionResult(BaseModel):
    """Result of ingesting a POS transaction."""

    accepted: bool | None = Field(None, description="Whether the transaction was accepted")
    external_id: str | None = Field(
        None, alias="externalId", description="Caller-supplied transaction id"
    )

    model_config = ConfigDict(populate_by_name=True, extra="allow")


# Reusable type alias for device categories that share the CRUD+action shape.
ProtectV7DeviceModel = (
    ProtectSiren
    | ProtectSpeaker
    | ProtectFob
    | ProtectRelay
    | ProtectBridge
    | ProtectLinkStation
    | ProtectAlarmHub
)

__all__ = [
    "ProtectAlarmHub",
    "ProtectArmProfile",
    "ProtectArmSchedule",
    "ProtectBridge",
    "ProtectExternalArmProfile",
    "ProtectFob",
    "ProtectLinkStation",
    "ProtectPosTransactionResult",
    "ProtectRelay",
    "ProtectSiren",
    "ProtectSpeaker",
    "ProtectUlpUser",
    "ProtectUser",
    "ProtectV7DeviceModel",
]
