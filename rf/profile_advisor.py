from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class DuplexerProfileAssessment:
    warnings: list[str]
    suggestions: list[str]
    generic_mode: bool


@dataclass(frozen=True)
class UnknownDuplexerInput:
    cavities: int
    band: str
    power_watts: int
    connectors: str
    size: str
    tx_mhz: float
    rx_mhz: float


def profile_threshold_summary(profile: dict) -> str:
    if not profile:
        return "Profil generique utilise - les seuils peuvent etre imprecis."
    return (
        f"{profile.get('name', 'Profil')} | cavites: {profile.get('cavities', '?')} | "
        f"type: {profile.get('type', '?')} | notch: {profile.get('notch_threshold_db', '?')} dB | "
        f"isolation: {profile.get('isolation_threshold_db', '?')} dB | "
        f"insertion loss: {profile.get('insertion_loss_threshold_db', '?')} dB | "
        f"tolerance: {profile.get('frequency_tolerance_khz', '?')} kHz"
    )


def assess_profile_match(
    profile: dict,
    isolation_db: float,
    insertion_loss_db: float,
    notch_width_khz: float,
    cavity_count_observed: int | None = None,
    tx_rx_separation_mhz: float | None = None,
) -> DuplexerProfileAssessment:
    warnings: list[str] = []
    suggestions: list[str] = []
    generic = not profile or "generique" in profile.get("name", "").lower()
    if not profile:
        warnings.append("Profil generique utilise - les seuils peuvent etre imprecis.")

    name = profile.get("name", "").lower()
    expected_isolation = float(profile.get("isolation_threshold_db", 60 if generic else 70))
    expected_loss = float(profile.get("insertion_loss_threshold_db", 2.5 if generic else 2.0))
    expected_cavities = int(profile.get("cavities", cavity_count_observed or 4))

    if isolation_db < expected_isolation - 12.0:
        warnings.append("Les mesures observees ne correspondent pas au profil selectionne: isolation trop faible.")
        if "sinclair" in name or expected_isolation >= 80:
            suggestions.append("Le duplexer semble plus proche d'un modele compact/mobile.")
    if insertion_loss_db > expected_loss + 1.0:
        warnings.append("Les mesures observees ne correspondent pas au profil selectionne: pertes anormalement elevees.")
        suggestions.append("Verifier passband, cables/adaptateurs et couplage.")
    if notch_width_khz > 80.0 and expected_cavities >= 4:
        warnings.append("Les mesures observees ne correspondent pas au profil selectionne: notch beaucoup trop large.")
        suggestions.append("Les performances observees ressemblent a un duplexer compact ou amateur-grade.")
    if cavity_count_observed and abs(cavity_count_observed - expected_cavities) >= 2:
        warnings.append("Nombre de cavites observe/configure incoherent avec le profil.")
    if tx_rx_separation_mhz is not None and tx_rx_separation_mhz < 0.3:
        warnings.append("Separation TX/RX incoherente pour un duplexer repeater classique.")

    if not suggestions and not warnings:
        suggestions.append("Les performances observees ressemblent au profil selectionne.")
    if not suggestions and expected_cavities == 4:
        suggestions.append("Les performances observees ressemblent a un duplexer 4 cavites generique.")
    return DuplexerProfileAssessment(warnings, suggestions, generic)


def suggest_unknown_profile(data: UnknownDuplexerInput) -> str:
    connectors = data.connectors.lower()
    size = data.size.lower()
    separation = abs(data.tx_mhz - data.rx_mhz)
    if data.cavities <= 2 or "petit" in size or "mobile" in size:
        return "compact/mobile"
    if data.cavities >= 6 and data.power_watts >= 100:
        return "commercial-grade"
    if data.cavities >= 4 and ("n" in connectors or "din" in connectors) and separation >= 0.5:
        return "pass-notch"
    if data.cavities >= 4 and data.power_watts >= 50:
        return "Sinclair-like"
    return "amateur-grade"


def auto_tolerance_thresholds(profile_known: bool) -> dict[str, float]:
    if profile_known:
        return {"isolation_orange_db": 55.0, "insertion_loss_orange_db": 3.0, "frequency_tolerance_khz": 2.0}
    return {"isolation_orange_db": 50.0, "insertion_loss_orange_db": 3.5, "frequency_tolerance_khz": 5.0}
