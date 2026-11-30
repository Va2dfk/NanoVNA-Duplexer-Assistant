from __future__ import annotations

import json
import time
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QTimer, Qt
from PySide6.QtGui import QAction, QActionGroup, QColor, QPalette
from PySide6.QtWidgets import (
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QCheckBox,
    QPlainTextEdit,
    QDialog,
    QDialogButtonBox,
    QScrollArea,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)
import pyqtgraph as pg
import numpy as np

from nanovna.device import VNAError
from nanovna.nanovna_device import NanoVNADevice
from nanovna.simulated import SimulatedVNA
from rf.ai_tuning_assistant import AITuningAssistant
from rf.coupling_advisor import analyze_coupling
from rf.duplexer_rules import evaluate_notch
from rf.calibration import CalibrationManager
from rf.notch_detector import detect_deepest_notch, detect_local_notches
from rf.profile_advisor import (
    UnknownDuplexerInput,
    assess_profile_match,
    profile_threshold_summary,
    suggest_unknown_profile,
)
from rf.reports import build_report_payload, export_csv, export_json, export_text_pdf
from rf.software_reference import SoftwareReferenceCalibration
from rf.validation import (
    CavityMemory,
    DriftResult,
    DriftTracker,
    FinalValidation,
    analyze_notch,
    estimate_insertion_loss,
    estimate_isolation_from_notch,
    evaluate_insertion_loss,
    evaluate_isolation,
    evaluate_return_loss,
    final_validation,
    readiness_message,
    thresholds_from_profile,
)
from ui.ai_panel import AIPanel
from ui.profile_editor import ProfileEditorDialog, add_profile_to_file


class DashboardWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("NanoVNA Duplexer Assistant - Simulation")
        self.resize(1280, 820)

        self.mode = "simulation"
        self.vna = SimulatedVNA()
        self.last_error_message = ""
        self.last_frequencies_mhz: np.ndarray | None = None
        self.last_s21_db: np.ndarray | None = None
        self.before_curve: tuple[np.ndarray, np.ndarray] | None = None
        self.after_curve: tuple[np.ndarray, np.ndarray] | None = None
        self.last_validation: FinalValidation | None = None
        self.ai_assistant = AITuningAssistant()
        self.calibration_manager = CalibrationManager()
        self.software_reference = SoftwareReferenceCalibration()
        self.cavity_memory = CavityMemory()
        self.drift_tracker = DriftTracker()
        self.stability_started_at: float | None = None
        self.profile_confirmed = False
        self.timer = QTimer(self)
        self.timer.setInterval(120)
        self.timer.timeout.connect(self._update_sweep)

        self._build_ui()
        self._build_menu()
        self._apply_dark_plot_style()
        self.configure_sweep_checkbox.setVisible(False)
        self._refresh_connection_panel()
        self._refresh_calibration_ui()

    def _build_ui(self) -> None:
        root = QWidget(self)
        self.setCentralWidget(root)

        shell_layout = QVBoxLayout(root)
        shell_layout.setContentsMargins(0, 0, 0, 0)
        self.tabs = QTabWidget()
        shell_layout.addWidget(self.tabs)

        measurement_tab = QWidget()
        layout = QVBoxLayout(measurement_tab)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(12)

        self.controls_box = QGroupBox("Simulation")
        controls = self.controls_box
        controls_layout = QGridLayout(controls)
        controls_layout.setHorizontalSpacing(16)
        controls_layout.setVerticalSpacing(10)

        self.target_input = QDoubleSpinBox()
        self.target_input.setDecimals(3)
        self.target_input.setRange(1.000, 6000.000)
        self.target_input.setSingleStep(0.005)
        self.target_input.setValue(442.200)
        self.target_input.setSuffix(" MHz")

        self.center_input = QDoubleSpinBox()
        self.center_input.setDecimals(3)
        self.center_input.setRange(1.000, 6000.000)
        self.center_input.setSingleStep(0.1)
        self.center_input.setValue(442.200)
        self.center_input.setSuffix(" MHz")
        center_on_target_button = QPushButton("Centrer sur cible")
        center_on_target_button.clicked.connect(lambda: self.center_input.setValue(self.target_input.value()))
        center_row = QHBoxLayout()
        center_row.addWidget(self.center_input)
        center_row.addWidget(center_on_target_button)

        self.span_input = QSpinBox()
        self.span_input.setRange(10, 50_000)
        self.span_input.setSingleStep(100)
        self.span_input.setValue(500)
        self.span_input.setSuffix(" kHz")

        self.points_input = QSpinBox()
        self.points_input.setRange(11, 401)
        self.points_input.setValue(101)
        self.points_input.setToolTip("Limite au maximum du firmware (101 sur NanoVNA-H).")

        form = QFormLayout()
        form.addRow("Frequence cible", self.target_input)
        form.addRow("Centre sweep", center_row)
        form.addRow("Span", self.span_input)
        form.addRow("Points", self.points_input)

        self.if_bandwidth_combo = QComboBox()
        self.if_bandwidth_combo.addItem("Ne pas changer", None)
        for hz in (1000, 300, 100, 30, 10):
            self.if_bandwidth_combo.addItem(f"{hz} Hz", hz)
        self.if_bandwidth_combo.setToolTip(
            "Plus bas = moins de bruit (fond de notch plus net) mais balayage plus lent: ~13 s a 10 Hz."
        )
        self.if_bandwidth_combo.currentIndexChanged.connect(self._apply_if_bandwidth)
        self.if_bandwidth_label = QLabel("")
        if_row = QHBoxLayout()
        if_row.addWidget(self.if_bandwidth_combo)
        if_row.addWidget(self.if_bandwidth_label)
        form.addRow("Bande IF", if_row)

        self.span_mode_combo = QComboBox()
        self.span_mode_combo.addItem("Span auto: Wide", 5000)
        self.span_mode_combo.addItem("Span auto: Medium", 1000)
        self.span_mode_combo.addItem("Span auto: Fine", 200)
        self.span_mode_combo.setCurrentIndex(1)
        self.span_mode_combo.currentIndexChanged.connect(self._apply_span_mode)
        form.addRow("Mode span", self.span_mode_combo)

        self.start_stop_button = QPushButton("Start simulation")
        self.start_stop_button.setCheckable(True)
        self.start_stop_button.clicked.connect(self._toggle_run)

        self.configure_sweep_checkbox = QCheckBox("Piloter le NanoVNA (centre / span / points)")
        self.configure_sweep_checkbox.setToolTip(
            "Desactive par defaut pour preserver la calibration courante du NanoVNA."
            " Hors de la plage calibree, le NanoVNA interpole sa calibration."
        )

        controls_layout.addLayout(form, 0, 0)
        controls_layout.addWidget(self.start_stop_button, 0, 1, alignment=Qt.AlignmentFlag.AlignTop)
        controls_layout.addWidget(self.configure_sweep_checkbox, 1, 1, alignment=Qt.AlignmentFlag.AlignTop)

        checklist = QGroupBox("Checklist branchement")
        checklist_layout = QVBoxLayout(checklist)
        self.check_ch0_ch1 = QCheckBox("CH0 et CH1 branches selon la mesure")
        self.check_unused_50 = QCheckBox("Port inutilise termine avec charge 50 ohms")
        self.check_reference_or_cal = QCheckBox("Reference S21 ou calibration confirmee si necessaire")
        checklist_layout.addWidget(self.check_ch0_ch1)
        checklist_layout.addWidget(self.check_unused_50)
        checklist_layout.addWidget(self.check_reference_or_cal)
        controls_layout.addWidget(checklist, 0, 3, 2, 1)

        connection = QGroupBox("Connexion")
        connection_layout = QFormLayout(connection)
        self.mode_label = QLabel("--")
        self.firmware_label = QLabel("--")
        self.port_label = QLabel("--")
        self.connection_state_label = QLabel("--")
        self.sweep_range_label = QLabel("--")
        connection_layout.addRow("Mode", self.mode_label)
        connection_layout.addRow("Firmware", self.firmware_label)
        connection_layout.addRow("Port COM", self.port_label)
        connection_layout.addRow("Etat connexion", self.connection_state_label)
        connection_layout.addRow("Sweep", self.sweep_range_label)
        controls_layout.addWidget(connection, 0, 2)

        self.notch_freq_label = QLabel("--")
        self.depth_label = QLabel("--")
        self.offset_label = QLabel("--")
        self.status_label = QLabel("ARRET")
        self.status_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.status_label.setMinimumWidth(110)
        self.status_label.setStyleSheet("font-weight: 700; padding: 8px; border-radius: 4px; background: #555;")
        self.message_label = QLabel("Pret pour la simulation")
        self.message_label.setStyleSheet("font-size: 18px; font-weight: 600;")
        self.other_notches_label = QLabel("--")
        self.other_notches_label.setStyleSheet("font-size: 13px;")

        metrics = QHBoxLayout()
        metrics.addWidget(self._metric_box("Notch", self.notch_freq_label))
        metrics.addWidget(self._metric_box("Profondeur", self.depth_label))
        metrics.addWidget(self._metric_box("Ecart", self.offset_label))
        metrics.addWidget(self._metric_box("Statut", self.status_label))
        metrics.addWidget(self._metric_box("Autres notches", self.other_notches_label))
        metrics.addStretch(1)

        self.plot = pg.PlotWidget()
        self.plot.setLabel("left", "S21", units="dB")
        self.plot.setLabel("bottom", "Frequence", units="MHz")
        self.plot.showGrid(x=True, y=True, alpha=0.28)
        self.plot.setYRange(-80, 5)
        self.plot.enableAutoRange(axis="y", enable=False)
        self.s21_curve = self.plot.plot(pen=pg.mkPen("#00d1ff", width=2))
        self.before_curve_item = self.plot.plot(pen=pg.mkPen("#8ce99a", width=1.4, style=Qt.PenStyle.DashLine))
        self.after_curve_item = self.plot.plot(pen=pg.mkPen("#ffffff", width=1.2, style=Qt.PenStyle.DotLine))
        self.target_line = pg.InfiniteLine(angle=90, pen=pg.mkPen("#f2c94c", width=1.5, style=Qt.PenStyle.DashLine))
        self.notch_line = pg.InfiniteLine(angle=90, pen=pg.mkPen("#ff4d6d", width=1.5))
        self.plot.addItem(self.target_line)
        self.plot.addItem(self.notch_line)
        self.secondary_notch_lines: list[pg.InfiniteLine] = []

        layout.addWidget(controls)
        layout.addLayout(metrics)
        layout.addWidget(self.message_label)
        layout.addWidget(self.plot, stretch=1)
        self.tabs.addTab(measurement_tab, "Sweep live")
        self.tabs.addTab(self._scrollable_tab(self._build_calibration_tab()), "Software Reference Calibration")
        self.tabs.addTab(self._scrollable_tab(self._build_validation_tab()), "Validation RF")
        self.ai_panel = AIPanel(self.ai_assistant)
        self.tabs.addTab(self._scrollable_tab(self.ai_panel), "Assistant IA")

    def _scrollable_tab(self, widget: QWidget) -> QScrollArea:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setWidget(widget)
        return scroll

    def _build_calibration_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(12)

        setup_box = QGroupBox("Software Reference Calibration")
        setup = QGridLayout(setup_box)
        self.calibration_mode_selector = QComboBox()
        self.calibration_mode_selector.addItem("Software Reference Calibration", "software")
        self.calibration_mode_selector.addItem("Native NanoVNA Calibration (experimental)", "native")
        self.calibration_mode_selector.currentIndexChanged.connect(self._refresh_calibration_mode_ui)
        self.cable_input = QLineEdit("Cable test")
        self.adapter_input = QLineEdit("Adaptateurs SMA")
        self.calibration_notes_input = QLineEdit("")
        self.reference_enabled_checkbox = QCheckBox("Appliquer correction S21 automatiquement")
        self.reference_enabled_checkbox.setChecked(True)
        setup.addWidget(QLabel("Mode calibration"), 0, 0)
        setup.addWidget(self.calibration_mode_selector, 0, 1)
        setup.addWidget(QLabel("Cable"), 0, 2)
        setup.addWidget(self.cable_input, 0, 3)
        setup.addWidget(QLabel("Adaptateurs"), 1, 0)
        setup.addWidget(self.adapter_input, 1, 1)
        setup.addWidget(QLabel("Notes"), 1, 2)
        setup.addWidget(self.calibration_notes_input, 1, 3)
        setup.addWidget(self.reference_enabled_checkbox, 2, 0, 1, 2)

        self.calibration_status_label = QLabel("REFERENCE NON CAPTUREE")
        self.calibration_status_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.calibration_status_label.setStyleSheet("font-size: 24px; font-weight: 800; padding: 14px; border-radius: 6px; background: #c92a2a; color: white;")
        self.calibration_step_title = QLabel("Connecter CH0 directement a CH1")
        self.calibration_step_title.setStyleSheet("font-size: 24px; font-weight: 800;")
        self.calibration_instruction = QLabel("Branchez le cable/adaptateurs de reference entre CH0 et CH1, puis cliquez Capture Reference. Toutes les mesures S21 suivantes seront corrigees par S21 mesure - S21 reference.")
        self.calibration_instruction.setWordWrap(True)
        self.calibration_instruction.setStyleSheet("font-size: 18px;")
        self.calibration_port_label = QLabel("CH0 -> CH1")
        self.calibration_step_state_label = QLabel("non fait")
        self.calibration_warning_label = QLabel("--")
        self.calibration_warning_label.setWordWrap(True)
        self.calibration_warning_label.setStyleSheet("font-size: 14px; color: #f8f9fa; background: #101820; padding: 10px; border-radius: 4px;")

        button_row = QHBoxLayout()
        self.measure_calibration_button = QPushButton("Capture Reference")
        self.save_calibration_button = QPushButton("Sauvegarder reference")
        self.load_calibration_button = QPushButton("Charger reference")
        self.clear_reference_button = QPushButton("Desactiver reference")
        self.detect_native_calibration_button = QPushButton("Tester support natif")
        self.native_open_button = QPushButton("OPEN natif")
        self.native_short_button = QPushButton("SHORT natif")
        self.native_load_button = QPushButton("LOAD natif")
        self.native_through_button = QPushButton("THROUGH natif")
        self.native_apply_button = QPushButton("APPLY natif")
        self.measure_calibration_button.clicked.connect(self._capture_reference)
        self.save_calibration_button.clicked.connect(self._save_calibration)
        self.load_calibration_button.clicked.connect(self._load_calibration)
        self.clear_reference_button.clicked.connect(self._clear_reference)
        self.detect_native_calibration_button.clicked.connect(self._detect_native_calibration)
        self.native_open_button.clicked.connect(lambda: self._native_capture("open"))
        self.native_short_button.clicked.connect(lambda: self._native_capture("short"))
        self.native_load_button.clicked.connect(lambda: self._native_capture("load"))
        self.native_through_button.clicked.connect(lambda: self._native_capture("through"))
        self.native_apply_button.clicked.connect(lambda: self._native_capture("apply"))
        for button in (
            self.measure_calibration_button,
            self.save_calibration_button,
            self.load_calibration_button,
            self.clear_reference_button,
            self.detect_native_calibration_button,
            self.native_open_button,
            self.native_short_button,
            self.native_load_button,
            self.native_through_button,
            self.native_apply_button,
        ):
            button_row.addWidget(button)

        step_box = QGroupBox("Reference S21")
        step = QFormLayout(step_box)
        step.addRow("Statut", self.calibration_status_label)
        step.addRow("Branchement", self.calibration_step_title)
        step.addRow("Instruction", self.calibration_instruction)
        step.addRow("Port", self.calibration_port_label)
        step.addRow("Etat reference", self.calibration_step_state_label)
        step.addRow("Avertissements", self.calibration_warning_label)

        live_box = QGroupBox("Etat reference logicielle")
        live = QFormLayout(live_box)
        self.device_cal_active_label = QLabel("non")
        self.device_cal_slot_label = QLabel("--")
        self.device_cal_range_label = QLabel("--")
        self.device_cal_points_label = QLabel("--")
        self.reference_loss_label = QLabel("--")
        live.addRow("Reference active", self.device_cal_active_label)
        live.addRow("Capture", self.device_cal_slot_label)
        live.addRow("Plage reference", self.device_cal_range_label)
        live.addRow("Points sweep", self.device_cal_points_label)
        live.addRow("Perte cable estimee", self.reference_loss_label)

        debug_box = QGroupBox("Details reference")
        debug_layout = QVBoxLayout(debug_box)
        self.calibration_debug_console = QPlainTextEdit()
        self.calibration_debug_console.setReadOnly(True)
        self.calibration_debug_console.setMaximumBlockCount(250)
        debug_layout.addWidget(self.calibration_debug_console)

        layout.addWidget(setup_box)
        layout.addWidget(step_box)
        layout.addWidget(live_box)
        layout.addLayout(button_row)
        layout.addWidget(debug_box)
        layout.addStretch(1)
        self._refresh_calibration_mode_ui()
        return tab

    def _build_validation_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(12)

        setup_box = QGroupBox("Profil et simulation")
        setup = QGridLayout(setup_box)
        self.profile_combo = QComboBox()
        for profile in self._load_profiles():
            self.profile_combo.addItem(profile["name"], profile)
        self.profile_combo.currentIndexChanged.connect(self._profile_changed)
        self.scenario_combo = QComboBox()
        self.scenario_combo.addItems(
            [
                "duplexer parfait",
                "notch trop bas",
                "notch trop haut",
                "isolation faible",
                "insertion loss trop elevee",
                "drift thermique",
                "interaction cavites",
                "faux notch",
                "notch trop etroit",
                "bon tuning progressif",
                "utilisateur mauvais sens",
                "notch profond mais decentre",
                "courbe bruitee",
            ]
        )
        self.scenario_combo.currentTextChanged.connect(self._set_simulation_scenario)
        self.auto_center_checkbox = QCheckBox("Auto-center / zoom notch")
        self.auto_center_checkbox.setChecked(False)
        self.stability_checkbox = QCheckBox("Mode stabilite")
        self.calibration_confirmed_checkbox = QCheckBox("Calibration confirmee")
        self.calibration_confirmed_checkbox.setChecked(False)
        self.cavity_spin = QSpinBox()
        self.cavity_spin.setRange(1, 6)
        self.validate_cavity_button = QPushButton("Valider cavite")
        self.validate_cavity_button.clicked.connect(self._validate_current_cavity)
        self.confirm_profile_button = QPushButton("Confirmer le modele duplexer selectionne")
        self.confirm_profile_button.clicked.connect(self._confirm_profile)
        self.add_profile_button = QPushButton("Ajouter un duplexer")
        self.add_profile_button.clicked.connect(self._add_duplexer_profile)
        self.unknown_profile_button = QPushButton("Je ne connais pas mon duplexer")
        self.unknown_profile_button.clicked.connect(self._suggest_unknown_duplexer)
        self.quick_cavities_spin = QSpinBox()
        self.quick_cavities_spin.setRange(1, 8)
        self.quick_cavities_spin.setValue(4)
        self.quick_band_combo = QComboBox()
        self.quick_band_combo.addItems(["UHF", "VHF"])
        self.quick_power_spin = QSpinBox()
        self.quick_power_spin.setRange(1, 1000)
        self.quick_power_spin.setValue(50)
        self.quick_connectors_input = QLineEdit("N")
        self.quick_size_input = QLineEdit("rack")
        self.quick_tx_input = QDoubleSpinBox()
        self.quick_tx_input.setDecimals(3)
        self.quick_tx_input.setRange(1, 6000)
        self.quick_tx_input.setValue(442.200)
        self.quick_tx_input.setMinimumWidth(130)
        self.quick_tx_input.setSuffix(" MHz")
        self.quick_rx_input = QDoubleSpinBox()
        self.quick_rx_input.setDecimals(3)
        self.quick_rx_input.setRange(1, 6000)
        self.quick_rx_input.setValue(447.200)
        self.quick_rx_input.setMinimumWidth(130)
        self.quick_rx_input.setSuffix(" MHz")
        self.quick_power_spin.setMinimumWidth(100)
        self.cavity_spin.setMinimumWidth(80)
        setup.addWidget(QLabel("Profil"), 0, 0)
        setup.addWidget(self.profile_combo, 0, 1)
        setup.addWidget(QLabel("Scenario simulation"), 0, 2)
        setup.addWidget(self.scenario_combo, 0, 3)
        setup.addWidget(self.auto_center_checkbox, 1, 0)
        setup.addWidget(self.stability_checkbox, 1, 1)
        setup.addWidget(self.calibration_confirmed_checkbox, 1, 2)
        setup.addWidget(QLabel("Cavite"), 1, 3)
        setup.addWidget(self.cavity_spin, 1, 4)
        setup.addWidget(self.validate_cavity_button, 1, 5)
        setup.addWidget(self.confirm_profile_button, 2, 0, 1, 2)
        setup.addWidget(self.add_profile_button, 2, 2, 1, 1)
        setup.addWidget(self.unknown_profile_button, 2, 3, 1, 2)
        setup.addWidget(QLabel("Cavites"), 3, 0)
        setup.addWidget(self.quick_cavities_spin, 3, 1)
        setup.addWidget(QLabel("Bande"), 3, 2)
        setup.addWidget(self.quick_band_combo, 3, 3)
        setup.addWidget(QLabel("Puissance W"), 3, 4)
        setup.addWidget(self.quick_power_spin, 3, 5, 1, 2)
        setup.addWidget(QLabel("Connecteurs"), 4, 0)
        setup.addWidget(self.quick_connectors_input, 4, 1)
        setup.addWidget(QLabel("Grandeur"), 4, 2)
        setup.addWidget(self.quick_size_input, 4, 3)
        setup.addWidget(QLabel("TX MHz"), 5, 0)
        setup.addWidget(self.quick_tx_input, 5, 1)
        setup.addWidget(QLabel("RX MHz"), 5, 2)
        setup.addWidget(self.quick_rx_input, 5, 3)
        self.profile_status_label = QLabel("Profil non confirme")
        self.profile_status_label.setWordWrap(True)
        setup.addWidget(self.profile_status_label, 6, 0, 1, 7)

        metrics_box = QGroupBox("Validation repeater")
        metrics = QGridLayout(metrics_box)
        self.validation_labels: dict[str, QLabel] = {}
        for row, key in enumerate(
            [
                "Isolation TX->RX",
                "Isolation RX->TX",
                "Insertion loss TX",
                "Insertion loss RX",
                "VSWR / Return loss",
                "Notch width / Q",
                "Drift thermique",
                "Interaction cavites",
                "Calibration",
                "Resultat final",
                "Couplage",
            ]
        ):
            title = QLabel(key)
            value = QLabel("--")
            value.setAlignment(Qt.AlignmentFlag.AlignCenter)
            value.setStyleSheet("font-size: 18px; font-weight: 700; padding: 8px; border-radius: 4px; background: #263544; color: white;")
            self.validation_labels[key] = value
            metrics.addWidget(title, row // 3, (row % 3) * 2)
            metrics.addWidget(value, row // 3, (row % 3) * 2 + 1)

        alerts_box = QGroupBox("Alertes intelligentes")
        alerts_layout = QVBoxLayout(alerts_box)
        self.alerts_label = QLabel("--")
        self.alerts_label.setWordWrap(True)
        self.alerts_label.setStyleSheet("font-size: 14px; color: #f8f9fa; background: #101820; padding: 10px; border-radius: 4px;")
        alerts_layout.addWidget(self.alerts_label)

        compare_box = QGroupBox("Avant / apres et rapport")
        compare = QGridLayout(compare_box)
        self.organization_input = QLineEdit("VE2MO RF Lab")
        self.technician_input = QLineEdit("")
        self.duplexer_name_input = QLineEdit("Duplexer UHF")
        self.capture_before_button = QPushButton("Capturer avant")
        self.capture_after_button = QPushButton("Capturer apres")
        self.export_report_button = QPushButton("Exporter rapport")
        self.capture_before_button.clicked.connect(self._capture_before_curve)
        self.capture_after_button.clicked.connect(self._capture_after_curve)
        self.export_report_button.clicked.connect(self._export_report)
        compare.addWidget(QLabel("Organisation"), 0, 0)
        compare.addWidget(self.organization_input, 0, 1)
        compare.addWidget(QLabel("Technicien"), 0, 2)
        compare.addWidget(self.technician_input, 0, 3)
        compare.addWidget(QLabel("Duplexer"), 1, 0)
        compare.addWidget(self.duplexer_name_input, 1, 1)
        compare.addWidget(self.capture_before_button, 1, 2)
        compare.addWidget(self.capture_after_button, 1, 3)
        compare.addWidget(self.export_report_button, 1, 4)

        layout.addWidget(setup_box)
        layout.addWidget(metrics_box)
        layout.addWidget(alerts_box)
        layout.addWidget(compare_box)
        layout.addStretch(1)
        return tab

    def _build_menu(self) -> None:
        mode_menu = self.menuBar().addMenu("Mode")
        self.mode_actions = QActionGroup(self)
        self.mode_actions.setExclusive(True)

        simulation_action = QAction("Simulation", self)
        simulation_action.setCheckable(True)
        simulation_action.setChecked(True)
        simulation_action.triggered.connect(lambda: self._select_mode("simulation"))

        real_action = QAction("NanoVNA reel", self)
        real_action.setCheckable(True)
        real_action.triggered.connect(lambda: self._select_mode("nanovna"))

        self.mode_actions.addAction(simulation_action)
        self.mode_actions.addAction(real_action)
        mode_menu.addAction(simulation_action)
        mode_menu.addAction(real_action)

    def _load_profiles(self) -> list[dict]:
        path = Path("profiles/duplexers.json")
        if not path.exists():
            return [{"name": "Profil defaut", "cavities": 4}]
        return json.loads(path.read_text(encoding="utf-8")).get("profiles", [])

    def _apply_if_bandwidth(self) -> None:
        hz = self.if_bandwidth_combo.currentData()
        if hz is None or self.mode != "nanovna" or not self.vna.info().connected:
            self.if_bandwidth_label.setText("")
            return
        try:
            self.if_bandwidth_label.setText(f"applique: {self.vna.set_if_bandwidth(hz)} Hz")
        except VNAError as exc:
            self.if_bandwidth_label.setText(f"erreur: {exc}")

    def _apply_span_mode(self) -> None:
        self.span_input.setValue(int(self.span_mode_combo.currentData()))

    def _ensure_profile_confirmed(self) -> bool:
        if self.profile_confirmed:
            return self._check_start_requirements()
        if self._show_profile_selection_dialog():
            self._confirm_profile()
        else:
            self.profile_status_label.setText("Profil non confirme. Tuning bloque jusqu'a confirmation du modele.")
            QMessageBox.warning(self, "Profil requis", "Le modele duplexer doit etre confirme avant le tuning.")
            return False
        return self._check_start_requirements()

    def _check_start_requirements(self) -> bool:
        missing = []
        if not self.check_ch0_ch1.isChecked():
            missing.append("confirmer CH0/CH1 branches selon la mesure")
        if not self.check_unused_50.isChecked():
            missing.append("terminer le port inutilise avec une charge 50 ohms")
        if missing:
            QMessageBox.warning(self, "Checklist branchement", "Avant tuning:\n- " + "\n- ".join(missing))
            return False
        return True

    def _show_profile_selection_dialog(self) -> bool:
        dialog = QDialog(self)
        dialog.setWindowTitle("Confirmer profil duplexer")
        layout = QVBoxLayout(dialog)
        layout.addWidget(QLabel("Choisir le modele duplexer avant le tuning."))

        combo = QComboBox()
        for index in range(self.profile_combo.count()):
            combo.addItem(self.profile_combo.itemText(index), self.profile_combo.itemData(index))
        combo.setCurrentIndex(self.profile_combo.currentIndex())
        summary = QLabel(profile_threshold_summary(combo.currentData() or {}))
        summary.setWordWrap(True)
        summary.setStyleSheet("padding: 10px; background: #101820; color: white; border-radius: 4px;")
        combo.currentIndexChanged.connect(lambda: summary.setText(profile_threshold_summary(combo.currentData() or {})))

        layout.addWidget(combo)
        layout.addWidget(summary)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Confirmer le modele duplexer selectionne")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Continuer sans confirmer")
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)

        accepted = dialog.exec() == QDialog.DialogCode.Accepted
        self.profile_combo.setCurrentIndex(combo.currentIndex())
        return accepted

    def _confirm_profile(self) -> None:
        profile = self.profile_combo.currentData() or {}
        self.profile_confirmed = True
        self.profile_status_label.setText("Profil confirme: " + profile_threshold_summary(profile))

    def _profile_changed(self) -> None:
        self.profile_confirmed = False
        profile = self.profile_combo.currentData() or {}
        self.profile_status_label.setText("Profil non confirme: " + profile_threshold_summary(profile))

    def _suggest_unknown_duplexer(self) -> None:
        data = UnknownDuplexerInput(
            cavities=self.quick_cavities_spin.value(),
            band=self.quick_band_combo.currentText(),
            power_watts=self.quick_power_spin.value(),
            connectors=self.quick_connectors_input.text(),
            size=self.quick_size_input.text(),
            tx_mhz=self.quick_tx_input.value(),
            rx_mhz=self.quick_rx_input.value(),
        )
        suggestion = suggest_unknown_profile(data)
        self.profile_status_label.setText(
            f"Suggestion automatique: {suggestion}. Profil generique utilise - les seuils peuvent etre imprecis."
        )

    def _add_duplexer_profile(self) -> None:
        dialog = ProfileEditorDialog(self)
        if dialog.exec() != QDialog.DialogCode.Accepted or not dialog.profile:
            return
        add_profile_to_file(dialog.profile)
        self._reload_profile_combo(dialog.profile["name"])
        self.profile_status_label.setText(f"Profil ajoute: {dialog.profile['name']}")

    def _reload_profile_combo(self, select_name: str | None = None) -> None:
        self.profile_combo.blockSignals(True)
        self.profile_combo.clear()
        selected_index = 0
        for index, profile in enumerate(self._load_profiles()):
            self.profile_combo.addItem(profile["name"], profile)
            if select_name and profile["name"] == select_name:
                selected_index = index
        self.profile_combo.setCurrentIndex(selected_index)
        self.profile_combo.blockSignals(False)
        self.profile_confirmed = False

    def _metric_box(self, title: str, value_widget: QLabel) -> QGroupBox:
        box = QGroupBox(title)
        layout = QVBoxLayout(box)
        value_widget.setAlignment(Qt.AlignmentFlag.AlignCenter)
        value_widget.setStyleSheet("font-size: 20px; font-weight: 700;")
        layout.addWidget(value_widget)
        return box

    def _apply_dark_plot_style(self) -> None:
        pg.setConfigOptions(antialias=True)
        self.plot.setBackground("#101820")
        palette = self.palette()
        palette.setColor(QPalette.ColorRole.Window, QColor("#f5f7f9"))
        self.setPalette(palette)

    def _select_mode(self, mode: str) -> None:
        if self.start_stop_button.isChecked():
            self.start_stop_button.setChecked(False)
            self._toggle_run(False)

        self.mode = mode
        if mode == "simulation":
            self.vna = SimulatedVNA()
            self.vna.scenario = self.scenario_combo.currentText()
            self.timer.setInterval(120)
            self.controls_box.setTitle("Simulation")
            self.start_stop_button.setText("Start simulation")
            self.message_label.setText("Pret pour la simulation")
            self.setWindowTitle("NanoVNA Duplexer Assistant - Simulation")
        else:
            self.vna = NanoVNADevice(configure_sweep=self.configure_sweep_checkbox.isChecked())
            self.timer.setInterval(850)
            self.controls_box.setTitle("NanoVNA reel")
            self.start_stop_button.setText("Start NanoVNA")
            self.message_label.setText("Pret pour detection NanoVNA USB - calibration preservee")
            self.setWindowTitle("NanoVNA Duplexer Assistant - NanoVNA USB")

        self.configure_sweep_checkbox.setVisible(mode == "nanovna")
        self._set_idle_status()
        self._refresh_connection_panel()

    def _toggle_run(self, checked: bool) -> None:
        if checked:
            if not self._ensure_profile_confirmed():
                self.start_stop_button.setChecked(False)
                return
            try:
                if self.mode == "nanovna":
                    self.vna.configure_sweep = self.configure_sweep_checkbox.isChecked()
                self.vna.start()
                self._apply_if_bandwidth()
                self.timer.start()
                self.start_stop_button.setText("Stop simulation" if self.mode == "simulation" else "Stop NanoVNA")
                self._refresh_connection_panel()
                self._update_sweep()
            except VNAError as exc:
                self.start_stop_button.setChecked(False)
                self.timer.stop()
                self._show_device_error(str(exc))
        else:
            self.timer.stop()
            self.vna.stop()
            self.start_stop_button.setText("Start simulation" if self.mode == "simulation" else "Start NanoVNA")
            self._set_idle_status()
            self.message_label.setText("Simulation arretee" if self.mode == "simulation" else "NanoVNA arrete")
            self._refresh_connection_panel()

    def _update_sweep(self) -> None:
        target_mhz = self.target_input.value()
        # Le simulateur place son notch au centre du sweep: en simulation on reste centre sur la cible.
        center_mhz = self.center_input.value() if self.mode == "nanovna" else target_mhz
        span_khz = self.span_input.value()
        if self.mode == "nanovna":
            self.vna.configure_sweep = self.configure_sweep_checkbox.isChecked()

        try:
            frequencies_mhz, s21_db = self.vna.sweep_s21(center_mhz, span_khz, self.points_input.value())
        except VNAError as exc:
            if self.mode == "nanovna":
                self._show_transient_device_error(str(exc))
                self._refresh_connection_panel()
            else:
                self.timer.stop()
                self.vna.stop()
                self.start_stop_button.setChecked(False)
                self.start_stop_button.setText("Start simulation")
                self._show_device_error(str(exc))
            self._refresh_connection_panel()
            return

        valid = np.isfinite(frequencies_mhz) & np.isfinite(s21_db)
        frequencies_mhz = frequencies_mhz[valid]
        s21_db = s21_db[valid]
        if hasattr(self, "reference_enabled_checkbox") and self.reference_enabled_checkbox.isChecked():
            s21_db, reference_warnings = self.software_reference.apply(frequencies_mhz, s21_db)
        else:
            reference_warnings = self.software_reference.validate_sweep(frequencies_mhz)
        if frequencies_mhz.size < 2:
            self._show_transient_device_error("Sweep sans points affichables.")
            self._refresh_connection_panel()
            return
        self.last_frequencies_mhz = frequencies_mhz
        self.last_s21_db = s21_db

        notch = detect_deepest_notch(frequencies_mhz, s21_db)
        notches = detect_local_notches(frequencies_mhz, s21_db)
        result = evaluate_notch(target_mhz, notch.frequency_mhz)
        self._update_rf_validation(frequencies_mhz, s21_db)
        self._update_ai_assistant(frequencies_mhz, s21_db)

        self.s21_curve.setData(frequencies_mhz, s21_db)
        self.target_line.setValue(target_mhz)
        self.notch_line.setValue(notch.frequency_mhz)
        self._update_secondary_notch_lines(notches[1:])

        if self.mode == "nanovna" and not self.configure_sweep_checkbox.isChecked():
            self.plot.setXRange(float(frequencies_mhz[0]), float(frequencies_mhz[-1]), padding=0.0)
        else:
            half_span_mhz = span_khz / 2000.0
            self.plot.setXRange(center_mhz - half_span_mhz, center_mhz + half_span_mhz, padding=0.0)
        if self.auto_center_checkbox.isChecked():
            self.plot.setXRange(notch.frequency_mhz - 0.125, notch.frequency_mhz + 0.125, padding=0.0)

        self.notch_freq_label.setText(f"{notch.frequency_mhz:.6f} MHz")
        self.depth_label.setText(f"{notch.depth_db:.1f} dB")
        self.offset_label.setText(f"{result.offset_khz:+.1f} kHz")
        self.other_notches_label.setText(self._format_other_notches(notches, notch.index))
        self.status_label.setText(result.status)
        self.status_label.setStyleSheet(
            "font-weight: 700; padding: 8px; border-radius: 4px;"
            f" background: {result.color}; color: white;"
        )
        self.message_label.setText(result.message)
        if reference_warnings and self.software_reference.state.active:
            self.message_label.setText(result.message + " | " + " / ".join(reference_warnings))
        self.last_error_message = ""
        self._refresh_connection_panel()
        self._refresh_calibration_ui()

    def _update_rf_validation(self, frequencies_mhz: np.ndarray, s21_db: np.ndarray) -> None:
        thresholds = thresholds_from_profile(self.profile_combo.currentData())
        notch_analysis = analyze_notch(frequencies_mhz, s21_db, thresholds)

        isolation = estimate_isolation_from_notch(notch_analysis.depth_db)
        if getattr(self.vna, "scenario", "") == "isolation faible":
            isolation = min(isolation, 48.0)
        insertion_tx = max(0.0, -float(np.nanmax(s21_db)))
        if getattr(self.vna, "scenario", "") == "insertion loss trop elevee":
            insertion_tx = max(insertion_tx, 3.2)
        insertion_rx = max(0.0, insertion_tx + (0.4 if getattr(self.vna, "scenario", "") == "insertion loss trop elevee" else 0.1))

        if self.stability_checkbox.isChecked():
            if self.stability_started_at is None:
                self.stability_started_at = time.monotonic()
                self.drift_tracker.reset()
            drift = self.drift_tracker.add_sample(time.monotonic() - self.stability_started_at, notch_analysis.frequency_mhz)
        else:
            self.stability_started_at = None
            drift = self.drift_tracker.result()

        interaction_ok = True
        interaction_alerts = []
        if self.cavity_memory.results:
            for existing in self.cavity_memory.results.values():
                if abs((notch_analysis.frequency_mhz - existing.notch_mhz) * 1000.0) > 2.0:
                    interaction_ok = False
                    interaction_alerts.append(f"revalider cavite {existing.cavity}")

        final = final_validation(
            notch_tx=notch_analysis,
            notch_rx=notch_analysis,
            isolation_tx_rx_db=isolation,
            isolation_rx_tx_db=max(0.0, isolation - 2.0),
            insertion_loss_tx_db=insertion_tx,
            insertion_loss_rx_db=insertion_rx,
            interaction_ok=interaction_ok,
            drift=drift,
            calibration_confirmed=self.software_reference.state.active,
            thresholds=thresholds,
        )
        self.last_validation = final
        coupling = analyze_coupling(notch_analysis, isolation, insertion_tx)
        profile_assessment = assess_profile_match(
            self.profile_combo.currentData() or {},
            isolation_db=isolation,
            insertion_loss_db=insertion_tx,
            notch_width_khz=notch_analysis.width_khz,
            cavity_count_observed=len(self.cavity_memory.results) or None,
            tx_rx_separation_mhz=abs(self.quick_rx_input.value() - self.quick_tx_input.value()),
        )

        self._set_validation_card("Isolation TX->RX", final.isolation_tx_rx.status, f"{final.isolation_tx_rx.value:.1f} dB\n{final.isolation_tx_rx.message}")
        self._set_validation_card("Isolation RX->TX", final.isolation_rx_tx.status, f"{final.isolation_rx_tx.value:.1f} dB\n{final.isolation_rx_tx.message}")
        self._set_validation_card("Insertion loss TX", final.insertion_loss_tx.status, f"{final.insertion_loss_tx.value:.2f} dB\n{final.insertion_loss_tx.message}")
        self._set_validation_card("Insertion loss RX", final.insertion_loss_rx.status, f"{final.insertion_loss_rx.value:.2f} dB\n{final.insertion_loss_rx.message}")
        self._set_validation_card("VSWR / Return loss", "NON MESURE", "non mesure\n(S11 pas encore disponible)")
        self._set_validation_card("Notch width / Q", "VERT" if not notch_analysis.alerts else "JAUNE", f"{notch_analysis.width_khz:.1f} kHz / Q {notch_analysis.q_factor:.0f}")
        self._set_validation_card("Drift thermique", "VERT" if drift.status == "stable" else "JAUNE" if drift.status == "a surveiller" else "ROUGE", f"{drift.total_khz:.2f} kHz\n{drift.per_minute_khz:.2f} kHz/min")
        self._set_validation_card("Interaction cavites", "VERT" if interaction_ok else "JAUNE", "OK" if interaction_ok else ", ".join(interaction_alerts))
        start_hz, stop_hz, points = self._current_sweep_signature()
        cal_warnings = self.software_reference.validate_sweep(frequencies_mhz)
        calibration_ok = self.software_reference.state.active and not cal_warnings
        self._set_validation_card("Calibration", "VERT" if calibration_ok else "JAUNE", "reference active" if calibration_ok else " / ".join(cal_warnings))
        final_color = "VERT" if final.readiness_level == "Production Grade" else "JAUNE" if final.readiness_level == "Field Acceptable" else "ORANGE" if final.readiness_level == "Emergency / Temporary" else "ROUGE"
        self._set_validation_card(
            "Resultat final",
            final_color,
            f"{final.readiness_level} / {final.readiness_score}/100\n{readiness_message(final.readiness_level)}",
        )
        coupling_status = "VERT" if coupling.coupling_state == "equilibre" else "JAUNE" if coupling.coupling_balance_score >= 55 else "ROUGE"
        self._set_validation_card(
            "Couplage",
            coupling_status,
            f"{coupling.coupling_state} / {coupling.coupling_balance_score}/100\n{coupling.suggestion}",
        )

        alerts = final.alerts
        coupling_text = f"[CONSEIL] {coupling.diagnostic}: {coupling.explanation}"
        profile_lines = [f"[ATTENTION] {warning}" for warning in profile_assessment.warnings]
        profile_lines.extend(f"[INFO] {suggestion}" for suggestion in profile_assessment.suggestions)
        noise_lines = []
        if float(np.nanmin(s21_db)) <= -70.0:
            noise_lines.append("[ATTENTION] Mesure proche du plancher de bruit NanoVNA sous -70 dB; confirmer avec span plus fin ou moyenne.")
        if not alerts:
            self.alerts_label.setText("\n".join([coupling_text, *profile_lines, *noise_lines]))
        else:
            extra = [f"[warning] {warning}" for warning in cal_warnings]
            self.alerts_label.setText(
                "\n".join([*(f"[{alert.level}] {alert.message}" for alert in alerts[:8]), coupling_text, *profile_lines, *noise_lines, *extra])
            )

        if self.auto_center_checkbox.isChecked():
            span_mhz = max(notch_analysis.width_khz / 1000.0 * 8.0, 0.05)
            self.plot.setXRange(notch_analysis.frequency_mhz - span_mhz / 2.0, notch_analysis.frequency_mhz + span_mhz / 2.0, padding=0.0)

    def _update_ai_assistant(self, frequencies_mhz: np.ndarray, s21_db: np.ndarray) -> None:
        if not hasattr(self, "ai_panel"):
            return
        insertion_loss = max(0.0, -float(np.nanmax(s21_db)))
        if getattr(self.vna, "scenario", "") == "insertion loss trop elevee":
            insertion_loss = max(insertion_loss, 3.2)
        interaction_ok = True
        if self.cavity_memory.results:
            notch = detect_deepest_notch(frequencies_mhz, s21_db)
            interaction_ok = all(abs((notch.frequency_mhz - item.notch_mhz) * 1000.0) <= 2.0 for item in self.cavity_memory.results.values())
        advice = self.ai_assistant.analyze(
            frequencies_mhz=frequencies_mhz,
            s21_db=s21_db,
            target_mhz=self.target_input.value(),
            insertion_loss_db=insertion_loss,
            calibration_confirmed=self.software_reference.state.active,
            interaction_ok=interaction_ok,
        )
        self.ai_panel.update_advice(advice)

    def _set_validation_card(self, key: str, status: str, text: str) -> None:
        label = self.validation_labels[key]
        colors = {"VERT": "#1f9d55", "JAUNE": "#d99000", "ORANGE": "#f08c00", "ROUGE": "#c92a2a"}
        label.setText(text)
        label.setStyleSheet(
            "font-size: 18px; font-weight: 700; padding: 8px; border-radius: 4px;"
            f" background: {colors.get(status, '#263544')}; color: white;"
        )

    def _set_simulation_scenario(self, scenario: str) -> None:
        if isinstance(self.vna, SimulatedVNA):
            self.vna.scenario = scenario

    def _capture_reference(self) -> None:
        try:
            frequencies_mhz, s21_db = self.vna.sweep_s21(
                self.center_input.value(), self.span_input.value(), self.points_input.value()
            )
            valid = np.isfinite(frequencies_mhz) & np.isfinite(s21_db)
            frequencies_mhz = frequencies_mhz[valid]
            s21_db = s21_db[valid]
            start_hz = int(float(frequencies_mhz[0]) * 1_000_000)
            stop_hz = int(float(frequencies_mhz[-1]) * 1_000_000)
            self.software_reference.capture(
                frequencies_mhz,
                s21_db,
                start_hz,
                stop_hz,
                int(frequencies_mhz.size),
                notes=self.calibration_notes_input.text(),
            )
            self.calibration_manager.state.active = True
            self.calibration_warning_label.setText("Reference S21 capturee avec succes")
        except Exception as exc:
            self.calibration_manager.state.active = False
            self.calibration_warning_label.setText(f"Erreur capture reference: {exc}")
        self._sync_calibration_confirmed()
        self._refresh_calibration_ui()

    def _refresh_calibration_mode_ui(self) -> None:
        if not hasattr(self, "calibration_mode_selector"):
            return
        native = self.calibration_mode_selector.currentData() == "native"
        for widget in (
            self.measure_calibration_button,
            self.save_calibration_button,
            self.load_calibration_button,
            self.clear_reference_button,
        ):
            widget.setVisible(not native)
        for widget in (
            self.detect_native_calibration_button,
            self.native_open_button,
            self.native_short_button,
            self.native_load_button,
            self.native_through_button,
            self.native_apply_button,
        ):
            widget.setVisible(native)
        if native:
            self.calibration_status_label.setText("NATIVE EXPERIMENTALE")
            self.calibration_instruction.setText(
                "Mode experimental: le logiciel tente de piloter la calibration interne du NanoVNA. "
                "Si le firmware ne supporte pas ces commandes, utilisez Reference logicielle S21."
            )
        else:
            self.calibration_instruction.setText(
                "Branchez le cable/adaptateurs de reference entre CH0 et CH1, puis cliquez Capture Reference. "
                "Toutes les mesures S21 suivantes seront corrigees par S21 mesure - S21 reference."
            )
            self._refresh_calibration_ui()

    def _detect_native_calibration(self) -> None:
        if not isinstance(self.vna, NanoVNADevice):
            self.calibration_warning_label.setText("Mode simulation: calibration native non requise. Utiliser Reference logicielle S21.")
            return
        try:
            supported, message = self.vna.native_calibration_supported()
        except Exception:
            supported = False
            message = "Calibration native non supportee par ce NanoVNA/firmware. Utiliser Reference logicielle S21."
        if not supported:
            message = "Calibration native non supportee par ce NanoVNA/firmware. Utiliser Reference logicielle S21."
        self.calibration_warning_label.setText(message)
        self._refresh_device_calibration_state()

    def _native_capture(self, action: str) -> None:
        if not isinstance(self.vna, NanoVNADevice):
            self.calibration_warning_label.setText("Mode simulation: utilisez Reference logicielle S21.")
            return
        try:
            supported, _ = self.vna.native_calibration_supported()
            if not supported:
                self.calibration_warning_label.setText("Calibration native non supportee par ce NanoVNA/firmware. Utiliser Reference logicielle S21.")
                return
            if action == "open":
                self.vna.capture_open()
            elif action == "short":
                self.vna.capture_short()
            elif action == "load":
                self.vna.capture_load()
            elif action == "through":
                self.vna.capture_through()
            elif action == "apply":
                self.vna.apply_calibration()
            self.calibration_warning_label.setText(f"Commande native {action.upper()} envoyee avec succes.")
        except Exception:
            self.calibration_warning_label.setText("Calibration native non supportee par ce NanoVNA/firmware. Utiliser Reference logicielle S21.")
        self._refresh_device_calibration_state()

    def _save_calibration(self) -> None:
        path = Path("calibrations") / "latest-reference.json"
        self.software_reference.save(path)
        self.calibration_warning_label.setText(f"Reference sauvegardee: {path}")

    def _load_calibration(self) -> None:
        path = Path("calibrations") / "latest-reference.json"
        if path.exists():
            self.software_reference.load(path)
            self.calibration_manager.state.active = self.software_reference.state.active
            self._sync_calibration_confirmed()
            self._refresh_calibration_ui()
        else:
            self.calibration_warning_label.setText("Aucune reference sauvegardee trouvee.")

    def _clear_reference(self) -> None:
        self.software_reference.clear()
        self.calibration_manager.state.active = False
        self._sync_calibration_confirmed()
        self._refresh_calibration_ui()

    def _refresh_calibration_ui(self) -> None:
        if not hasattr(self, "calibration_status_label"):
            return
        if hasattr(self, "calibration_mode_selector") and self.calibration_mode_selector.currentData() == "native":
            self._refresh_device_calibration_state()
            return
        state = self.software_reference.state
        status = "REFERENCE ACTIVE" if state.active else "REFERENCE NON CAPTUREE"
        self.calibration_status_label.setText(status)
        color = "#1f9d55" if state.active else "#c92a2a"
        self.calibration_status_label.setStyleSheet(
            "font-size: 24px; font-weight: 800; padding: 14px; border-radius: 6px;"
            f" background: {color}; color: white;"
        )
        self.calibration_step_state_label.setText("fait" if state.active else "non fait")
        warnings = []
        if self.last_frequencies_mhz is not None:
            warnings = self.software_reference.validate_sweep(self.last_frequencies_mhz)
        self.calibration_warning_label.setText("\n".join(warnings) if warnings else "OK")
        self._refresh_device_calibration_state()

    def _sync_calibration_confirmed(self) -> None:
        active = self.software_reference.state.active
        self.calibration_confirmed_checkbox.setChecked(active)

    def _current_sweep_signature(self) -> tuple[int, int, int]:
        last_sweep = getattr(self.vna, "last_sweep", None)
        if last_sweep and last_sweep.points:
            return last_sweep.start_hz, last_sweep.stop_hz, last_sweep.points
        center_hz = round(self.center_input.value() * 1_000_000)
        half_span_hz = round(self.span_input.value() * 1000 / 2)
        return center_hz - half_span_hz, center_hz + half_span_hz, self.points_input.value()

    def _refresh_device_calibration_state(self) -> None:
        if not hasattr(self, "device_cal_active_label"):
            return
        state = getattr(getattr(self.vna, "calibration_protocol", None), "state", None)
        ref = self.software_reference.state
        self.device_cal_active_label.setText("oui" if ref.active else "non")
        self.device_cal_slot_label.setText(ref.captured_at or "--")
        self.device_cal_range_label.setText(f"{ref.start_hz} - {ref.stop_hz} Hz" if ref.active else "--")
        self.device_cal_points_label.setText(str(ref.points) if ref.active else "--")
        self.reference_loss_label.setText(f"{ref.cable_loss_db:.2f} dB" if ref.active else "--")
        lines = [
            f"Reference active: {ref.active}",
            f"System offset: {ref.system_offset_db:.2f} dB",
            f"Adapter response span: {ref.adapter_response_db:.2f} dB",
            f"Notes: {ref.notes}",
        ]
        self.calibration_debug_console.setPlainText("\n".join(lines))

    def _validate_current_cavity(self) -> None:
        if self.last_frequencies_mhz is None or self.last_s21_db is None:
            self.alerts_label.setText("[warning] Aucun sweep disponible pour valider la cavite.")
            return
        notch = detect_deepest_notch(self.last_frequencies_mhz, self.last_s21_db)
        result = self.cavity_memory.validate(self.cavity_spin.value(), notch)
        if result.alerts:
            self.alerts_label.setText("\n".join(f"[{alert.level}] {alert.message}" for alert in result.alerts))
        else:
            self.alerts_label.setText(f"Cavite {self.cavity_spin.value()} memorisee a {notch.frequency_mhz:.6f} MHz.")

    def _capture_before_curve(self) -> None:
        if self.last_frequencies_mhz is not None and self.last_s21_db is not None:
            self.before_curve = (self.last_frequencies_mhz.copy(), self.last_s21_db.copy())
            self.before_curve_item.setData(*self.before_curve)

    def _capture_after_curve(self) -> None:
        if self.last_frequencies_mhz is not None and self.last_s21_db is not None:
            self.after_curve = (self.last_frequencies_mhz.copy(), self.last_s21_db.copy())
            self.after_curve_item.setData(*self.after_curve)

    def _export_report(self) -> None:
        if self.last_validation is None:
            self.alerts_label.setText("[warning] Aucun resultat de validation a exporter.")
            return
        reports_dir = Path("reports")
        timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        profile_name = self.profile_combo.currentText()
        payload = build_report_payload(
            organization=self.organization_input.text(),
            technician=self.technician_input.text(),
            duplexer_name=self.duplexer_name_input.text(),
            profile_name=profile_name,
            rx_mhz=self.quick_rx_input.value(),
            tx_mhz=self.quick_tx_input.value(),
            final_status=self.last_validation.final_status,
            validation=self.last_validation,
            cavity_results=list(self.cavity_memory.results.values()),
            alerts=self.last_validation.alerts,
            calibration=self.software_reference.state,
            before_after=self._before_after_summary(),
        )
        base = reports_dir / f"duplexer-report-{timestamp}"
        export_json(payload, base.with_suffix(".json"))
        export_csv(payload, base.with_suffix(".csv"))
        export_text_pdf(payload, base.with_suffix(".pdf"))
        self.plot.grab().save(str(base.with_suffix(".png")))
        self.alerts_label.setText(f"Rapport exporte: {base}.json / .csv / .png / .pdf")

    def _before_after_summary(self) -> dict:
        if self.before_curve is None or self.after_curve is None:
            return {}
        before_f, before_s = self.before_curve
        after_f, after_s = self.after_curve
        before_notch = detect_deepest_notch(before_f, before_s)
        after_notch = detect_deepest_notch(after_f, after_s)
        before_loss = max(0.0, -float(np.nanmax(before_s)))
        after_loss = max(0.0, -float(np.nanmax(after_s)))
        before_iso = abs(before_notch.depth_db)
        after_iso = abs(after_notch.depth_db)
        return {
            "notch_depth_db": {"before": before_notch.depth_db, "after": after_notch.depth_db, "delta": after_notch.depth_db - before_notch.depth_db},
            "insertion_loss_db": {"before": before_loss, "after": after_loss, "delta": after_loss - before_loss},
            "isolation_db": {"before": before_iso, "after": after_iso, "delta": after_iso - before_iso},
        }

    def _update_secondary_notch_lines(self, notches: list) -> None:
        while len(self.secondary_notch_lines) < len(notches):
            line = pg.InfiniteLine(angle=90, pen=pg.mkPen("#b197fc", width=1.0, style=Qt.PenStyle.DotLine))
            self.secondary_notch_lines.append(line)
            self.plot.addItem(line)

        for line, notch in zip(self.secondary_notch_lines, notches):
            line.setValue(notch.frequency_mhz)
            line.setVisible(True)

        for line in self.secondary_notch_lines[len(notches) :]:
            line.setVisible(False)

    def _format_other_notches(self, notches: list, primary_index: int) -> str:
        others = [notch for notch in notches if notch.index != primary_index][:3]
        if not others:
            return "aucun"
        return " | ".join(f"{notch.frequency_mhz:.3f} MHz / {notch.depth_db:.1f} dB" for notch in others)

    def _set_idle_status(self) -> None:
        self.status_label.setText("ARRET")
        self.status_label.setStyleSheet(
            "font-weight: 700; padding: 8px; border-radius: 4px; background: #555; color: white;"
        )

    def _show_device_error(self, message: str) -> None:
        self.status_label.setText("ERREUR")
        self.status_label.setStyleSheet(
            "font-weight: 700; padding: 8px; border-radius: 4px; background: #c92a2a; color: white;"
        )
        self.message_label.setText(message)

    def _show_transient_device_error(self, message: str) -> None:
        self.last_error_message = message
        self.status_label.setText("ATTENTE")
        self.status_label.setStyleSheet(
            "font-weight: 700; padding: 8px; border-radius: 4px; background: #d99000; color: white;"
        )
        self.message_label.setText(f"Lecture NanoVNA en attente: {message}")

    def _refresh_connection_panel(self) -> None:
        info = self.vna.info()
        self.mode_label.setText(info.mode)
        self.firmware_label.setText(info.firmware)
        self.port_label.setText(info.port)
        self.connection_state_label.setText("Connecte" if info.connected else "Deconnecte")

        last_sweep = getattr(self.vna, "last_sweep", None)
        if last_sweep and last_sweep.points:
            start_mhz = last_sweep.start_hz / 1_000_000.0
            stop_mhz = last_sweep.stop_hz / 1_000_000.0
            self.sweep_range_label.setText(f"{start_mhz:.6f} - {stop_mhz:.6f} MHz, {last_sweep.points} pts")
        else:
            self.sweep_range_label.setText("--")
