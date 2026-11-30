from __future__ import annotations

import math
import re
import time

import numpy as np
from serial import Serial, SerialException
from serial.tools import list_ports

from nanovna.calibration_protocol import NanoVNACalibrationProtocol
from nanovna.device import (
    SParameterData,
    SweepConfig,
    VNAConnectionError,
    VNADevice,
    VNAInfo,
    VNAInvalidSweepError,
    VNATimeoutError,
)


class NanoVNADevice(VNADevice):
    def __init__(
        self,
        port: str | None = None,
        baudrate: int = 115200,
        timeout: float = 2.0,
        configure_sweep: bool = False,
    ) -> None:
        self.requested_port = port
        self.baudrate = baudrate
        self.timeout = timeout
        self.configure_sweep = configure_sweep
        self.serial: Serial | None = None
        self.firmware = "--"
        self.port = "--"
        self.last_sweep = SweepConfig(start_hz=0, stop_hz=0, points=0)
        self.calibration_protocol: NanoVNACalibrationProtocol | None = None
        self.max_points: int | None = None

    def start(self) -> None:
        if self.serial and self.serial.is_open:
            return

        port = self.requested_port or self._auto_detect_port()
        if not port:
            raise VNAConnectionError("NanoVNA introuvable sur les ports serie USB.")

        try:
            self.serial = Serial(port=port, baudrate=self.baudrate, timeout=self.timeout, write_timeout=self.timeout)
            self.port = port
            self._enter_console()
            self.firmware = self._read_firmware()
            match = re.search(r"\bp:(\d+)", self.firmware)  # ex. NanoVNA-H "[p:101, ...]"
            self.max_points = int(match.group(1)) if match else None
            self.calibration_protocol = NanoVNACalibrationProtocol(self._command)
        except SerialException as exc:
            self.serial = None
            raise VNAConnectionError(f"Impossible d'ouvrir {port}: {exc}") from exc

    def stop(self) -> None:
        if self.serial:
            try:
                self.serial.close()
            except SerialException:
                pass
        self.serial = None

    def sweep_s21(self, center_mhz: float, span_khz: int, points: int = 401) -> tuple[np.ndarray, np.ndarray]:
        self._ensure_connected()
        if span_khz <= 0 or points < 11:
            raise VNAInvalidSweepError("Parametres sweep invalides.")

        half_span_hz = round(span_khz * 1000 / 2)
        center_hz = round(center_mhz * 1_000_000)
        start_hz = center_hz - half_span_hz
        stop_hz = center_hz + half_span_hz
        points = min(points, self.max_points or points)
        wanted = f"{start_hz} {stop_hz} {points}"
        # On relit la plage de l'ecran (elle peut etre changee sur l'appareil) et on lui redonne la notre.
        if self.configure_sweep and self._command("sweep", timeout=self.timeout) != [wanted]:
            self._command(f"sweep {wanted}", timeout=self.timeout)
            # Juste apres un changement, `data 1` melangerait ancien et nouveau balayage (~2 s pour
            # 101 points): `scan` bloque jusqu'a la fin et renvoie ce balayage. On ne l'utilise qu'ici,
            # car chaque `scan` met l'ecran en pause et l'empeche de finir de dessiner sa courbe.
            frequencies_hz, s21_data = self._scan(start_hz, stop_hz, points, outmask=5)
            actual_points = int(s21_data.values.size)
        else:
            s21_data = self._read_s21_with_retry()
            actual_points = int(s21_data.values.size)
            frequencies_hz = self._read_frequencies_with_retry()
            if frequencies_hz.size > actual_points:
                frequencies_hz = frequencies_hz[:actual_points]
            elif frequencies_hz.size < actual_points:
                frequencies_hz = np.linspace(start_hz, stop_hz, actual_points)
        if actual_points < 11:
            raise VNAInvalidSweepError(f"Sweep invalide: seulement {actual_points} points S21 recus.")
        self.last_sweep = SweepConfig(
            start_hz=int(frequencies_hz[0]),
            stop_hz=int(frequencies_hz[-1]),
            points=actual_points,
        )

        if s21_data.values_are_db:
            s21_db = s21_data.values.astype(float)
        else:
            magnitude = self._normalise_complex_magnitude(s21_data.values)
            s21_db = 20.0 * np.log10(magnitude)
        return frequencies_hz / 1_000_000.0, s21_db

    def set_if_bandwidth(self, hz: int) -> int:
        # Firmware DiSlord: `bandwidth N` prend un diviseur, IF = 4000 / (N + 1) Hz; reponse "bandwidth 3 (1000Hz)".
        # shortcut: base 4000 Hz du NanoVNA-H DiSlord; la valeur reelle relue est affichee si un autre firmware differe.
        divider = max(0, round(4000 / max(hz, 1)) - 1)
        lines = self._command(f"bandwidth {divider}", timeout=self.timeout)
        match = re.search(r"\((\d+)\s*Hz\)", " ".join(lines))
        return int(match.group(1)) if match else hz

    def sweep_s11(self, center_mhz: float, span_khz: int, points: int = 101) -> tuple[np.ndarray, np.ndarray]:
        self._ensure_connected()
        half_span_hz = round(span_khz * 1000 / 2)
        center_hz = round(center_mhz * 1_000_000)
        points = min(points, self.max_points or points)
        frequencies_hz, s11_data = self._scan(center_hz - half_span_hz, center_hz + half_span_hz, points, outmask=3)
        magnitude = self._normalise_complex_magnitude(s11_data.values)
        return frequencies_hz / 1_000_000.0, 20.0 * np.log10(magnitude)

    def _scan(self, start_hz: int, stop_hz: int, points: int, outmask: int) -> tuple[np.ndarray, SParameterData]:
        # outmask: 1 = frequence, 2 = S11 (CH0), 4 = S21 (CH1). 3 ou 5 donnent une ligne "freq re im" par point.
        # Timeout large: a 8-10 Hz de bande IF, un scan de 101 points prend ~13 s.
        lines = self._command(f"scan {start_hz} {stop_hz} {points} {outmask}", timeout=max(self.timeout, 60.0))
        # `scan` laisse le balayage en pause: sans `resume`, l'ecran et `data` restent figes sur ce scan.
        self._command("resume", timeout=self.timeout)
        rows = [
            [float(x) for x in re.findall(r"[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?", line)]
            for line in lines
        ]
        rows = [row for row in rows if len(row) == 3]
        if not rows:
            raise VNAInvalidSweepError(f"Reponse scan invalide du NanoVNA: {' | '.join(lines)[:120]}")
        data = np.asarray(rows, dtype=float)
        return data[:, 0], SParameterData(data[:, 1] + 1j * data[:, 2], False)

    def _read_s21_with_retry(self) -> SParameterData:
        last_error: Exception | None = None
        for _ in range(3):
            try:
                data_lines = self._command("data 1", timeout=max(self.timeout, 4.0))
                return self._parse_sparameter_data(data_lines)
            except (VNAInvalidSweepError, VNATimeoutError, VNAConnectionError) as exc:
                last_error = exc
                time.sleep(0.25)
        raise VNAInvalidSweepError(f"S21 non disponible pendant la calibration ou le sweep: {last_error}")

    def _read_frequencies_with_retry(self) -> np.ndarray:
        last_error: Exception | None = None
        for _ in range(3):
            try:
                frequency_lines = self._command("frequencies", timeout=self.timeout)
                frequencies_hz = self._parse_frequencies(frequency_lines)
                if frequencies_hz.size:
                    return frequencies_hz
            except (VNATimeoutError, VNAConnectionError) as exc:
                last_error = exc
            time.sleep(0.25)
        raise VNAInvalidSweepError(f"Frequences non disponibles pendant la calibration ou le sweep: {last_error}")

    def info(self) -> VNAInfo:
        calibration_text = ""
        if self.calibration_protocol and self.calibration_protocol.state.active:
            slot = self.calibration_protocol.state.slot
            calibration_text = f" | CAL active" + (f" slot {slot}" if slot is not None else "")
        return VNAInfo(
            mode="NanoVNA reel",
            firmware=(self.firmware or "--") + calibration_text,
            port=self.port or "--",
            connected=bool(self.serial and self.serial.is_open),
        )

    def start_calibration(self, calibration_type: str, start_hz: int = 0, stop_hz: int = 0, points: int = 0) -> None:
        self._ensure_connected()
        if not start_hz or not stop_hz or not points:
            start_hz, stop_hz, points = self._calibration_sweep_config()
        self._protocol().start(start_hz, stop_hz, points, reset=True)

    def capture_open(self) -> None:
        self._protocol().capture_open()

    def capture_short(self) -> None:
        self._protocol().capture_short()

    def capture_load(self) -> None:
        self._protocol().capture_load()

    def capture_through(self) -> None:
        self._protocol().capture_through()

    def capture_isolation(self) -> None:
        self._protocol().capture_isolation()

    def apply_calibration(self) -> None:
        self._protocol().apply()
        self._protocol().read_status()

    def save_to_device(self, slot: int) -> None:
        self._protocol().save_to_device(slot)

    def recall_calibration(self, slot: int) -> None:
        self._protocol().recall(slot)

    def calibration_debug_log(self) -> list[str]:
        if not self.calibration_protocol:
            return []
        return self.calibration_protocol.state.debug_log[-80:]

    def native_calibration_supported(self) -> tuple[bool, str]:
        return self._protocol().is_supported()

    def _protocol(self) -> NanoVNACalibrationProtocol:
        self._ensure_connected()
        if self.calibration_protocol is None:
            self.calibration_protocol = NanoVNACalibrationProtocol(self._command)
        return self.calibration_protocol

    def _calibration_sweep_config(self) -> tuple[int, int, int]:
        if self.last_sweep.points:
            return self.last_sweep.start_hz, self.last_sweep.stop_hz, self.last_sweep.points
        return 0, 0, 101

    def _auto_detect_port(self) -> str | None:
        ports = list(list_ports.comports())
        scored_ports: list[tuple[int, str]] = []
        for port in ports:
            text = " ".join(
                str(value or "")
                for value in (port.device, port.description, port.manufacturer, port.product, port.hwid)
            ).lower()
            score = 0
            if "nanovna" in text:
                score += 100
            if "usb" in text or "acm" in text or "cdc" in text:
                score += 20
            if "ch340" in text or "ch341" in text or "cp210" in text:
                score += 15
            if "serial" in text:
                score += 10
            if score:
                scored_ports.append((score, port.device))

        for _, device in sorted(scored_ports, reverse=True):
            if self._probe_port(device):
                return device

        for port in ports:
            if self._probe_port(port.device):
                return port.device
        return None

    def _probe_port(self, port: str) -> bool:
        try:
            with Serial(port=port, baudrate=self.baudrate, timeout=0.8, write_timeout=0.8) as serial:
                serial.reset_input_buffer()
                serial.write(b"\r")
                serial.write(b"info\r")
                response = serial.read_until(b"ch> ", size=4096).decode(errors="ignore").lower()
                return "nanovna" in response or "ch> " in response or "version" in response
        except (OSError, SerialException):
            return False

    def _enter_console(self) -> None:
        assert self.serial is not None
        self.serial.reset_input_buffer()
        self.serial.write(b"\r")
        response = self.serial.read_until(b"ch> ", size=4096)
        if not response:
            raise VNATimeoutError("Timeout USB: aucune reponse du NanoVNA.")

    def _read_firmware(self) -> str:
        lines = self._command("info", timeout=self.timeout)
        text = " | ".join(line for line in lines if line and not line.startswith("ch>"))
        return text[:180] if text else "NanoVNA detecte"

    def _ensure_connected(self) -> None:
        if not self.serial or not self.serial.is_open:
            raise VNAConnectionError("NanoVNA debranche ou non connecte.")

    def _command(self, command: str, timeout: float) -> list[str]:
        self._ensure_connected()
        assert self.serial is not None
        original_timeout = None
        try:
            original_timeout = self.serial.timeout
            self.serial.timeout = timeout
            self.serial.reset_input_buffer()
            self.serial.write(command.encode("ascii") + b"\r")
            response = self.serial.read_until(b"ch> ", size=262144)
        except SerialException as exc:
            self.stop()
            raise VNAConnectionError(f"NanoVNA debranche ou port USB indisponible: {exc}") from exc
        finally:
            if self.serial and original_timeout is not None:
                try:
                    self.serial.timeout = original_timeout
                except SerialException:
                    self.stop()

        if not response:
            raise VNATimeoutError(f"Timeout USB pendant la commande '{command}'.")

        text = response.decode(errors="ignore").replace("\r", "\n")
        lines = []
        for raw_line in text.splitlines():
            line = raw_line.strip()
            if not line or line == command or line == "ch>":
                continue
            if line.endswith("ch>"):
                line = line[:-3].strip()
            if line:
                lines.append(line)
        return lines

    def _parse_frequencies(self, lines: list[str]) -> np.ndarray:
        values = []
        for line in lines:
            numbers = re.findall(r"[-+]?\d+(?:\.\d+)?", line)
            if len(numbers) == 1:
                values.append(float(numbers[0]))
        return np.asarray(values, dtype=float)

    def _parse_sparameter_data(self, lines: list[str]) -> SParameterData:
        two_column_rows: list[tuple[float, float]] = []
        single_values: list[float] = []
        for line in lines:
            numbers = re.findall(r"[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?", line)
            if len(numbers) == 1:
                value = float(numbers[0])
                if math.isfinite(value):
                    single_values.append(value)
            if len(numbers) >= 2:
                real = float(numbers[-2])
                imag = float(numbers[-1])
                if math.isfinite(real) and math.isfinite(imag):
                    two_column_rows.append((real, imag))

        if single_values and not two_column_rows:
            return SParameterData(np.asarray(single_values, dtype=float), True)

        if not two_column_rows:
            raise VNAInvalidSweepError("Aucune donnee S21 valide recue du NanoVNA.")

        first_values = np.asarray([row[0] for row in two_column_rows], dtype=float)
        second_values = np.asarray([row[1] for row in two_column_rows], dtype=float)
        index_like = np.allclose(first_values, np.arange(first_values.size), atol=0.01)
        db_like = np.nanmin(second_values) > -200.0 and np.nanmax(second_values) < 200.0
        if index_like and db_like:
            return SParameterData(second_values, True)

        complex_values = np.asarray([complex(real, imag) for real, imag in two_column_rows], dtype=complex)
        return SParameterData(complex_values, False)

    def _parse_complex_pairs(self, lines: list[str]) -> np.ndarray:
        data = self._parse_sparameter_data(lines)
        return data.values

    def _normalise_complex_magnitude(self, values: np.ndarray) -> np.ndarray:
        magnitude = np.maximum(np.abs(values.astype(complex)), 1e-12)
        db_without_scale = 20.0 * np.log10(magnitude)
        median_db = float(np.nanmedian(db_without_scale))

        # Some NanoVNA-H firmwares return calibrated data as fixed-point integers
        # instead of unit-scaled floats. Pick the smallest common binary scale that
        # brings the sweep back near a realistic S21 display range.
        if median_db > 20.0:
            for scale in (2**30, 2**29, 2**28, 2**27, 2**26, 1_000_000, 100_000, 10_000, 1000):
                scaled = magnitude / scale
                scaled_db = 20.0 * np.log10(np.maximum(scaled, 1e-12))
                scaled_median = float(np.nanmedian(scaled_db))
                if -100.0 <= scaled_median <= 20.0:
                    return np.maximum(scaled, 1e-12)

        return magnitude
