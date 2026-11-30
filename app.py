"""Minimal Polish vocabulary lookup and Anki CSV exporter."""
from __future__ import annotations

import csv
import shutil
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PySide6.QtCore import QObject, QUrl, Signal
from PySide6.QtGui import QFont
from PySide6.QtMultimedia import QSoundEffect
from PySide6.QtWidgets import (
    QApplication, QAbstractItemView, QCheckBox, QComboBox, QDialog, QFileDialog, QFormLayout,
    QGroupBox, QHBoxLayout, QLabel, QLineEdit, QListView, QListWidget, QMainWindow,
    QMessageBox, QPushButton, QVBoxLayout, QWidget,
)

from audio import ensure_audio
from batch import generate_sentence, generate_sentence_batch, lookup_batch, read_sentence_csv, read_word_csv
from lookup import Result, lookup

STYLE = """
QMainWindow, QDialog, QWidget#root { background: #171b22; color: #e7edf5; }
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
QLabel, QCheckBox { color: #dce4ee; }
QCheckBox::indicator { width: 16px; height: 16px; border: 1px solid #728198; border-radius: 3px; background: #2b3441; }
QCheckBox::indicator:checked { background: #3f79b8; border-color: #75a9ed; }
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

VERB_FIELDS = ["infinitive", "aspect", "ja", "ty", "aspect_partner"]
NOUN_FIELDS = ["gender", "nominative_singular", "nominative_plural", "genitive_singular", "genitive_plural"]
ADJECTIVE_FIELDS = ["positive", "nominative_plural_masculine_personal", "comparative", "superlative"]
FIELDS_BY_TYPE = {"verb": VERB_FIELDS, "noun": NOUN_FIELDS, "adjective": ADJECTIVE_FIELDS}
EXPORT_FIELDS_BY_TYPE = {kind: ["english", "polish", "type", *fields, "audio"] for kind, fields in FIELDS_BY_TYPE.items()}
EXPORT_FIELDS_BY_TYPE["sentence"] = ["english", "polish", "audio"]


class Signals(QObject):
    finished = Signal(object, object)
    batch_finished = Signal(object, object)
    batch_progress = Signal(int, int, str)


class MeaningDialog(QDialog):
    """Select one meaning or combine several for a single word."""

    def __init__(self, word: str, candidates: list[Result], position: int, total: int, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"Review meanings · {word}")
        self.resize(720, 410)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 20)
        layout.setSpacing(14)
        title = QLabel(f"{word}  ·  {position} of {total}")
        title.setObjectName("title")
        layout.addWidget(title)
        instruction = QLabel("Select one meaning, or select several to merge them with commas. Forms use the first selected entry.")
        instruction.setWordWrap(True)
        layout.addWidget(instruction)
        self.choices = QListWidget()
        self.choices.setSelectionMode(QAbstractItemView.SelectionMode.MultiSelection)
        self.choices.setWordWrap(True)
        for candidate in candidates:
            self.choices.addItem(candidate.meaning)
            self.choices.item(self.choices.count() - 1).setToolTip(candidate.meaning)
        self.choices.item(0).setSelected(True)
        layout.addWidget(self.choices, 1)
        buttons = QHBoxLayout()
        self.later = QPushButton("Review later")
        self.later.clicked.connect(self.reject)
        self.add = QPushButton("Add selected")
        self.add.setObjectName("primaryButton")
        self.add.clicked.connect(self.accept_selected)
        buttons.addStretch()
        buttons.addWidget(self.later)
        buttons.addWidget(self.add)
        layout.addLayout(buttons)
        self.selected_indices: list[int] = []

    def accept_selected(self):
        self.selected_indices = [index for index in range(self.choices.count()) if self.choices.item(index).isSelected()]
        if not self.selected_indices:
            QMessageBox.information(self, "Choose a meaning", "Select at least one meaning to add this word.")
            return
        self.accept()


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Anki Vocab Builder")
        self.resize(840, 900)
        self.setMinimumSize(720, 760)
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.signals = Signals()
        self.signals.finished.connect(self.lookup_finished)
        self.signals.batch_finished.connect(self.batch_lookup_finished)
        self.signals.batch_progress.connect(self.batch_lookup_progress)
        self.results: list[Result] = []
        self.queue: list[tuple[str, dict[str, str]]] = []
        self.current: Result | None = None
        self.pending_review: list[tuple[str, list[Result]]] = []
        self.batch_busy = False
        self.review_import = False
        self.import_has_english = False
        self.import_kind = ""
        self.preview_audio_path = ""
        self.sound = QSoundEffect(self)
        self.sound.setVolume(1.0)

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
        self.pos.addItems(["Verb", "Noun", "Adjective", "Sentence"])
        for caption, widget in (("LANGUAGE", self.language), ("ENTRY TYPE", self.pos)):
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
        self.word.setPlaceholderText("Type a Polish word, e.g. pisać, dom, or dobry")
        self.word.returnPressed.connect(self.start_lookup)
        self.search = QPushButton("Look up")
        self.search.setObjectName("primaryButton")
        self.search.clicked.connect(self.start_lookup)
        self.import_button = QPushButton("Import CSV…")
        self.import_button.clicked.connect(self.import_csv)
        query.addWidget(self.word, 1)
        query.addWidget(self.search)
        query.addWidget(self.import_button)
        search_layout.addLayout(query)
        english_row = QHBoxLayout()
        self.english_label = QLabel("English translation")
        self.english = QLineEdit()
        self.english.setPlaceholderText("Type the English translation")
        self.english.returnPressed.connect(self.start_lookup)
        english_row.addWidget(self.english_label)
        english_row.addWidget(self.english, 1)
        search_layout.addLayout(english_row)
        self.review_checkbox = QCheckBox("Review definitions during CSV import")
        self.review_checkbox.setToolTip("For one-column CSVs: off uses the first dictionary meaning; on lets you choose or merge meanings. Two-column CSVs always use their supplied English text.")
        self.review_checkbox.toggled.connect(lambda checked: self.review_checkbox.setText(("✓ " if checked else "") + "Review definitions during CSV import"))
        search_layout.addWidget(self.review_checkbox)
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
        self.review_group = group
        group.setObjectName("reviewCard")
        form = QFormLayout(group)
        form.setHorizontalSpacing(18)
        form.setVerticalSpacing(9)
        self.review_hint = QLabel("Meanings and adjective forms from Kaikki · verb and noun forms from Morfeusz 2 or Kaikki")
        form.addRow(self.review_hint)
        self.editors = {}
        self.field_labels = {}
        labels = {
            "infinitive": "Infinitive",
            "aspect": "Aspect (perfective / imperfective)",
            "ja": "Ja · 1st person singular",
            "ty": "Ty · 2nd person singular",
            "aspect_partner": "Aspect partner (if any)",
            "gender": "Gender",
            "nominative_singular": "Nominative singular (kto? co?)",
            "nominative_plural": "Nominative plural (kto? co?)",
            "genitive_singular": "Genitive singular (kogo? czego?)",
            "genitive_plural": "Genitive plural (kogo? czego?)",
            "positive": "Positive (base adjective)",
            "nominative_plural_masculine_personal": "Nominative plural (masculine personal)",
            "comparative": "Comparative",
            "superlative": "Superlative",
        }
        for key, label in labels.items():
            editor = QLineEdit()
            self.editors[key] = editor
            field_label = QLabel(label)
            self.field_labels[key] = field_label
            form.addRow(field_label, editor)
        self.play_button = QPushButton("▶  Play pronunciation")
        self.play_button.setEnabled(False)
        self.play_button.clicked.connect(self.play_current_audio)
        self.audio_label = QLabel("Audio will be generated when a word is looked up.")
        self.audio_label.setObjectName("hint")
        audio_row = QHBoxLayout()
        audio_row.setSpacing(12)
        audio_row.addWidget(self.play_button)
        audio_row.addWidget(self.audio_label, 1)
        form.addRow("Pronunciation", audio_row)
        layout.addWidget(group)
        export_group = QGroupBox("Export list")
        export_group.setObjectName("exportCard")
        export_layout = QVBoxLayout(export_group)
        export_layout.setSpacing(10)
        buttons = QHBoxLayout()
        self.add_button = QPushButton("Add to list")
        self.add_button.setObjectName("primaryButton")
        self.add_button.clicked.connect(self.add_to_queue)
        self.remove_button = QPushButton("Remove selected")
        self.remove_button.setEnabled(False)
        self.remove_button.clicked.connect(self.remove_selected)
        self.export_button = QPushButton("Export CSV…")
        self.export_button.clicked.connect(self.export_csv)
        self.review_button = QPushButton("Review meanings (0)")
        self.review_button.setEnabled(False)
        self.review_button.clicked.connect(self.review_ambiguities)
        buttons.addWidget(self.add_button)
        buttons.addWidget(self.remove_button)
        buttons.addWidget(self.review_button)
        buttons.addWidget(self.export_button)
        buttons.addStretch()
        export_layout.addLayout(buttons)
        self.list_widget = QListWidget()
        self.list_widget.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.list_widget.itemSelectionChanged.connect(
            lambda: self.remove_button.setEnabled(bool(self.list_widget.selectedItems()))
        )
        self.list_widget.setMinimumHeight(85)
        self.list_widget.itemDoubleClicked.connect(self.play_queued_audio)
        self.list_widget.setToolTip("Double-click an entry to hear its pronunciation.")
        export_layout.addWidget(self.list_widget)
        layout.addWidget(export_group, 1)
        self.pos.currentIndexChanged.connect(self.update_fields)
        self.update_fields()

    def update_fields(self):
        self.current = None
        self.results = []
        self.entry_choice.clear()
        self.entry_choice.hide()
        self.preview_audio_path = ""
        self.play_button.setEnabled(False)
        self.audio_label.setText("Audio will be generated for the sentence." if self.pos.currentText() == "Sentence" else "Audio will be generated when a word is looked up.")
        for editor in self.editors.values():
            editor.clear()
        sentence = self.pos.currentText() == "Sentence"
        fields = [] if sentence else FIELDS_BY_TYPE[self.pos.currentText().lower()]
        self.english_label.setVisible(sentence)
        self.english.setVisible(sentence)
        self.review_checkbox.setVisible(not sentence)
        self.review_group.setTitle("Pronunciation" if sentence else "Review and edit")
        self.review_hint.setVisible(not sentence)
        self.word.setPlaceholderText("Type a Polish sentence" if sentence else "Type a Polish word, e.g. pisać, dom, or dobry")
        self.search.setText("Generate audio" if sentence else "Look up")
        self.status.setText("Enter a Polish sentence and its English translation." if sentence else "Enter a word to inspect its Kaikki entry and check Morfeusz 2.")
        for key, editor in self.editors.items():
            visible = key in fields
            editor.setVisible(visible)
            self.field_labels[key].setVisible(visible)

    def import_csv(self):
        if self.batch_busy:
            return
        title = "Import Polish sentences" if self.pos.currentText() == "Sentence" else "Import Polish words"
        filename, _ = QFileDialog.getOpenFileName(self, title, str(Path.home()), "CSV files (*.csv);;All files (*)")
        if not filename:
            return
        kind = self.pos.currentText().lower()
        try:
            words = read_sentence_csv(filename) if kind == "sentence" else read_word_csv(filename)
        except (OSError, UnicodeError, ValueError) as exc:
            QMessageBox.warning(self, "Could not import CSV", str(exc))
            return
        self.import_kind = kind
        self.import_has_english = words[0].english is not None
        self.review_import = self.review_checkbox.isChecked() and not self.import_has_english
        self.batch_busy = True
        self.search.setEnabled(False)
        self.import_button.setEnabled(False)
        self.pos.setEnabled(False)
        self.review_checkbox.setEnabled(False)
        self.status.setText(f"Generating audio for 0 of {len(words)} sentences…" if kind == "sentence" else f"Looking up 0 of {len(words)} {kind}s…")
        future = (self.pool.submit(generate_sentence_batch, words, self.signals.batch_progress.emit)
                  if kind == "sentence" else self.pool.submit(lookup_batch, words, kind, self.signals.batch_progress.emit))
        future.add_done_callback(lambda f: self.signals.batch_finished.emit(f.result() if not f.exception() else None, f.exception()))

    def batch_lookup_progress(self, done: int, total: int, word: str):
        action = "Generated audio for" if self.import_kind == "sentence" else "Looking up"
        self.status.setText(f"{action} {done} of {total}: {word}")

    def batch_lookup_finished(self, outcomes, error):
        self.batch_busy = False
        self.search.setEnabled(True)
        self.import_button.setEnabled(True)
        self.pos.setEnabled(True)
        self.review_checkbox.setEnabled(True)
        if error:
            self.status.setText(f"CSV lookup failed: {error}")
            return
        added = 0
        failures = []
        for outcome in outcomes:
            if not outcome.candidates:
                failures.append(f"{outcome.word}: {outcome.error}")
            elif self.review_import and not outcome.supplied_english:
                self.pending_review.append((outcome.word, outcome.candidates))
            else:
                self.queue_result(outcome.candidates[0])
                added += 1
        self.update_review_button()
        mode = ("Sentence audio generated" if self.import_kind == "sentence" else
                "Using supplied English translations" if self.import_has_english else
                "Manual definition review" if self.review_import else "First dictionary definition used")
        self.status.setText(f"{mode} · added {added} · {len(self.pending_review)} to review · {len(failures)} failed")
        if failures:
            QMessageBox.information(self, "Entries needing attention", "No card was added for:\n\n" + "\n".join(failures[:30]))
        if self.pending_review:
            self.review_ambiguities()

    def update_review_button(self):
        count = len(self.pending_review)
        self.review_button.setText(f"Review meanings ({count})")
        self.review_button.setEnabled(count > 0)

    def review_ambiguities(self):
        total = len(self.pending_review)
        completed = 0
        while self.pending_review:
            word, candidates = self.pending_review[0]
            dialog = MeaningDialog(word, candidates, completed + 1, total, self)
            if dialog.exec() != QDialog.DialogCode.Accepted:
                break
            chosen = [candidates[index] for index in dialog.selected_indices]
            merged = ", ".join(candidate.meaning for candidate in chosen)
            self.queue_result(chosen[0], english=merged)
            self.pending_review.pop(0)
            completed += 1
            self.update_review_button()
        if completed:
            self.status.setText(f"Added {completed} reviewed word(s) · {len(self.pending_review)} still need review")

    def start_lookup(self):
        word = self.word.text().strip()
        if not word:
            return
        sentence = self.pos.currentText() == "Sentence"
        english = self.english.text().strip() if sentence else ""
        if sentence and not english:
            self.status.setText("Enter an English translation before generating audio.")
            return
        self.search.setEnabled(False)
        self.pos.setEnabled(False)
        self.status.setText("Generating sentence audio…" if sentence else "Looking up…")
        self.entry_choice.clear()
        self.entry_choice.hide()
        self.current = None
        self.preview_audio_path = ""
        self.play_button.setEnabled(False)
        self.audio_label.setText("Generating pronunciation…")
        future = (self.pool.submit(generate_sentence, word, english) if sentence
                  else self.pool.submit(lookup, word, self.pos.currentText().lower()))
        future.add_done_callback(lambda f: self.signals.finished.emit(
            [f.result()] if sentence and not f.exception() else f.result() if not f.exception() else None,
            f.exception()))

    def lookup_finished(self, results, error):
        self.search.setEnabled(True)
        self.pos.setEnabled(True)
        if error:
            self.status.setText(str(error))
            self.audio_label.setText("Audio unavailable.")
            return
        self.results = results
        if not results:
            self.status.setText("No matching entry found. Check spelling or try another word.")
            self.audio_label.setText("No pronunciation generated.")
            return
        if results[0].pos == "sentence":
            self.current = results[0]
            self.preview_audio_path = self.current.audio_path
            self.play_button.setEnabled(bool(self.preview_audio_path))
            self.audio_label.setText("Polish WAV ready")
            self.status.setText("Sentence audio ready. Add it to the export list.")
            return
        for i, result in enumerate(results, 1):
            self.entry_choice.addItem(f"Entry {i}: {result.meaning[:85]}")
        self.entry_choice.show()
        self.show_entry(0)

    def show_entry(self, index):
        if index < 0 or index >= len(self.results):
            return
        self.current = self.results[index]
        values = {"infinitive": self.current.word, "aspect": self.current.aspect, "aspect_partner": self.current.partner, "gender": self.current.gender, "nominative_singular": self.current.word, "positive": self.current.word, **self.current.forms}
        for key, editor in self.editors.items():
            editor.setText(values.get(key, ""))
            editor.setCursorPosition(0)
        self.status.setText(f"Kaikki entry loaded · {self.current.note}")
        self.status.setToolTip(self.current.source_url)
        self.preview_audio_path = self.current.audio_path
        self.play_button.setEnabled(bool(self.preview_audio_path))
        self.audio_label.setText("Polish WAV ready" if self.preview_audio_path else f"Audio unavailable: {self.current.audio_error}")
        self.audio_label.setToolTip(self.preview_audio_path or self.current.audio_error)

    def play_audio(self, path: str):
        if not path or not Path(path).is_file():
            self.status.setText("Pronunciation file is unavailable.")
            return
        self.sound.stop()
        self.sound.setSource(QUrl.fromLocalFile(path))
        self.sound.play()

    def play_current_audio(self):
        self.play_audio(self.preview_audio_path)

    def play_queued_audio(self, item):
        self.play_audio(self.queue[self.list_widget.row(item)][1].get("_audio_path", ""))

    @staticmethod
    def attach_audio(row: dict[str, str], path: str):
        row["_audio_path"] = path
        row["audio"] = f"[sound:{Path(path).name}]" if path and Path(path).is_file() else ""

    def queue_result(self, result: Result, english: str | None = None):
        kind = result.pos
        if kind == "sentence":
            row = {"english": result.meaning if english is None else english, "polish": result.word}
            self.attach_audio(row, result.audio_path)
            self.queue.append((kind, row))
            self.list_widget.addItem(f"{result.word[:55]}  ·  sentence")
            return
        values = {"infinitive": result.word, "aspect": result.aspect,
                  "aspect_partner": result.partner, "gender": result.gender,
                  "nominative_singular": result.word, "positive": result.word, **result.forms}
        row = {key: values.get(key, "") for key in FIELDS_BY_TYPE[kind]}
        headword = row["infinitive"] if kind == "verb" else row["positive"] if kind == "adjective" else row["nominative_singular"]
        row.update({"english": result.meaning if english is None else english,
                    "polish": headword, "type": kind})
        self.attach_audio(row, result.audio_path)
        self.queue.append((kind, row))
        self.list_widget.addItem(f"{headword}  ·  {kind}  ·  {row['english'][:55]}")

    def add_to_queue(self):
        if not self.current:
            return
        kind = self.current.pos
        if kind == "sentence":
            self.queue_result(self.current)
            return
        row = {key: self.editors[key].text().strip() for key in FIELDS_BY_TYPE[kind]}
        headword = row["infinitive"] if kind == "verb" else row["positive"] if kind == "adjective" else row["nominative_singular"]
        row["english"] = self.current.meaning
        row["polish"] = headword
        row["type"] = kind
        audio_path = self.current.audio_path
        if headword != self.current.word:
            try:
                audio_path = str(ensure_audio(headword))
            except Exception as exc:
                audio_path = ""
                self.status.setText(f"Audio unavailable for {headword}: {exc}")
        self.attach_audio(row, audio_path)
        self.queue.append((kind, row))
        self.list_widget.addItem(f"{headword}  ·  {kind}")

    def remove_selected(self):
        indices = sorted((self.list_widget.row(item) for item in self.list_widget.selectedItems()), reverse=True)
        for index in indices:
            self.list_widget.takeItem(index)
            self.queue.pop(index)
        if indices:
            self.status.setText(f"Removed {len(indices)} entr{'y' if len(indices) == 1 else 'ies'} · {len(self.queue)} in export list")
        self.remove_button.setEnabled(False)

    def export_csv(self):
        if not self.queue:
            QMessageBox.information(self, "Nothing to export", "Add a word to the export list first.")
            return
        filename, _ = QFileDialog.getSaveFileName(self, "Export Anki CSV", str(Path.home() / "anki_vocab.csv"), "CSV files (*.csv)")
        if not filename:
            return
        path = Path(filename)
        media_dir = path.with_name(f"{path.stem}_media")
        copied = set()
        missing_audio = 0
        for _, row in self.queue:
            source = Path(row.get("_audio_path", ""))
            if source.is_file():
                media_dir.mkdir(parents=True, exist_ok=True)
                if source.name not in copied:
                    shutil.copy2(source, media_dir / source.name)
                    copied.add(source.name)
                row["audio"] = f"[sound:{source.name}]"
            else:
                row["audio"] = ""
                missing_audio += 1
        kinds = {kind for kind, _ in self.queue}
        outputs = []
        for kind in EXPORT_FIELDS_BY_TYPE:
            rows = [row for item_kind, row in self.queue if item_kind == kind]
            if not rows:
                continue
            target = path if len(kinds) == 1 else path.with_name(f"{path.stem}_{kind}s{path.suffix}")
            with target.open("w", encoding="utf-8", newline="") as output:
                writer = csv.DictWriter(output, fieldnames=EXPORT_FIELDS_BY_TYPE[kind])
                writer.writeheader()
                writer.writerows({field: row.get(field, "") for field in EXPORT_FIELDS_BY_TYPE[kind]} for row in rows)
            outputs.append(str(target))
        summary = f"Exported {len(self.queue)} entries and {len(copied)} WAV files to {media_dir if copied else path.parent}"
        if missing_audio:
            summary += f" · {missing_audio} entries have no audio"
        self.status.setText(summary)


if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setFont(QFont("Arial", 12))
    app.setStyleSheet(STYLE)
    window = MainWindow()
    window.show()
    sys.exit(app.exec())
