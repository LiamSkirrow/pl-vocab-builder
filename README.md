# Anki Vocab Builder (prototype)

A small Polish verb, noun, and adjective lookup UI with sentence TTS export. It fetches a word's JSONL record from Kaikki, gets selected inflected forms from Morfeusz 2, generates a Polish WAV pronunciation with Piper, lets you review/edit the result, and exports UTF-8 CSV for Anki. It also imports one-column word lists for batch lookup.

## Batch import

For reflexive verbs, enter the full phrase (for example, `uczyć się`) in the search box or Polish CSV column. The app looks up the base verb, keeps only senses marked reflexive, and exports the full infinitive and `się` forms such as `uczę się` and `uczysz się`. The audio also uses the full phrase.

Choose **Verb**, **Noun**, or **Adjective**, then click **Import CSV…**. The UTF-8 CSV may contain one Polish-word column or two columns: Polish word first, English translation second. Headers such as `Polish` or `Polish,English` are optional. Blank rows and exact duplicate rows are skipped; two rows with the same Polish word but different translations are kept. Two-column rows need a non-empty English translation.

For one-column files, the importer uses the first Wiktionary definition by default. This is dictionary order, not a frequency ranking. Tick **Review definitions during CSV import** to inspect every word instead. For two-column files, the supplied English translation is used; the review setting is ignored, while the relevant forms and audio are still looked up. For verbs, the output English field gains ` (perfective)` or ` (imperfective)` based on the looked-up Polish verb. If aspect cannot be determined, the word is reported instead of receiving a guess. Noun and adjective translations are unchanged. In the review dialog, select one meaning or several to combine their English text with commas, then click **Add selected**. **Review later** leaves the remaining words in the Review meanings queue. Words without a matching definition are reported and are not added. When merging meanings from different entries, the inflected forms come from the first selected entry.

## Sentence audio

Choose **Sentence** in the entry type menu. Enter a Polish sentence and its English translation, then click **Generate audio** and **Add to list**. This mode generates audio for the entire Polish sentence without a dictionary lookup.

For batch input, choose **Sentence** and import a UTF-8 CSV with exactly two columns: Polish sentence first, English translation second. A `Polish,English` header is optional. Each successful row is added to the export list with its supplied translation unchanged. Failed audio generations are reported and omitted. Sentence export contains only `english`, `polish`, and `audio`; the audio cell uses Anki's `[sound:filename.wav]` format. WAV files go into the usual `<csv-name>_media` folder beside the exported CSV.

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

Try `pisać`, `napisać` (Verb), `dom` (Noun), and `dobry` or `ładny` (Adjective). Review the export list before importing into Anki. Select one or more rows and click **Remove selected** to omit them from the next CSV export. Each CSV format starts with `english` (the selected Kaikki gloss or supplied translation, with aspect added for two-column verbs), `polish` (the reviewed headword), and `type` (`verb`, `noun`, or `adjective`). Verb columns then include `infinitive`, `aspect` (`perfective` or `imperfective`), `ja`, `ty`, and `aspect_partner`. Noun columns then include `gender`, `nominative_singular`, `nominative_plural`, `genitive_singular`, and `genitive_plural`. Adjective columns include `positive`, `nominative_plural_masculine_personal`, `comparative`, and `superlative` from Kaikki; missing forms remain blank. If your export list has multiple types, the app writes separate `_verbs.csv`, `_nouns.csv`, or `_adjectives.csv` files as needed, each with its own fields. Create matching Anki note types, or map the CSV columns during import. Kaikki may return multiple entries for one spelling; choose the appropriate entry in the dropdown.

Data: Kaikki / Wiktextract, extracted from English Wiktionary. See each row's source URL and the dataset's attribution terms.
