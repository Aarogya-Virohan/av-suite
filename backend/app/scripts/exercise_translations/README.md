# Translated exercise texts

One file per language: `<lang>.jsonl` (`hi.jsonl`), loaded with `python -m app.scripts.load_exercise_translations` (see the top of that file). The code is one of `app/i18n/registry.json`, never `en`. The files are made by a tool, not by hand.

One line is one exercise, a JSON object with exactly these fields:

| Field | |
|---|---|
| `id` | The exercise's id in the database |
| `bank_key` | Its id in the exercise bank, or `null`. Only for people who read the file |
| `title` | The translated name. Never empty |
| `description` | The translated instructions, or `null` when the English has none |
| `source_hash` | Fingerprint of the English texts it was made from (`app/services/exercise_text_hash.py`) |
| `model` | What made the translation. Not stored |

When the English text of an exercise changes, its translation no longer fits: the PDF prints English again until a new translation is loaded.
