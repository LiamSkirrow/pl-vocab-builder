"""Minimal Polish vocabulary lookup and Anki CSV exporter."""
from __future__ import annotations

import csv
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QApplication, QComboBox, QFileDialog, QFormLayout, QGroupBox, QHBoxLayout,
    QLabel, QLineEdit, QListView, QListWidget, QMainWindow, QMessageBox, QPushButton,
    QVBoxLayout, QWidget,
)

from lookup import Result, lookup

STYLE = """
QMainWindow, QWidget#root { background: #171b22; color: #e7edf5; }
QWidget#searchCard, QGroupBox#reviewCard, QGroupBox#exportCard {
    background: #222832; border: 1px solid #394250; border-radius: 12px;
}
QGroupBox#reviewCard, QGroupBox#exportCard {
    font-size: 15px; font-weight: 600; padding: 20px 18px 14px 18px;
    margin-top: 10px;
}
QGroupBox#reviewCard::title, QGroupBox#exportCard::title {
    subcontrol-origin: margin; left: 18px; padding: 0 6px;
    color: #e7edf5; background: #222832;
}
QLabel { color: #dce4ee; }
QLabel#title { color: #f4f7fb; font-size: 24px; font-weight: 700; }
QLabel#subtitle, QLabel#hint, QLabel#status { color: #a8b5c5; }
QLabel#fieldCaption, QLabel#sectionCaption {
    color: #b9c7d7; font-size: 12px; font-weight: 600;
}
QLineEdit, QComboBox, QListWidget {
    background: #2b3441; border: 1px solid #536175; border-radius: 7px;
    padding: 7px 9px; color: #f2f6fb;
    selection-background-color: #3d6eab; selection-color: #ffffff;
}
QLineEdit::placeholder { color: #a2afbf; }
QLineEdit:focus, QComboBox:focus, QListWidget:focus { border: 1px solid #75a9ed; }
QLineEdit, QComboBox { min-height: 22px; }
QComboBox::drop-down { border: 0; width: 26px; }
QComboBox QAbstractItemView {
    background: #2b3441; color: #f2f6fb; border: 1px solid #617089;
    outline: 0; selection-background-color: #3d6eab; selection-color: #ffffff;
}
QComboBox QAbstractItemView::item { min-height: 28px; padding: 4px 8px; }
QComboBox QAbstractItemView::item:selected { background: #3d6eab; color: #ffffff; }
QListWidget { padding: 5px; }
QListWidget::item { padding: 8px; border-radius: 5px; }
QListWidget::item:selected { background: #3d6eab; color: #ffffff; }
QPushButton {
    background: #2b3441; color: #d5e9ff; border: 1px solid #6285ab;
    border-radius: 7px; padding: 8px 14px; font-weight: 600; min-height: 22px;
}
QPushButton:hover { background: #354457; }
QPushButton:disabled { color: #8290a2; background: #28303a; border-color: #475363; }
QPushButton#primaryButton { background: #3f79b8; color: #ffffff; border-color: #3f79b8; }
QPushButton#primaryButton:hover { background: #4d8aca; }
"""

FIELDS = ["language", "type", "word", "meaning", "aspect", "partner", "gender", "I", "they", "past_m", "imperative", "genitive_sg", "nominative_pl", "source"]


class Signals(QObject):
    finished = Signal(object, object)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Anki Vocab Builder")
        self.resize(840, 900)
        self.setMinimumSize(720, 760)
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.signals = Signals()
        self.signals.finished.connect(self.lookup_finished)
        self.results: list[Result] = []
        self.queue: list[dict[str, str]] = []
        self.current: Result | None = None

        root = QWidget()
        root.setObjectName("root")
        self.setCentralWidget(root)
        layout = QVBoxLayout(root)
        layout.setContentsMargins(26, 22, 26, 22)
        layout.setSpacing(14)

        title = QLabel("Build vocabulary cards")
        title.setObjectName("title")
        layout.addWidget(title)
        subtitle = QLabel("Look up a word, review its forms, then add it to your Anki export.")
        subtitle.setObjectName("subtitle")
        layout.addWidget(subtitle)

        search_card = QWidget()
        search_card.setObjectName("searchCard")
        search_layout = QVBoxLayout(search_card)
        search_layout.setContentsMargins(18, 16, 18, 16)
        search_layout.setSpacing(11)
        selectors = QHBoxLayout()
        selectors.setSpacing(12)
        self.language = QComboBox()
        self.language.setView(QListView())
        self.language.addItem("Polish")
        self.pos = QComboBox()
        self.pos.setView(QListView())
        self.pos.addItems(["Verb", "Noun"])
        for caption, widget in (("LANGUAGE", self.language), ("WORD TYPE", self.pos)):
            column = QVBoxLayout()
            label = QLabel(caption)
            label.setObjectName("fieldCaption")
            column.addWidget(label)
            column.addWidget(widget)
            selectors.addLayout(column, 1)
        search_layout.addLayout(selectors)
        query = QHBoxLayout()
        query.setSpacing(10)
        self.word = QLineEdit()
        self.word.setPlaceholderText("Type a Polish word, e.g. pisać or dom")
        self.word.returnPressed.connect(self.start_lookup)
        self.search = QPushButton("Look up")
        self.search.setObjectName("primaryButton")
        self.search.clicked.connect(self.start_lookup)
        query.addWidget(self.word, 1)
        query.addWidget(self.search)
        search_layout.addLayout(query)
        layout.addWidget(search_card)

        self.status = QLabel("Enter a word to inspect its Kaikki entry and check Morfeusz 2.")
        self.status.setObjectName("status")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        self.entry_choice = QComboBox()
        self.entry_choice.setView(QListView())
        self.entry_choice.currentIndexChanged.connect(self.show_entry)
        self.entry_choice.hide()
        layout.addWidget(self.entry_choice)
        group = QGroupBox("Review and edit")
        group.setObjectName("reviewCard")
        form = QFormLayout(group)
        form.setHorizontalSpacing(18)
        form.setVerticalSpacing(9)
        form.addRow(QLabel("Dictionary details from Kaikki · inflected forms from Morfeusz 2 or Kaikki"))
        self.editors = {}
        self.field_labels = {}
        labels = {
            "meaning": "Meaning / translation", "aspect": "Verb aspect",
            "partner": "Opposite-aspect verb", "gender": "Noun gender",
            "I": "Present/future · 1st person singular (ja)",
            "they": "Present/future · 3rd person plural (oni/one)",
            "past_m": "Past · 3rd person singular masculine (on)",
            "imperative": "Imperative · 2nd person singular (ty)",
            "genitive_sg": "Genitive singular (kogo? czego?)",
            "nominative_pl": "Nominative plural (kto? co?)",
        }
        for key, label in labels.items():
            editor = QLineEdit()
            self.editors[key] = editor
            field_label = QLabel(label)
            self.field_labels[key] = field_label
            form.addRow(field_label, editor)
        layout.addWidget(group)
        export_group = QGroupBox("Export list")
        export_group.setObjectName("exportCard")
        export_layout = QVBoxLayout(export_group)
        export_layout.setSpacing(10)
        buttons = QHBoxLayout()
        self.add_button = QPushButton("Add to list")
        self.add_button.setObjectName("primaryButton")
        self.add_button.clicked.connect(self.add_to_queue)
        self.export_button = QPushButton("Export CSV…")
        self.export_button.clicked.connect(self.export_csv)
        buttons.addWidget(self.add_button)
        buttons.addWidget(self.export_button)
        buttons.addStretch()
        export_layout.addLayout(buttons)
        self.list_widget = QListWidget()
        self.list_widget.setMinimumHeight(85)
        export_layout.addWidget(self.list_widget)
        layout.addWidget(export_group, 1)
        self.pos.currentIndexChanged.connect(self.update_fields)
        self.update_fields()

    def update_fields(self):
        verb = self.pos.currentText() == "Verb"
        for key, editor in self.editors.items():
            visible = key in (("meaning", "aspect", "partner", "I", "they", "past_m", "imperative") if verb else ("meaning", "gender", "genitive_sg", "nominative_pl"))
            editor.setVisible(visible)
            self.field_labels[key].setVisible(visible)

    def start_lookup(self):
        word = self.word.text().strip()
        if not word:
            return
        self.search.setEnabled(False)
        self.status.setText("Looking up…")
        self.entry_choice.clear()
        self.entry_choice.hide()
        self.current = None
        future = self.pool.submit(lookup, word, self.pos.currentText().lower())
        future.add_done_callback(lambda f: self.signals.finished.emit(f.result() if not f.exception() else None, f.exception()))

    def lookup_finished(self, results, error):
        self.search.setEnabled(True)
        if error:
            self.status.setText(str(error))
            return
        self.results = results
        if not results:
            self.status.setText("No matching entry found. Check spelling or try another word.")
            return
        for i, result in enumerate(results, 1):
            self.entry_choice.addItem(f"Entry {i}: {result.meaning[:85]}")
        self.entry_choice.show()
        self.show_entry(0)

    def show_entry(self, index):
        if index < 0 or index >= len(self.results):
            return
        self.current = self.results[index]
        values = {"meaning": self.current.meaning, "aspect": self.current.aspect, "partner": self.current.partner, "gender": self.current.gender, **self.current.forms}
        for key, editor in self.editors.items():
            editor.setText(values.get(key, ""))
            editor.setCursorPosition(0)
        tense = "Future" if self.current.aspect == "perfective" else "Present" if self.current.aspect == "imperfective" else "Present/future"
        self.field_labels["I"].setText(f"{tense} · 1st person singular (ja)")
        self.field_labels["they"].setText(f"{tense} · 3rd person plural (oni/one)")
        self.status.setText(f"Kaikki entry loaded · {self.current.note}")
        self.status.setToolTip(self.current.source_url)

    def add_to_queue(self):
        if not self.current:
            return
        row = {key: "" for key in FIELDS}
        row.update({"language": "Polish", "type": self.current.pos, "word": self.current.word, "source": self.current.source_url})
        row.update({key: editor.text().strip() for key, editor in self.editors.items()})
        self.queue.append(row)
        self.list_widget.addItem(f"{row['word']} ({row['type']}) — {row['meaning'][:65]}")

    def export_csv(self):
        if not self.queue:
            QMessageBox.information(self, "Nothing to export", "Add a word to the export list first.")
            return
        filename, _ = QFileDialog.getSaveFileName(self, "Export Anki CSV", str(Path.home() / "anki_vocab.csv"), "CSV files (*.csv)")
        if not filename:
            return
        with open(filename, "w", encoding="utf-8", newline="") as output:
            writer = csv.DictWriter(output, fieldnames=FIELDS)
            writer.writeheader()
            writer.writerows(self.queue)
        self.status.setText(f"Exported {len(self.queue)} entries to {filename}")


if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setFont(QFont("Arial", 12))
    app.setStyleSheet(STYLE)
    window = MainWindow()
    window.show()
    sys.exit(app.exec())
