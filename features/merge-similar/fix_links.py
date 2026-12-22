#!/usr/bin/env python3
"""Separate the WR / GT-es / GT-en links on the back of the Spanish cards.

The labels sat on their own lines inside the links ("<a ...>\\nGT-es\\n</a>"),
so the space after each label was part of the link and the underlines ran
together ("GT-es GT-en" looked like one link). This puts each label tight
inside its link and separates the links with two non-breaking spaces.

Dry run (default): changes a snapshot copy in dryrun/ (next to this script) and prints the result.
    .venv/bin/python features/merge-similar/fix_links.py
Real run: Anki must be closed; backs up to backups/ (next to this script) first.
    .venv/bin/python features/merge-similar/fix_links.py --apply
Only the back template of the note type changes; no notes or cards.
"""

import argparse
import datetime
import shutil
import sys
from pathlib import Path

from anki.collection import Collection

from merge import HERE, NOTETYPE, PROFILE, anki_is_running, snapshot

GAP = "&nbsp;&nbsp;"
REPLACEMENTS = [
    ('>WR</a>\n<a class="lookup-gt-es"', f'>WR</a>{GAP}<a class="lookup-gt-es"'),
    ('&op=translate">\nGT-es\n</a>\n<a class="lookup-gt-en"', f'&op=translate">GT-es</a>{GAP}<a class="lookup-gt-en"'),
    ('&op=translate">\nGT-en\n</a>', '&op=translate">GT-en</a>'),
]


def fix(col_path):
    col = Collection(str(col_path))
    try:
        nt = col.models.by_name(NOTETYPE)
        old = nt["tmpls"][0]["afmt"]
        new = old
        for before, after in REPLACEMENTS:
            if new.count(after):
                continue  # already fixed
            if new.count(before) != 1:
                sys.exit(f"Expected exactly one {before!r} in the back template; nothing changed.")
            new = new.replace(before, after)
        if new != old:
            nt["tmpls"][0]["afmt"] = new
            col.models.update_dict(nt)
        start = new.find('<a class="lookup-wr"')
        return old != new, new[start:new.find("{{Tags}}", start)]
    finally:
        col.close()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--profile", type=Path, default=PROFILE)
    args = ap.parse_args()
    live = args.profile / "collection.anki2"

    if args.apply and anki_is_running():
        sys.exit("Anki is running. Quit Anki, then try again.")
    copy = HERE / "dryrun" / "collection.anki2"
    snapshot(live, copy)
    changed, snippet = fix(copy)
    print("Links section after the fix:\n" + snippet)
    if not args.apply:
        print("Dry run only; the real collection was not changed." if changed else "Already fixed.")
        return
    if not changed:
        print("Already fixed; nothing to do.")
        return
    backup_dir = HERE / "backups" / datetime.datetime.now().strftime("%Y%m%d-%H%M%S-fix-links")
    backup_dir.mkdir(parents=True)
    for p in args.profile.glob("collection.anki2*"):
        shutil.copy2(p, backup_dir / p.name)
    print(f"Backup saved to {backup_dir}")
    fix(live)
    print("Applied. Open Anki and check a card, then sync.")


if __name__ == "__main__":
    main()
