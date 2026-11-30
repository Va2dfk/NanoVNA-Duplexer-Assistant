from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from rf.calibration import CalibrationManager
from rf.software_reference import SoftwareReferenceCalibration


class FakeCalibrationDevice:
    def __init__(self) -> None:
        self.calls: list[str] = []

    def start_calibration(self, calibration_type: str, start_hz: int = 0, stop_hz: int = 0, points: int = 0) -> None:
        self.calls.append(f"start:{calibration_type}")

    def capture_open(self) -> None:
        self.calls.append("open")

    def capture_short(self) -> None:
        self.calls.append("short")

    def capture_load(self) -> None:
        self.calls.append("load")

    def capture_through(self) -> None:
        self.calls.append("through")

    def capture_isolation(self) -> None:
        self.calls.append("isolation")

    def apply_calibration(self) -> None:
        self.calls.append("apply")

    def save_to_device(self, slot: int) -> None:
        self.calls.append(f"save:{slot}")


def test_s11_calibration_flow() -> None:
    manager = CalibrationManager()
    device = FakeCalibrationDevice()
    manager.start_calibration("s11", 441_950_000, 442_450_000, 401, "cable", "adapter", "notes", device)
    for expected in ("open", "short", "load"):
        manager.capture_current_step(device)
        manager.next_step()
        assert expected in device.calls
    manager.capture_current_step(device)
    assert manager.state.active
    assert manager.state.status == "active"


def test_save_to_device() -> None:
    manager = CalibrationManager()
    device = FakeCalibrationDevice()
    manager.start_calibration("s21", 100, 200, 101, "", "", "", device)
    manager.state.active = True
    manager.save_to_device(2, device)
    assert "save:2" in device.calls
    assert manager.state.completed_steps["save_2"] == "fait"


def test_sweep_range_warning() -> None:
    manager = CalibrationManager()
    manager.start_calibration("s21", 100, 200, 101, "", "", "", None)
    manager.state.active = True
    manager.state.status = "active"
    assert not manager.validate_sweep_range(100, 200, 101)
    assert "sweep hors plage calibree" in manager.validate_sweep_range(100, 201, 101)


def test_cable_changed_warning() -> None:
    manager = CalibrationManager()
    manager.start_calibration("s21", 100, 200, 101, "", "", "", None)
    manager.state.active = True
    manager.mark_cable_changed()
    assert not manager.state.active
    assert manager.state.status == "a revalider"


def test_save_load_calibration() -> None:
    manager = CalibrationManager()
    manager.start_calibration("s21", 100, 200, 101, "cable", "adapter", "notes", None)
    manager.state.active = True
    path = Path("calibrations/test-calibration.json")
    manager.save_calibration(path)
    loaded = CalibrationManager()
    loaded.load_calibration(path)
    assert loaded.state.cable_name == "cable"
    assert loaded.state.notes == "notes"
    assert json.loads(path.read_text(encoding="utf-8"))["active"] is True


def test_software_reference_correction() -> None:
    reference = SoftwareReferenceCalibration()
    frequencies = np.linspace(442.0, 442.5, 11)
    ref = np.full(11, -2.0)
    measured = np.array([-12.0] * 11)
    reference.capture(frequencies, ref, 442_000_000, 442_500_000, 11)
    corrected, warnings = reference.apply(frequencies, measured)
    assert not warnings
    assert np.allclose(corrected, -10.0)


def test_software_reference_sweep_warning() -> None:
    reference = SoftwareReferenceCalibration()
    frequencies = np.linspace(442.0, 442.5, 11)
    reference.capture(frequencies, np.zeros(11), 442_000_000, 442_500_000, 11)
    changed = np.linspace(442.1, 442.6, 11)
    assert "sweep change depuis la reference" in reference.validate_sweep(changed)


def test_full_two_port_calibration_with_isolation_skipped() -> None:
    manager = CalibrationManager()
    device = FakeCalibrationDevice()
    manager.start_calibration("complete_2_port", 441_000_000, 449_000_000, 101, "", "", "", device)
    while manager.current_step().key != "done":
        if manager.current_step().optional:
            manager.next_step()
            continue
        manager.capture_current_step(device)
        manager.next_step()
    manager.capture_current_step(device)
    assert manager.state.active
    assert device.calls == ["start:complete_2_port", "open", "short", "load", "through", "apply"]
