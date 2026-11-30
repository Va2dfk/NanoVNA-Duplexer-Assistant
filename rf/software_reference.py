from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path

import numpy as np


@dataclass
class SoftwareReferenceState:
    active: bool = False
    start_hz: int = 0
    stop_hz: int = 0
    points: int = 0
    captured_at: str = ""
    cable_loss_db: float = 0.0
    adapter_response_db: float = 0.0
    system_offset_db: float = 0.0
    notes: str = ""
    frequencies_mhz: list[float] = field(default_factory=list)
    reference_db: list[float] = field(default_factory=list)


class SoftwareReferenceCalibration:
    def __init__(self) -> None:
        self.state = SoftwareReferenceState()

    def capture(
        self,
        frequencies_mhz: np.ndarray,
        s21_db: np.ndarray,
        start_hz: int,
        stop_hz: int,
        points: int,
        notes: str = "",
    ) -> SoftwareReferenceState:
        if frequencies_mhz.size < 2 or s21_db.size != frequencies_mhz.size:
            raise ValueError("Reference S21 invalide ou insuffisante.")
        finite = np.isfinite(frequencies_mhz) & np.isfinite(s21_db)
        if np.count_nonzero(finite) < 2:
            raise ValueError("Reference S21 sans points valides.")
        frequencies_mhz = frequencies_mhz[finite]
        s21_db = s21_db[finite]
        self.state = SoftwareReferenceState(
            active=True,
            start_hz=start_hz,
            stop_hz=stop_hz,
            points=int(frequencies_mhz.size),
            captured_at=datetime.now().isoformat(timespec="seconds"),
            cable_loss_db=max(0.0, -float(np.nanmedian(s21_db))),
            adapter_response_db=float(np.nanmax(s21_db) - np.nanmin(s21_db)),
            system_offset_db=float(np.nanmedian(s21_db)),
            notes=notes,
            frequencies_mhz=frequencies_mhz.tolist(),
            reference_db=s21_db.tolist(),
        )
        return self.state

    def apply(self, frequencies_mhz: np.ndarray, s21_db: np.ndarray) -> tuple[np.ndarray, list[str]]:
        warnings = self.validate_sweep(frequencies_mhz)
        if not self.state.active or not self.state.reference_db:
            return s21_db, warnings
        reference_f = np.asarray(self.state.frequencies_mhz, dtype=float)
        reference_db = np.asarray(self.state.reference_db, dtype=float)
        interpolated_reference = np.interp(frequencies_mhz, reference_f, reference_db)
        return s21_db - interpolated_reference, warnings

    def validate_sweep(self, frequencies_mhz: np.ndarray) -> list[str]:
        warnings: list[str] = []
        if not self.state.active:
            warnings.append("reference S21 non capturee")
            return warnings
        start_hz = int(float(frequencies_mhz[0]) * 1_000_000)
        stop_hz = int(float(frequencies_mhz[-1]) * 1_000_000)
        if abs(start_hz - self.state.start_hz) > 1 or abs(stop_hz - self.state.stop_hz) > 1:
            warnings.append("sweep change depuis la reference")
        if abs(int(frequencies_mhz.size) - self.state.points) > 0:
            warnings.append("nombre de points different de la reference")
        return warnings

    def save(self, path: Path) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(asdict(self.state), indent=2), encoding="utf-8")
        return path

    def load(self, path: Path) -> SoftwareReferenceState:
        data = json.loads(path.read_text(encoding="utf-8"))
        self.state = SoftwareReferenceState(**data)
        return self.state

    def clear(self) -> None:
        self.state = SoftwareReferenceState()
