from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Protocol


class CalibrationDevice(Protocol):
    def start_calibration(self, calibration_type: str, start_hz: int = 0, stop_hz: int = 0, points: int = 0) -> None: ...
    def capture_open(self) -> None: ...
    def capture_short(self) -> None: ...
    def capture_load(self) -> None: ...
    def capture_through(self) -> None: ...
    def capture_isolation(self) -> None: ...
    def apply_calibration(self) -> None: ...
    def save_to_device(self, slot: int) -> None: ...


@dataclass(frozen=True)
class CalibrationStep:
    key: str
    title: str
    instruction: str
    port: str
    optional: bool = False


@dataclass
class CalibrationState:
    calibration_type: str = "complete_2_port"
    start_hz: int = 0
    stop_hz: int = 0
    points: int = 0
    cable_name: str = ""
    adapter_name: str = ""
    notes: str = ""
    active: bool = False
    status: str = "non faite"
    started_at: str = ""
    completed_at: str = ""
    current_step_index: int = 0
    completed_steps: dict[str, str] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)
    sweep_signature: str = ""


class CalibrationManager:
    def __init__(self) -> None:
        self.state = CalibrationState()

    def steps_for_mode(self, calibration_type: str) -> list[CalibrationStep]:
        common = [
            CalibrationStep("open", "OPEN", "Visser le standard OPEN au bout du cable CH0 (rien d'autre branche).", "CH0"),
            CalibrationStep("short", "SHORT", "Remplacer par le standard SHORT au bout du cable CH0.", "CH0"),
            CalibrationStep("load", "LOAD", "Remplacer par la charge LOAD 50 ohms au bout du cable CH0.", "CH0"),
        ]
        if calibration_type == "s11":
            return [*common, CalibrationStep("done", "DONE", "Appliquer la calibration S11.", "CH0")]
        if calibration_type == "s21":
            return [
                CalibrationStep("through", "THROUGH", "Relier CH0 vers CH1 avec le cable de mesure.", "CH0 -> CH1"),
                CalibrationStep("done", "DONE", "Appliquer la calibration S21/THROUGH.", "CH0 -> CH1"),
            ]
        # Ordre recommande par le NanoVNA: OPEN, SHORT, LOAD, ISOLATION, THRU, DONE.
        return [
            *common,
            CalibrationStep(
                "isolation",
                "ISOLATION",
                "Charge 50 ohms au bout du cable CH1 (et une sur CH0 si vous en avez deux). "
                "Important pour mesurer des notches profonds.",
                "CH0 + CH1",
                optional=True,
            ),
            CalibrationStep("through", "THROUGH", "Relier les bouts des cables CH0 et CH1 avec l'adaptateur N-N (barrel).", "CH0 -> CH1"),
            CalibrationStep("done", "DONE", "Appliquer la calibration complete 2 ports.", "CH0 + CH1"),
        ]

    def start_calibration(
        self,
        calibration_type: str,
        start_hz: int,
        stop_hz: int,
        points: int,
        cable_name: str,
        adapter_name: str,
        notes: str,
        device: CalibrationDevice | None = None,
    ) -> CalibrationState:
        self.state = CalibrationState(
            calibration_type=calibration_type,
            start_hz=start_hz,
            stop_hz=stop_hz,
            points=points,
            cable_name=cable_name,
            adapter_name=adapter_name,
            notes=notes,
            status="en cours",
            started_at=datetime.now().isoformat(timespec="seconds"),
            sweep_signature=self._signature(start_hz, stop_hz, points),
        )
        if device:
            device.start_calibration(calibration_type, start_hz, stop_hz, points)
        return self.state

    def save_to_device(self, slot: int, device: CalibrationDevice | None = None) -> CalibrationState:
        if not self.state.active:
            self.state.status = "erreur"
            self.state.errors.append("Calibration non appliquee: impossible de sauvegarder dans le NanoVNA.")
            return self.state
        try:
            if device:
                device.save_to_device(slot)
            self.state.completed_steps[f"save_{slot}"] = "fait"
        except Exception as exc:
            self.state.status = "erreur"
            self.state.errors.append(str(exc))
        return self.state

    def current_step(self) -> CalibrationStep:
        steps = self.steps_for_mode(self.state.calibration_type)
        return steps[min(self.state.current_step_index, len(steps) - 1)]

    def capture_current_step(self, device: CalibrationDevice | None = None, simulate_error: bool = False) -> CalibrationState:
        step = self.current_step()
        if step.key == "done":
            return self.apply_calibration(device)
        try:
            if simulate_error:
                raise RuntimeError("Erreur calibration simulee")
            if device:
                self._call_device_capture(device, step.key)
            self.state.completed_steps[step.key] = "fait"
        except Exception as exc:
            self.state.completed_steps[step.key] = "erreur"
            self.state.errors.append(str(exc))
            self.state.status = "erreur"
        return self.state

    def next_step(self) -> CalibrationState:
        steps = self.steps_for_mode(self.state.calibration_type)
        self.state.current_step_index = min(self.state.current_step_index + 1, len(steps) - 1)
        return self.state

    def apply_calibration(self, device: CalibrationDevice | None = None) -> CalibrationState:
        required = [step.key for step in self.steps_for_mode(self.state.calibration_type) if not step.optional and step.key != "done"]
        missing = [step for step in required if self.state.completed_steps.get(step) != "fait"]
        if missing:
            self.state.status = "erreur"
            self.state.errors.append("Etapes manquantes: " + ", ".join(missing))
            return self.state
        try:
            if device:
                device.apply_calibration()
            self.state.active = True
            self.state.status = "active"
            self.state.completed_at = datetime.now().isoformat(timespec="seconds")
            self.state.completed_steps["done"] = "fait"
        except Exception as exc:
            self.state.status = "erreur"
            self.state.errors.append(str(exc))
        return self.state

    def save_calibration(self, path: Path) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(asdict(self.state), indent=2), encoding="utf-8")
        return path

    def load_calibration(self, path: Path) -> CalibrationState:
        data = json.loads(path.read_text(encoding="utf-8"))
        self.state = CalibrationState(**data)
        return self.state

    def validate_sweep_range(self, start_hz: int, stop_hz: int, points: int) -> list[str]:
        warnings: list[str] = []
        if not self.state.active:
            warnings.append("calibration non faite")
            return warnings
        if self.state.sweep_signature != self._signature(start_hz, stop_hz, points):
            warnings.append("sweep hors plage calibree")
        return warnings

    def mark_cable_changed(self) -> None:
        self.state.active = False
        self.state.status = "a revalider"
        self.state.errors.append("cable change apres calibration")

    def _call_device_capture(self, device: CalibrationDevice, step_key: str) -> None:
        calls = {
            "open": device.capture_open,
            "short": device.capture_short,
            "load": device.capture_load,
            "through": device.capture_through,
            "isolation": device.capture_isolation,
        }
        calls[step_key]()

    def _signature(self, start_hz: int, stop_hz: int, points: int) -> str:
        return f"{start_hz}:{stop_hz}:{points}"
