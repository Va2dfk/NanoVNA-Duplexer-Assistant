from __future__ import annotations

from rf.profile_advisor import (
    UnknownDuplexerInput,
    assess_profile_match,
    profile_threshold_summary,
    suggest_unknown_profile,
)


def test_profile_summary_generic() -> None:
    assert "Profil generique" in profile_threshold_summary({})


def test_sinclair_low_isolation_warning() -> None:
    profile = {"name": "Sinclair Q2220E", "cavities": 4, "isolation_threshold_db": 80, "insertion_loss_threshold_db": 1.5}
    result = assess_profile_match(profile, isolation_db=55, insertion_loss_db=1.0, notch_width_khz=25)
    assert result.warnings
    assert any("compact/mobile" in suggestion for suggestion in result.suggestions)


def test_wide_notch_warning() -> None:
    profile = {"name": "pass-notch 4 cavites", "cavities": 4, "isolation_threshold_db": 70, "insertion_loss_threshold_db": 2.0}
    result = assess_profile_match(profile, isolation_db=72, insertion_loss_db=1.0, notch_width_khz=100)
    assert any("notch beaucoup trop large" in warning for warning in result.warnings)


def test_unknown_profile_suggestion() -> None:
    data = UnknownDuplexerInput(4, "UHF", 75, "N", "rack", 442.2, 447.2)
    assert suggest_unknown_profile(data) in ("pass-notch", "Sinclair-like")


def test_compact_suggestion() -> None:
    data = UnknownDuplexerInput(2, "UHF", 25, "BNC", "petit mobile", 442.2, 447.2)
    assert suggest_unknown_profile(data) == "compact/mobile"
