"""Configuration models and loader for Coffee CRM."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True)
class LoyaltyConfig:
    points_per_shekel: float = 0.1
    shekel_per_point: float = 1.0
    completed_statuses: tuple[str, ...] = ("Complete",)
    sale_transaction_types: tuple[str, ...] = ("Sale_Tran",)
    redeem_transaction_types: tuple[str, ...] = ("Redeem_Tran", "Points_Redeem")


@dataclass(frozen=True)
class SmsTargetingConfig:
    min_available_points: float = 15.0
    min_days_since_last_visit: int = 7
    vip_points_threshold: float = 20.0
    winback_days_threshold: int = 21
    max_targets_per_run: int = 100
    sms_template_he: str = (
        "היי {first_name}, יש לך {available_points:.1f} נקודות "
        "(שווי ₪{points_value_ils:.1f}) במועדון הלקוחות שלנו! "
        "נשמח לראות אותך שוב בסניף {favorite_branch} ולהתפנק בקפה ☕"
    )
    sms_template_en: str = (
        "Hi {first_name}, you have {available_points:.1f} loyalty points "
        "(worth {points_value_ils:.1f} ILS) waiting for you! "
        "Visit us again at {favorite_branch} for a coffee on your points."
    )


@dataclass(frozen=True)
class CrmConfig:
    loyalty: LoyaltyConfig = field(default_factory=LoyaltyConfig)
    sms_targeting: SmsTargetingConfig = field(default_factory=SmsTargetingConfig)


def load_config(config_path: Path | str | None = None) -> CrmConfig:
    """Load Coffee CRM configuration from a JSON file, falling back to defaults."""
    if config_path is None:
        return CrmConfig()

    path = Path(config_path)
    if not path.exists():
        raise FileNotFoundError(f"Config file not found: {path}")

    with path.open("r", encoding="utf-8") as fh:
        raw = json.load(fh)

    loyalty_raw = raw.get("loyalty", {})
    sms_raw = raw.get("sms_targeting", {})

    loyalty = LoyaltyConfig(
        points_per_shekel=float(loyalty_raw.get("points_per_shekel", 0.1)),
        shekel_per_point=float(loyalty_raw.get("shekel_per_point", 1.0)),
        completed_statuses=tuple(loyalty_raw.get("completed_statuses", ["Complete"])),
        sale_transaction_types=tuple(loyalty_raw.get("sale_transaction_types", ["Sale_Tran"])),
        redeem_transaction_types=tuple(
            loyalty_raw.get("redeem_transaction_types", ["Redeem_Tran", "Points_Redeem"])
        ),
    )

    sms = SmsTargetingConfig(
        min_available_points=float(sms_raw.get("min_available_points", 15.0)),
        min_days_since_last_visit=int(sms_raw.get("min_days_since_last_visit", 7)),
        vip_points_threshold=float(sms_raw.get("vip_points_threshold", 20.0)),
        winback_days_threshold=int(sms_raw.get("winback_days_threshold", 21)),
        max_targets_per_run=int(sms_raw.get("max_targets_per_run", 100)),
        sms_template_he=str(sms_raw.get("sms_template_he", SmsTargetingConfig.sms_template_he)),
        sms_template_en=str(sms_raw.get("sms_template_en", SmsTargetingConfig.sms_template_en)),
    )

    return CrmConfig(loyalty=loyalty, sms_targeting=sms)
