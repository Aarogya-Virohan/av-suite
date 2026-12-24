# Ready lists

One file per condition: `<key>.yaml`, loaded with `python -m app.scripts.load_condition_lists` (see the top of that file). `*.yaml` is ignored by git, so add a new file with `git add -f`.

| Field | |
|---|---|
| `key` | The file name without `.yaml`: small letters, numbers, `-` or `_` |
| `name`, `specialty` | Shown to the clinic. Lists are grouped by `specialty` |
| `order` | Place in the list (default 0), then by name |
| `version` | Whole number from 1. A change is loaded only with a higher version |
| `summary` | Optional |
| `red_flags` | Needed. Always shown before the list can be used |
| `sources` | Optional list of `title`, `organisation`, `year`, `url`; only `title` is needed |
| `phases` | At least one |

Each phase: `order` (from 1), `name`, optional `timing`, `goals`, `start_when`, `move_on_when`, `precautions`, and `items`.

Each item: `bank_id`, `sets` (1 to 20), `reps` (1 to 200), `hold` in seconds (0 to 600, default 0), `frequency`, optional `note` (up to 500 characters, prints on the patient's PDF as written). An exercise done by the therapist needs no dose. `frequency` is one of: Daily, Twice daily, 3 times daily, Every other day, As needed, Once daily.

`red_flags`, `summary`, `goals`, `start_when`, `move_on_when` and `precautions` take a text or a list of points.

A field that is not listed here stops the load. A full example is in `backend/tests/test_condition_lists.py`.
