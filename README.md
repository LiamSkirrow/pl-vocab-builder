# Anki Vocab Builder (prototype)

A small Polish verb/noun lookup UI. It fetches a word's JSONL record from Kaikki, gets selected inflected forms from Morfeusz 2, lets you review/edit the result, and exports UTF-8 CSV for Anki.

## Run this checkout

The Python 3.12 environment is already installed here:

```sh
cd /Users/liaski01/Documents/code/AnkiVocabBuilder
.venv312/bin/python app.py
```

For a fresh checkout, install Python 3.12 or newer, then create an environment and install requirements:

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python app.py
```

You do **not** need to download a Kaikki dataset. The app fetches individual words on demand and caches them in `~/.cache/anki-vocab-builder`. Morfeusz 2 is installed via pip and runs locally. If Morfeusz cannot be installed, install `PySide6-Essentials` alone: Kaikki lookups still work, and the status says Morfeusz is unavailable.

Try `pisać`, `napisać` (Verb), and `dom` (Noun). Review every entry before importing the CSV into Anki. Create an Anki note type with matching fields, or map the CSV columns during import. Kaikki may return multiple entries for one spelling; choose the appropriate entry in the dropdown.

Data: Kaikki / Wiktextract, extracted from English Wiktionary. See each row's source URL and the dataset's attribution terms.
