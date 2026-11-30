from __future__ import annotations

import numpy as np

from nanovna.nanovna_device import NanoVNADevice


def test_configured_sweep_reads_scan_result_not_stale_data() -> None:
    device = NanoVNADevice(configure_sweep=True)
    sent: list[str] = []

    device_range = ["438200000 448200000 101"]  # plage changee a la main sur le NanoVNA

    def fake_command(command: str, timeout: float) -> list[str]:
        sent.append(command)
        if command == "sweep":
            return list(device_range)
        if command.startswith("sweep "):
            device_range[0] = command.removeprefix("sweep ")
            return []
        if command.startswith("scan"):
            return [f"{441_000_000 + i * 70_000} 0.5 0.0" for i in range(101)]
        if command == "frequencies":
            return [str(441_000_000 + i * 70_000) for i in range(101)]
        return ["0.25 0.0"] * 101  # `data 1`: balayage continu de l'ecran

    device._command = fake_command
    device._ensure_connected = lambda: None
    frequencies_mhz, s21_db = device.sweep_s21(444.5, 7_000, 101)

    # Plage changee: `scan` donne tout de suite un balayage propre de la nouvelle plage.
    assert sent == ["sweep", "sweep 441000000 448000000 101", "scan 441000000 448000000 101 5", "resume"]
    assert frequencies_mhz.size == 101
    assert np.isclose(frequencies_mhz[0], 441.0) and np.isclose(frequencies_mhz[-1], 448.0)
    assert np.allclose(s21_db, 20 * np.log10(0.5), atol=0.01)

    # Meme plage: on lit le balayage de l'ecran sans le mettre en pause (pas de `scan`).
    _, s21_db = device.sweep_s21(444.5, 7_000, 101)
    assert sent[4:] == ["sweep", "data 1", "frequencies"]
    assert np.allclose(s21_db, 20 * np.log10(0.25), atol=0.01)


def test_if_bandwidth_sends_divider_not_hz() -> None:
    device = NanoVNADevice()
    sent: list[str] = []

    def fake_command(command: str, timeout: float) -> list[str]:
        sent.append(command)
        divider = int(command.split()[1])
        return [f"bandwidth {divider} ({round(4000 / (divider + 1))}Hz)"]

    device._command = fake_command
    assert device.set_if_bandwidth(1000) == 1000
    assert device.set_if_bandwidth(10) == 10
    assert sent == ["bandwidth 3", "bandwidth 399"]


def test_s11_scan_and_recall() -> None:
    device = NanoVNADevice()
    sent: list[str] = []

    def fake_command(command: str, timeout: float) -> list[str]:
        sent.append(command)
        if command.startswith("scan"):
            return [f"{447_000_000 + i * 4_000} 0.1 0.0" for i in range(101)]  # |S11| = 0.1 -> RL 20 dB
        return []

    device._command = fake_command
    device._ensure_connected = lambda: None
    frequencies_mhz, s11_db = device.sweep_s11(447.2, 400, 101)
    assert sent[:2] == ["scan 447000000 447400000 101 3", "resume"]
    assert np.allclose(s11_db, -20.0, atol=0.01)
    device.recall_calibration(2)
    assert sent[-1] == "recall 2"
