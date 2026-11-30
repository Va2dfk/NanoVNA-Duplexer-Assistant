from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass

import numpy as np


class VNAError(RuntimeError):
    pass


class VNAConnectionError(VNAError):
    pass


class VNATimeoutError(VNAError):
    pass


class VNAInvalidSweepError(VNAError):
    pass


@dataclass(frozen=True)
class VNAInfo:
    mode: str
    firmware: str = "--"
    port: str = "--"
    connected: bool = False


@dataclass(frozen=True)
class SweepConfig:
    start_hz: int
    stop_hz: int
    points: int


@dataclass(frozen=True)
class SParameterData:
    values: np.ndarray
    values_are_db: bool


class VNADevice(ABC):
    @abstractmethod
    def start(self) -> None:
        raise NotImplementedError

    @abstractmethod
    def stop(self) -> None:
        raise NotImplementedError

    @abstractmethod
    def sweep_s21(self, center_mhz: float, span_khz: int, points: int = 401) -> tuple[np.ndarray, np.ndarray]:
        raise NotImplementedError

    @abstractmethod
    def info(self) -> VNAInfo:
        raise NotImplementedError

    def sweep_s11(self, center_mhz: float, span_khz: int, points: int = 101) -> tuple[np.ndarray, np.ndarray]:
        """S11 (CH0) en dB: return loss = -S11."""
        raise NotImplementedError("Mesure S11 non disponible pour cette source VNA.")

    def recall_calibration(self, slot: int) -> None:
        raise NotImplementedError("Calibration is not implemented for this VNA device.")

    def set_if_bandwidth(self, hz: int) -> int:
        """Applique la bande IF et retourne la valeur reellement appliquee (Hz). Sans effet par defaut."""
        return hz

    def start_calibration(self, calibration_type: str, start_hz: int = 0, stop_hz: int = 0, points: int = 0) -> None:
        raise NotImplementedError("Calibration is not implemented for this VNA device.")

    def capture_open(self) -> None:
        raise NotImplementedError("Calibration is not implemented for this VNA device.")

    def capture_short(self) -> None:
        raise NotImplementedError("Calibration is not implemented for this VNA device.")

    def capture_load(self) -> None:
        raise NotImplementedError("Calibration is not implemented for this VNA device.")

    def capture_through(self) -> None:
        raise NotImplementedError("Calibration is not implemented for this VNA device.")

    def capture_isolation(self) -> None:
        raise NotImplementedError("Calibration is not implemented for this VNA device.")

    def apply_calibration(self) -> None:
        raise NotImplementedError("Calibration is not implemented for this VNA device.")

    def save_to_device(self, slot: int) -> None:
        raise NotImplementedError("Calibration save is not implemented for this VNA device.")
