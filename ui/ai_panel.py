from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from rf.ai_tuning_assistant import AIAdvice, AITuningAssistant


class AIPanel(QWidget):
    def __init__(self, assistant: AITuningAssistant) -> None:
        super().__init__()
        self.assistant = assistant
        self.last_advice: AIAdvice | None = None
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(12)

        summary = QGroupBox("Assistant IA")
        grid = QGridLayout(summary)
        self.diagnostic_label = self._big_label("--")
        self.score_label = self._big_label("--")
        self.trend_label = self._big_label("--")
        self.recommendation_label = self._big_label("--")
        grid.addWidget(QLabel("Diagnostic principal"), 0, 0)
        grid.addWidget(self.diagnostic_label, 0, 1)
        grid.addWidget(QLabel("Score qualite"), 0, 2)
        grid.addWidget(self.score_label, 0, 3)
        grid.addWidget(QLabel("Tendance"), 1, 0)
        grid.addWidget(self.trend_label, 1, 1)
        grid.addWidget(QLabel("Recommandation"), 1, 2)
        grid.addWidget(self.recommendation_label, 1, 3)

        explain_box = QGroupBox("Explication")
        explain_layout = QVBoxLayout(explain_box)
        self.explanation_label = QLabel("--")
        self.explanation_label.setWordWrap(True)
        self.explanation_label.setStyleSheet("font-size: 17px; color: white; background: #101820; padding: 12px; border-radius: 4px;")
        explain_layout.addWidget(self.explanation_label)

        alerts_box = QGroupBox("Alertes IA")
        alerts_layout = QVBoxLayout(alerts_box)
        self.alerts_label = QLabel("--")
        self.alerts_label.setWordWrap(True)
        self.alerts_label.setStyleSheet("font-size: 14px; color: white; background: #101820; padding: 10px; border-radius: 4px;")
        alerts_layout.addWidget(self.alerts_label)

        history_box = QGroupBox("Historique des conseils")
        history_layout = QVBoxLayout(history_box)
        self.history_label = QLabel("--")
        self.history_label.setWordWrap(True)
        self.history_label.setStyleSheet("font-size: 13px;")
        history_layout.addWidget(self.history_label)

        feedback_box = QGroupBox("Feedback technicien")
        feedback_layout = QHBoxLayout(feedback_box)
        self.feedback_note = QLineEdit("")
        self.feedback_note.setPlaceholderText("Notes technicien")
        good_button = QPushButton("Ce conseil etait bon")
        bad_button = QPushButton("Ce conseil etait mauvais")
        good_button.clicked.connect(lambda: self._record_feedback(True))
        bad_button.clicked.connect(lambda: self._record_feedback(False))
        feedback_layout.addWidget(self.feedback_note)
        feedback_layout.addWidget(good_button)
        feedback_layout.addWidget(bad_button)

        layout.addWidget(summary)
        layout.addWidget(explain_box)
        layout.addWidget(alerts_box)
        layout.addWidget(history_box)
        layout.addWidget(feedback_box)
        layout.addStretch(1)

    def update_advice(self, advice: AIAdvice) -> None:
        self.last_advice = advice
        self.diagnostic_label.setText(advice.diagnostic)
        self.score_label.setText(f"{advice.score.global_score}/100\nCavite {advice.score.cavity_score} | Duplexer {advice.score.duplexer_score}")
        self.trend_label.setText(f"{advice.trend.direction}\n{advice.trend.notch_shift_khz_per_sweep:+.1f} kHz/sweep")
        self.recommendation_label.setText(advice.recommendation)
        self.explanation_label.setText(advice.explanation)
        self.alerts_label.setText("\n".join(f"[{alert.level}] {alert.message}" for alert in advice.alerts) or "Aucune alerte IA active.")
        self.history_label.setText("\n".join(f"- {item.recommendation} ({item.score.global_score}/100)" for item in self.assistant.history[-8:]))
        self._style_score(advice.score.global_score)

    def _record_feedback(self, good: bool) -> None:
        self.assistant.record_feedback(good, self.feedback_note.text())
        self.feedback_note.clear()

    def _big_label(self, text: str) -> QLabel:
        label = QLabel(text)
        label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        label.setStyleSheet("font-size: 20px; font-weight: 800; padding: 10px; border-radius: 5px; background: #263544; color: white;")
        return label

    def _style_score(self, score: int) -> None:
        color = "#1f9d55" if score >= 80 else "#d99000" if score >= 55 else "#c92a2a"
        self.score_label.setStyleSheet(
            "font-size: 20px; font-weight: 800; padding: 10px; border-radius: 5px;"
            f" background: {color}; color: white;"
        )

