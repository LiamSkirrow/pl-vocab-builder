"""Small, inspectable adapters for Kaikki and optional Morfeusz 2."""
from __future__ import annotations

import json
from dataclasses import dataclass, field, replace
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

CACHE = Path.home() / ".cache" / "anki-vocab-builder"
BASE = "https://kaikki.org/dictionary/Polish/meaning"


@dataclass
class Result:
    word: str
    pos: str
    meaning: str = ""
    aspect: str = ""
    partner: str = ""
    gender: str = ""
    forms: dict[str, str] = field(default_factory=dict)
    source_url: str = ""
    note: str = ""
    audio_path: str = ""
    audio_error: str = ""


def kaikki_url(word: str) -> str:
    # Kaikki's per-word downloads follow the same prefix hierarchy as its pages.
    slug = quote(word, safe="")
    return f"{BASE}/{quote(word[:1], safe='')}/{quote(word[:2], safe='')}/{slug}.jsonl"


def fetch_entries(word: str) -> tuple[list[dict], str]:
    url = kaikki_url(word)
    CACHE.mkdir(parents=True, exist_ok=True)
    cache_file = CACHE / (quote(word, safe="") + ".jsonl")
    if cache_file.exists():
        data = cache_file.read_text(encoding="utf-8")
    else:
        request = Request(url, headers={"User-Agent": "AnkiVocabBuilder/0.1 (personal vocabulary lookup; Python urllib)", "Accept": "application/json"})
        try:
            with urlopen(request, timeout=15) as response:
                data = response.read().decode("utf-8")
        except HTTPError as exc:
            if exc.code == 404:
                return [], url
            raise RuntimeError(f"Kaikki returned HTTP {exc.code}") from exc
        except URLError as exc:
            raise RuntimeError(f"Could not reach Kaikki: {exc.reason}") from exc
        cache_file.write_text(data, encoding="utf-8")
    return [json.loads(line) for line in data.splitlines() if line.strip()], url


def _select(forms: list[dict], required: set[str], forbidden: set[str] = frozenset()) -> str:
    for item in forms:
        tags = set(item.get("tags", []))
        form = item.get("form", "")
        if required <= tags and not (tags & forbidden) and form and " " not in form and not form.startswith("-"):
            return form
    return ""


def _morfeusz_forms(word: str, pos: str) -> tuple[dict[str, str], str]:
    try:
        import morfeusz2
    except ImportError:
        return {}, "Morfeusz 2 is not installed; showing Kaikki forms."
    try:
        generated = morfeusz2.Morfeusz().generate(word)
        def get(prefix: str) -> str:
            return next((form for form, lemma, tag, *_ in generated if lemma == word and tag.startswith(prefix)), "")
        if pos == "verb":
            found = {"ja": get("fin:sg:pri:"), "ty": get("fin:sg:sec:")}
        elif pos == "noun":
            found = {
                "nominative_singular": get("subst:sg:nom:"),
                "nominative_plural": get("subst:pl:nom:"),
                "genitive_singular": get("subst:sg:gen:"),
                "genitive_plural": get("subst:pl:gen:"),
            }
        else:
            found = {}
        return found, "Morfeusz 2: generated forms available." if any(found.values()) else "Morfeusz 2: no matching forms found."
    except Exception as exc:
        return {}, f"Morfeusz 2 unavailable: {exc}"


def lookup(word: str, pos: str) -> list[Result]:
    word = " ".join(word.split())
    reflexive = pos == "verb" and word.casefold().endswith(" się")
    lemma = word[:-4] if reflexive else word
    entries, url = fetch_entries(lemma)
    kaikki_pos = "adj" if pos == "adjective" else pos
    results = []
    for entry in entries:
        if entry.get("lang_code") != "pl" or entry.get("pos") != kaikki_pos or entry.get("word", "").casefold() != lemma.casefold():
            continue
        forms = entry.get("forms", [])
        senses = entry.get("senses", [])
        if reflexive:
            senses = [sense for sense in senses if "reflexive" in sense.get("tags", []) or "with się" in sense.get("raw_tags", [])]
            if not senses:
                continue
        result = Result(word=word, pos=pos, source_url=url)
        if pos == "verb":
            aspect_tags = {tag for sense in senses for tag in sense.get("tags", [])}
            for template in entry.get("head_templates", []):
                if template.get("name") == "pl-verb":
                    args = template.get("args", {})
                    code = args.get("1", "")
                    result.aspect = {"pf": "perfective", "impf": "imperfective"}.get(code, "")
                    result.partner = args.get("impf" if code == "pf" else "pf", "")
                    break
            result.aspect = result.aspect or next((t for t in ("perfective", "imperfective") if t in aspect_tags), "")
            if not result.partner:
                opposite = "imperfective" if result.aspect == "perfective" else "perfective"
                result.partner = _select(forms, {opposite})
            tense = "future" if result.aspect == "perfective" else "present"
            result.forms = {
                "ja": _select(forms, {tense, "singular", "first-person"}),
                "ty": _select(forms, {tense, "singular", "second-person"}),
            }
        elif pos == "adjective":
            result.forms = {
                "positive": word,
                "nominative_plural_masculine_personal": (
                    _select(forms, {"nominative", "plural", "virile"})
                    or _select(forms, {"plural", "virile"}, {"genitive", "dative", "accusative", "instrumental", "locative", "vocative"})
                ),
                "comparative": _select(forms, {"comparative"}),
                "superlative": _select(forms, {"superlative"}),
            }
        else:
            noun_tags = {tag for sense in senses for tag in sense.get("tags", [])}
            result.gender = next((g for g in ("masculine", "feminine", "neuter") if g in noun_tags), "")
            result.forms = {
                "nominative_singular": _select(forms, {"nominative", "singular"}) or word,
                "nominative_plural": _select(forms, {"nominative", "plural"}),
                "genitive_singular": _select(forms, {"genitive", "singular"}),
                "genitive_plural": _select(forms, {"genitive", "plural"}),
            }
        if pos == "adjective":
            generated, result.note = {}, "Adjective forms from Kaikki."
        else:
            generated, result.note = _morfeusz_forms(lemma, pos)
        for key, value in generated.items():
            if value:
                result.forms[key] = value
        if reflexive:
            result.forms = {key: f"{value} się" if value else "" for key, value in result.forms.items()}
            if result.partner:
                result.partner = f"{result.partner} się"
        meanings = [sense.get("glosses", [])[-1] for sense in senses if sense.get("glosses")]
        for meaning in dict.fromkeys(meanings):
            results.append(replace(result, meaning=meaning))
        if not meanings:
            results.append(result)
    if results:
        try:
            from audio import ensure_audio
            audio_path = str(ensure_audio(word))
            for result in results:
                result.audio_path = audio_path
        except Exception as exc:
            for result in results:
                result.audio_error = str(exc)
    return results
