from __future__ import annotations

import csv
import json
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from typing import Any


def build_report_payload(
    organization: str,
    technician: str,
    duplexer_name: str,
    profile_name: str,
    rx_mhz: float,
    tx_mhz: float,
    final_status: str,
    validation: Any,
    cavity_results: list[Any],
    alerts: list[Any],
    calibration: Any | None = None,
    before_after: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "title": "Duplexer Calibration Report",
        "organization": organization,
        "technician": technician,
        "duplexer_name": duplexer_name,
        "profile_used": profile_name,
        "rx_mhz": rx_mhz,
        "tx_mhz": tx_mhz,
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "final_status": final_status,
        "validation": _safe_asdict(validation),
        "calibration": _safe_asdict(calibration) if calibration is not None else {},
        "cavities": [_safe_asdict(item) for item in cavity_results],
        "alerts": [_safe_asdict(item) for item in alerts],
        "before_after": before_after or {},
    }


def export_json(payload: dict[str, Any], path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return path


def export_csv(payload: dict[str, Any], path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["Duplexer Calibration Report"])
        for key in ("organization", "technician", "duplexer_name", "profile_used", "rx_mhz", "tx_mhz", "created_at", "final_status"):
            writer.writerow([key, payload.get(key, "")])
        calibration = payload.get("calibration", {})
        writer.writerow(["calibration_confirmed", calibration.get("active", "")])
        writer.writerow(["calibration_date", calibration.get("completed_at", "")])
        writer.writerow(["calibration_range_hz", f"{calibration.get('start_hz', '')}-{calibration.get('stop_hz', '')}"])
        writer.writerow(["calibration_points", calibration.get("points", "")])
        writer.writerow(["calibration_notes", calibration.get("notes", "")])
        writer.writerow([])
        writer.writerow(["section", "name", "value", "status", "message"])
        validation = payload.get("validation", {})
        for name in ("isolation_tx_rx", "isolation_rx_tx", "insertion_loss_tx", "insertion_loss_rx"):
            metric = validation.get(name, {})
            writer.writerow(["metric", name, metric.get("value", ""), metric.get("status", ""), metric.get("message", "")])
        writer.writerow([])
        writer.writerow(["cavity", "notch_mhz", "depth_db", "timestamp"])
        for cavity in payload.get("cavities", []):
            writer.writerow([cavity.get("cavity", ""), cavity.get("notch_mhz", ""), cavity.get("depth_db", ""), cavity.get("timestamp", "")])
        writer.writerow([])
        writer.writerow(["alert_level", "alert_message"])
        for alert in payload.get("alerts", []):
            writer.writerow([alert.get("level", ""), alert.get("message", "")])
        writer.writerow([])
        writer.writerow(["before_after", "metric", "before", "after", "delta"])
        for metric, values in payload.get("before_after", {}).items():
            writer.writerow(["before_after", metric, values.get("before", ""), values.get("after", ""), values.get("delta", "")])
    return path


def export_text_pdf(payload: dict[str, Any], path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    from PySide6.QtGui import QTextDocument
    from PySide6.QtPrintSupport import QPrinter

    validation = json.dumps(payload.get("validation", {}), indent=2).replace("\n", "<br>").replace(" ", "&nbsp;")
    calibration = payload.get("calibration", {})
    alerts = "<br>".join(f"{item.get('level', '')}: {item.get('message', '')}" for item in payload.get("alerts", [])) or "None"
    html = f"""
    <h1>Duplexer Calibration Report</h1>
    <p><b>Organization:</b> {payload.get('organization', '')}</p>
    <p><b>Technician:</b> {payload.get('technician', '')}</p>
    <p><b>Duplexer:</b> {payload.get('duplexer_name', '')}</p>
    <p><b>Profile:</b> {payload.get('profile_used', '')}</p>
    <p><b>RX/TX:</b> {payload.get('rx_mhz', '')} / {payload.get('tx_mhz', '')} MHz</p>
    <p><b>Date:</b> {payload.get('created_at', '')}</p>
    <h2>Final Status: {payload.get('final_status', '')}</h2>
    <h3>Validation</h3>
    <pre>{validation}</pre>
    <h3>Calibration</h3>
    <p><b>Confirmed:</b> {calibration.get('active', False)}</p>
    <p><b>Date:</b> {calibration.get('completed_at', '')}</p>
    <p><b>Range:</b> {calibration.get('start_hz', '')} - {calibration.get('stop_hz', '')} Hz</p>
    <p><b>Points:</b> {calibration.get('points', '')}</p>
    <p><b>Notes:</b> {calibration.get('notes', '')}</p>
    <h3>Alerts</h3>
    <p>{alerts}</p>
    """
    document = QTextDocument()
    document.setHtml(html)
    printer = QPrinter(QPrinter.PrinterMode.HighResolution)
    printer.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
    printer.setOutputFileName(str(path))
    document.print_(printer)
    return path


def _safe_asdict(value: Any) -> Any:
    if hasattr(value, "__dataclass_fields__"):
        return asdict(value)
    return value
