"""CSV input validation and batch lookup, independent of the Qt interface."""
from __future__ import annotations

import csv
import re
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Callable

from lookup import Result, lookup

POLISH_HEADERS = {"polish", "word", "words", "vocab", "vocabulary", "polish word", "polish words"}
ENGLISH_HEADERS = {"english", "translation", "meaning", "definition", "english translation", "english sentence"}
SENTENCE_POLISH_HEADERS = {"polish", "polish sentence", "sentence"}
ASPECTS = {"perfective", "imperfective"}
ASPECT_SUFFIX = re.compile(r"\s*\((?:perfective|imperfective|perf\.?|imperf\.?)\)\s*$", re.IGNORECASE)


@dataclass(frozen=True)
class ImportWord:
    word: str
    english: str | None = None


@dataclass
class LookupOutcome:
    word: str
    candidates: list[Result]
    error: str = ""
    supplied_english: bool = False


def read_word_csv(path: str | Path) -> list[ImportWord]:
    words: list[ImportWord] = []
    seen: set[tuple[str, str | None]] = set()
    width: int | None = None
    with Path(path).open("r", encoding="utf-8-sig", newline="") as source:
        for number, row in enumerate(csv.reader(source), start=1):
            if not row or all(not cell.strip() for cell in row):
                continue
            if width is None:
                width = len(row)
                if width not in (1, 2):
                    raise ValueError("The import needs one Polish column, or Polish and English columns.")
                if row[0].strip().casefold() in POLISH_HEADERS and (
                    width == 1 or row[1].strip().casefold() in ENGLISH_HEADERS
                ):
                    continue
            if len(row) != width:
                raise ValueError(f"Row {number} has {len(row)} columns; expected {width}.")
            word = row[0].strip()
            english = row[1].strip() if width == 2 else None
            if not word:
                raise ValueError(f"Row {number} has no Polish word.")
            if width == 2 and not english:
                raise ValueError(f"Row {number} has no English translation.")
            key = (word.casefold(), english.casefold() if english is not None else None)
            if key not in seen:
                words.append(ImportWord(word, english))
                seen.add(key)
    if not words:
        raise ValueError("The CSV has no Polish words to import.")
    return words


def read_sentence_csv(path: str | Path) -> list[ImportWord]:
    """Read Polish sentence and English translation columns."""
    sentences: list[ImportWord] = []
    with Path(path).open("r", encoding="utf-8-sig", newline="") as source:
        for number, row in enumerate(csv.reader(source), start=1):
            if not row or all(not cell.strip() for cell in row):
                continue
            if len(row) != 2:
                raise ValueError(f"Row {number} must have exactly two columns: Polish sentence, English translation.")
            polish, english = (cell.strip() for cell in row)
            if not sentences and polish.casefold() in SENTENCE_POLISH_HEADERS and english.casefold() in ENGLISH_HEADERS:
                continue
            if not polish or not english:
                raise ValueError(f"Row {number} needs both a Polish sentence and an English translation.")
            sentences.append(ImportWord(polish, english))
    if not sentences:
        raise ValueError("The CSV has no sentences to import.")
    return sentences


def generate_sentence(polish: str, english: str) -> Result:
    """Generate audio for the full sentence without a dictionary lookup."""
    from audio import ensure_audio
    return Result(word=polish, pos="sentence", meaning=english, audio_path=str(ensure_audio(polish)))


def generate_sentence_batch(sentences: list[ImportWord], progress: Callable[[int, int, str], None] | None = None) -> list[LookupOutcome]:
    outcomes = []
    for index, item in enumerate(sentences, start=1):
        try:
            candidates = [generate_sentence(item.word, item.english or "")]
            error = ""
        except Exception as exc:
            candidates, error = [], str(exc)
        outcomes.append(LookupOutcome(item.word, candidates, error, True))
        if progress:
            progress(index, len(sentences), item.word)
    return outcomes


def distinct_meanings(results: list[Result]) -> list[Result]:
    """Keep one candidate per English meaning, preserving the first matching forms."""
    seen: set[str] = set()
    unique: list[Result] = []
    for result in results:
        meaning = result.meaning.strip()
        if meaning and meaning.casefold() not in seen:
            unique.append(result)
            seen.add(meaning.casefold())
    return unique


def english_with_aspect(english: str, aspect: str) -> str:
    """Append the verified verb aspect, replacing an existing aspect suffix."""
    return f"{ASPECT_SUFFIX.sub('', english).rstrip()} ({aspect})"


def lookup_batch(words: list[ImportWord], pos: str, progress: Callable[[int, int, str], None] | None = None) -> list[LookupOutcome]:
    outcome = []
    for index, item in enumerate(words, start=1):
        try:
            found = lookup(item.word, pos)
            if item.english is not None and pos == "verb":
                match = next((result for result in found if result.aspect in ASPECTS), None)
                candidates = [replace(match, meaning=english_with_aspect(item.english, match.aspect))] if match else []
                error = "" if candidates else "Could not determine the verb's aspect from a matching entry"
            elif item.english is not None:
                candidates = [replace(found[0], meaning=item.english)] if found else []
                error = "" if candidates else "No matching word entry found"
            else:
                candidates = distinct_meanings(found)
                error = "" if candidates else "No matching word entry found"
        except Exception as exc:
            candidates, error = [], str(exc)
        outcome.append(LookupOutcome(item.word, candidates, error, item.english is not None))
        if progress:
            progress(index, len(words), item.word)
    return outcome
