# Anki Vocab Builder (prototype)

A small Polish verb/noun lookup UI. It fetches a word's JSONL record from Kaikki, gets selected inflected forms from Morfeusz 2, generates a Polish WAV pronunciation with Piper, lets you review/edit the result, and exports UTF-8 CSV for Anki. It also imports one-column word lists for batch lookup.

## Batch import

Choose **Verb** or **Noun**, then click **Import CSV…**. The UTF-8 CSV may contain one Polish-word column or two columns: Polish word first, English translation second. Headers such as `Polish` or `Polish,English` are optional. Blank rows and exact duplicate rows are skipped; two rows with the same Polish word but different translations are kept. Two-column rows need a non-empty English translation.

For one-column files, the importer uses the first Wiktionary definition by default. This is dictionary order, not a frequency ranking. Tick **Review definitions during CSV import** to inspect every word instead. For two-column files, the supplied English translation always goes into the output; the review setting is ignored, while forms, aspect, gender, and audio are still looked up. In the review dialog, select one meaning or several to combine their English text with commas, then click **Add selected**. **Review later** leaves the remaining words in the Review meanings queue. Words without a matching definition are reported and are not added. When merging meanings from different entries, the inflected forms come from the first selected entry.

## Audio and Anki import

Pronunciations use the local Piper `pl_PL-gosia-medium` voice. Lookups generate WAV files in the ignored `audio_cache/` directory. The review panel has a **Play pronunciation** button; double-click an export-list entry to hear its audio. If the voice is missing, word lookup still works and the audio field remains empty.

CSV export adds an `audio` field containing `[sound:filename.wav]`. WAV files are copied into a sibling folder named `<csv-name>_media`. Copy the **files inside that folder** directly into Anki's `collection.media` folder (no subfolder), then import the CSV, map `audio` to an Audio field, and enable **Allow HTML**. Put `{{Audio}}` on the card template. Anki's audio field uses the filename, not a filesystem path.

## Run this checkout

The Python 3.12 environment is already installed here:

```sh
cd /Users/liaski01/Documents/code/AnkiVocabBuilder
.venv312/bin/python app.py
```

For a fresh checkout, install Python 3.12 or newer, then create an environment, install requirements, and download the Polish voice:

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m piper.download_voices --download-dir voices pl_PL-gosia-medium
.venv/bin/python app.py
```

You do **not** need to download a Kaikki dataset. The app fetches individual words on demand and caches them in `~/.cache/anki-vocab-builder`. Morfeusz 2 is installed via pip and runs locally. If Morfeusz cannot be installed, install `PySide6-Essentials` alone: Kaikki lookups still work, and the status says Morfeusz is unavailable.

Try `pisać`, `napisać` (Verb), and `dom` (Noun). Review the export list before importing into Anki. Select one or more rows and click **Remove selected** to omit them from the next CSV export. Both CSV formats start with `english` (the selected Kaikki gloss), `polish` (the reviewed infinitive or nominative singular), and `type` (`verb` or `noun`). Verb columns then include `infinitive`, `aspect` (`perfective` or `imperfective`), `ja`, `ty`, and `aspect_partner`. Noun columns then include `gender`, `nominative_singular`, `nominative_plural`, `genitive_singular`, and `genitive_plural`. If your export list has both types, the app writes separate `_verbs.csv` and `_nouns.csv` files so each has only its own fields. Create matching Anki note types, or map the CSV columns during import. Kaikki may return multiple entries for one spelling; choose the appropriate entry in the dropdown.

Data: Kaikki / Wiktextract, extracted from English Wiktionary. See each row's source URL and the dataset's attribution terms.
