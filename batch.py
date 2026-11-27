"""CSV input validation and batch lookup, independent of the Qt interface."""
from __future__ import annotations

import csv
from pathlib import Path
from typing import Callable

from lookup import Result, lookup

HEADERS = {"polish", "word", "words", "vocab", "vocabulary", "polish word", "polish words"}


def read_word_csv(path: str | Path) -> list[str]:
    words: list[str] = []
    seen: set[str] = set()
    with Path(path).open("r", encoding="utf-8-sig", newline="") as source:
        for number, row in enumerate(csv.reader(source), start=1):
            if not row or (len(row) == 1 and not row[0].strip()):
                continue
            if len(row) != 1:
                raise ValueError(f"Row {number} has {len(row)} columns; the import needs exactly one Polish-word column.")
            word = row[0].strip()
            if not words and word.casefold() in HEADERS:
                continue
            if word.casefold() not in seen:
                words.append(word)
                seen.add(word.casefold())
    if not words:
        raise ValueError("The CSV has no Polish words to import.")
    return words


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


def lookup_batch(words: list[str], pos: str, progress: Callable[[int, int, str], None] | None = None) -> list[tuple[str, list[Result], str]]:
    outcome = []
    for index, word in enumerate(words, start=1):
        try:
            candidates = distinct_meanings(lookup(word, pos))
            error = "" if candidates else "No matching definition found"
        except Exception as exc:
            candidates, error = [], str(exc)
        outcome.append((word, candidates, error))
        if progress:
            progress(index, len(words), word)
    return outcome
