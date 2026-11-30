from __future__ import annotations

from dataclasses import dataclass, field

from nanovna.device import VNAConnectionError, VNAInvalidSweepError


@dataclass
class CalibrationProtocolState:
    active: bool = False
    slot: int | None = None
    start_hz: int = 0
    stop_hz: int = 0
    points: int = 0
    completed_steps: list[str] = field(default_factory=list)
    debug_log: list[str] = field(default_factory=list)


class NanoVNACalibrationProtocol:
    """Console calibration protocol for NanoVNA-H/F/V2 style firmware."""

    def __init__(self, command_runner) -> None:
        self.command_runner = command_runner
        self.state = CalibrationProtocolState()

    def start(self, start_hz: int, stop_hz: int, points: int, reset: bool = True) -> None:
        self.state = CalibrationProtocolState(start_hz=start_hz, stop_hz=stop_hz, points=points)
        self._run(f"sweep {start_hz} {stop_hz} {points}", timeout=3.0)
        if reset:
            self._run("cal reset", timeout=3.0)

    def is_supported(self) -> tuple[bool, str]:
        try:
            lines = self._run("cal", timeout=2.0, allow_empty=True)
            text = " ".join(lines).lower()
            if any(token in text for token in ("cal", "open", "short", "load", "done", "on", "off")):
                return True, "Calibration native detectee."
            # Some firmwares return prompt-only for valid commands.
            return True, "Calibration native probablement supportee."
        except Exception as exc:
            return False, f"Calibration native non supportee: {exc}"

    def capture_open(self) -> None:
        self._capture("open")

    def capture_short(self) -> None:
        self._capture("short")

    def capture_load(self) -> None:
        self._capture("load")

    def capture_through(self) -> None:
        self._capture("thru")

    def capture_isolation(self) -> None:
        self._capture("isoln")

    def apply(self) -> None:
        self._run("cal done", timeout=4.0)
        self._run("cal on", timeout=2.0, allow_empty=True)
        self.state.active = True

    def save_to_device(self, slot: int) -> None:
        if slot < 0 or slot > 4:
            raise VNAInvalidSweepError("Slot calibration NanoVNA invalide. Utiliser 0 a 4.")
        self._run(f"save {slot}", timeout=4.0)
        self.state.slot = slot

    def recall(self, slot: int) -> None:
        if slot < 0 or slot > 4:
            raise VNAInvalidSweepError("Slot calibration NanoVNA invalide. Utiliser 0 a 4.")
        self._run(f"recall {slot}", timeout=4.0)
        self.state.active = True
        self.state.slot = slot

    def read_status(self) -> CalibrationProtocolState:
        try:
            lines = self._run("cal", timeout=2.0, allow_empty=True)
            if lines:
                text = " | ".join(lines).lower()
                self.state.active = self.state.active or "on" in text or "correction" in text
        except VNAConnectionError:
            raise
        except Exception as exc:
            self.state.debug_log.append(f"RX status error: {exc}")
        return self.state

    def _capture(self, step: str) -> None:
        # Le NanoVNA repond a la fin du balayage de capture: ~13 s a 10 Hz de bande IF.
        self._run(f"cal {step}", timeout=60.0)
        if step not in self.state.completed_steps:
            self.state.completed_steps.append(step)

    def _run(self, command: str, timeout: float, allow_empty: bool = False) -> list[str]:
        self.state.debug_log.append(f"TX {command}")
        lines = self.command_runner(command, timeout=timeout)
        self.state.debug_log.append("RX " + (" | ".join(lines) if lines else "<empty>"))
        if not lines and not allow_empty:
            # Many NanoVNA firmwares return only a prompt for cal commands. Treat
            # prompt-only as success because command_runner already saw the prompt.
            return []
        return lines
