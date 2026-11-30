from __future__ import annotations

import json
from pathlib import Path

from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QLineEdit,
    QMessageBox,
    QSpinBox,
    QVBoxLayout,
)


class ProfileEditorDialog(QDialog):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Ajouter un profil duplexer")
        self.setMinimumWidth(520)
        self.profile: dict | None = None
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        form = QFormLayout()

        self.name_input = QLineEdit()
        self.cavities_input = QSpinBox()
        self.cavities_input.setRange(1, 12)
        self.cavities_input.setValue(4)
        self.type_input = QComboBox()
        self.type_input.addItems(["pass-notch", "pass-reject", "band-pass/band-reject", "compact/mobile", "custom"])
        self.notch_input = QDoubleSpinBox()
        self.notch_input.setRange(10, 120)
        self.notch_input.setValue(65)
        self.notch_input.setSuffix(" dB")
        self.isolation_input = QDoubleSpinBox()
        self.isolation_input.setRange(10, 120)
        self.isolation_input.setValue(75)
        self.isolation_input.setSuffix(" dB")
        self.loss_input = QDoubleSpinBox()
        self.loss_input.setRange(0.1, 10.0)
        self.loss_input.setValue(2.0)
        self.loss_input.setSingleStep(0.1)
        self.loss_input.setSuffix(" dB")
        self.tolerance_input = QDoubleSpinBox()
        self.tolerance_input.setRange(0.1, 25.0)
        self.tolerance_input.setValue(2.0)
        self.tolerance_input.setSuffix(" kHz")
        self.order_input = QLineEdit("cavite 1, cavite 2, cavite 3, cavite 4")

        form.addRow("Nom modele", self.name_input)
        form.addRow("Nombre cavites", self.cavities_input)
        form.addRow("Type", self.type_input)
        form.addRow("Seuil notch", self.notch_input)
        form.addRow("Seuil isolation", self.isolation_input)
        form.addRow("Insertion loss max", self.loss_input)
        form.addRow("Tolerance frequence", self.tolerance_input)
        form.addRow("Ordre tuning", self.order_input)
        layout.addLayout(form)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Save).setText("Ajouter le profil")
        buttons.accepted.connect(self._accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _accept(self) -> None:
        name = self.name_input.text().strip()
        if not name:
            QMessageBox.warning(self, "Profil invalide", "Le nom du duplexer est obligatoire.")
            return
        self.profile = {
            "name": name,
            "cavities": self.cavities_input.value(),
            "type": self.type_input.currentText(),
            "notch_threshold_db": self.notch_input.value(),
            "isolation_threshold_db": self.isolation_input.value(),
            "insertion_loss_threshold_db": self.loss_input.value(),
            "frequency_tolerance_khz": self.tolerance_input.value(),
            "recommended_tuning_order": [
                item.strip() for item in self.order_input.text().split(",") if item.strip()
            ],
        }
        self.accept()


def add_profile_to_file(profile: dict, path: Path = Path("profiles/duplexers.json")) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    data = {"profiles": []}
    if path.exists():
        data = json.loads(path.read_text(encoding="utf-8"))
    profiles = data.setdefault("profiles", [])
    profiles.append(profile)
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")
