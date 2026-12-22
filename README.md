# anki-spanish

Scripts and notes for changing the **Spanish** deck in Anki (the 5,000 most common words, note type *A Frequency Dictionary of Spanish*).

## Layout

```
anki-spanish/
├── README.md            this file
├── requirements.txt     Python dependencies (the anki library, matching the Anki app version)
├── .venv/               shared Python environment (not in git)
└── features/
    └── merge-similar/   one folder per change to the deck
```

Each change gets its own folder under `features/`, with:

- **PLAN.md**: what the change does and the decisions behind it.
- **Scripts**: dry run by default; `--apply` to change the real collection.
- **Generated files**: previews and reports.
  - `dryrun/` holds the snapshot copy the dry run changes.
  - `backups/` holds a copy of the collection taken just before each `--apply`.

## Features

| Folder | Status | What it does |
|---|---|---|
| [`features/merge-similar`](features/merge-similar/PLAN.md) | Applied 2026-12-22 | Merged 796 families of related words (e.g. *espantar / espantoso / espanto*) into one note each, from 5,289 to 4,211 notes. `fix_links.py` then separated the WR / GT-es / GT-en links on the back template. |

`merge.py` was a one-time change. Running it again does nothing useful, because the families in `SIMILAR.md` have already been merged.

## Setup

```sh
/opt/homebrew/bin/python3.13 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

Keep the `anki` version in `requirements.txt` the same as the Anki app (*Anki → About*). If you update the app, update the version here and reinstall.

## Running a script

Run scripts from the project root:

```sh
.venv/bin/python features/<feature>/<script>.py            # dry run on a copy; Anki can be open
.venv/bin/python features/<feature>/<script>.py --apply    # real run
```

Before `--apply`:

1. Sync every device.
2. Quit Anki on this Mac.

The scripts refuse to run `--apply` while Anki is open. They also back the collection up into the feature's `backups/` folder first.

After `--apply`, open Anki, check a few cards, then sync. If Anki asks you to choose between upload and download, choose **Upload**.

## Conventions for new features

- **Never edit the collection directly with SQL.** Use the `anki` library, so changes sync properly to AnkiWeb.
- **Limit every change to the Spanish deck and its note type.** Don't touch anything under `Unused`, including the "Mi Espanol" deck.
- **Prefer moving notes to an `Unused::…` deck and suspending them over deleting them**, so a change can be undone.
- **Undo** by restoring a backup: quit Anki and copy the files from `features/<feature>/backups/<timestamp>/` back into `~/Library/Application Support/Anki2/John/`.
