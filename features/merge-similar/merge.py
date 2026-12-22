#!/usr/bin/env python3
"""Merge the word families listed in SIMILAR.md into one note each (see PLAN.md).

Dry run (default):
    .venv/bin/python features/merge-similar/merge.py
  Takes a consistent snapshot of the live collection into dryrun/ (next to this script), runs the
  whole merge on that copy, and writes MERGE_PREVIEW.md. The real collection is
  only read, never written. Anki can stay open.

Real run:
    .venv/bin/python features/merge-similar/merge.py --apply
  Refuses to run while Anki is open. Backs the collection up into backups/ (next to this script),
  then runs the same merge on the real collection.
"""

import argparse
import datetime
import html
import re
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path

from anki.collection import Collection

HERE = Path(__file__).resolve().parent
PROFILE = Path.home() / "Library/Application Support/Anki2/John"
DECK = "Spanish"
NOTETYPE = "A Frequency Dictionary of Spanish"
MERGED_DECK = "Unused::Merged"

SLASH_FIELDS = ["Word", "Rank", "Part-of-Speech", "Freq"]
BR_FIELDS = ["Definition", "Spanish", "English", "Mnenomic", "Similar"]
LINK_FIELDS = ["CompareLink1", "CompareLink2"]
ALL_FIELDS = SLASH_FIELDS + BR_FIELDS + LINK_FIELDS

WORD_FIXES = {
    "iqualar": "igualar",
    "iqualito": "igualito",
    "ruiquísimo": "riquísimo",
    "antiquisímo": "antiquísimo",
    "corredor (3)": "corredor",
}
POS_FIXES = {"adjective": "adj", "verb": "v", "noun": "n", "adverb": "adv"}
CATEGORY_ORDER = {"verb": 0, "adj": 1, "noun": 2, "adv": 3, "other": 4}
SUSPENDED = -1

# Card attributes copied from the most-advanced active card onto the main card.
SCHED_ATTRS = [
    "type", "queue", "due", "ivl", "factor", "reps", "lapses", "left",
    "original_due", "memory_state", "desired_retention", "custom_data",
    "last_review_time",
]

# ---------------------------------------------------------------- template

TEMPLATE_REPLACEMENTS = [
    ('<a href="{{CompareLink1}}">CL1</a>',
     '<span class="cl" data-label="CL1">{{CompareLink1}}</span>'),
    ('<a href="{{CompareLink2}}">CL2</a>',
     '<span class="cl" data-label="CL2">{{CompareLink2}}</span>'),
    ('<a href="https://www.wordreference.com/esen/{{Word}}">',
     '<a class="lookup-wr" href="https://www.wordreference.com/esen/{{text:Word}}">'),
    ('<a href="https://translate.google.com/?sl=es&tl=en&text={{Word}}&op=translate">',
     '<a class="lookup-gt-es" href="https://translate.google.com/?sl=es&tl=en&text={{text:Word}}&op=translate">'),
    ('<a href="https://translate.google.com/?sl=en&tl=es&text={{Definition}}&op=translate">',
     '<a class="lookup-gt-en" href="https://translate.google.com/?sl=en&tl=es&text={{text:Definition}}&op=translate">'),
]

TEMPLATE_SCRIPT = """
<!-- merge.py: lookup links and CompareLinks for merged notes -->
<div id="merge-data" hidden><span class="w">{{text:Word}}</span><span class="d">{{Definition}}</span></div>
<script>
(function () {
  var data = document.getElementById('merge-data');
  if (!data) return;
  var word = data.querySelector('.w').textContent;
  if (word.indexOf(' / ') !== -1) {
    // Merged note: look up only the first word and the first definition.
    var first = word.split(' / ')[0].trim();
    var tmp = document.createElement('div');
    tmp.innerHTML = data.querySelector('.d').innerHTML.split(/<br\\s*\\/?>/i)[0];
    var def = tmp.textContent.replace(/^[^:]{1,20}:\\s*/, '').trim();
    var gt = 'https://translate.google.com/?op=translate&';
    document.querySelectorAll('a.lookup-wr').forEach(function (a) {
      a.href = 'https://www.wordreference.com/esen/' + encodeURIComponent(first);
    });
    document.querySelectorAll('a.lookup-gt-es').forEach(function (a) {
      a.href = gt + 'sl=es&tl=en&text=' + encodeURIComponent(first);
    });
    document.querySelectorAll('a.lookup-gt-en').forEach(function (a) {
      a.href = gt + 'sl=en&tl=es&text=' + encodeURIComponent(def);
    });
  }
  // A bare URL becomes a "CL1"/"CL2" link, as before. Labeled links stay as they are.
  document.querySelectorAll('span.cl').forEach(function (el) {
    if (el.querySelector('a')) return;
    var url = el.textContent.trim();
    if (!url) return;
    var a = document.createElement('a');
    a.href = url;
    a.textContent = el.getAttribute('data-label');
    el.textContent = '';
    el.appendChild(a);
  });
})();
</script>
"""


def new_back_template(old):
    if "merge-data" in old:
        return old  # already applied
    new = old
    for before, after in TEMPLATE_REPLACEMENTS:
        if new.count(before) != 1:
            sys.exit(f"Back template: expected exactly one {before!r}; stopping.")
        new = new.replace(before, after)
    return new + TEMPLATE_SCRIPT


# ---------------------------------------------------------------- helpers

def clean_value(s):
    """Trim whitespace, &nbsp; and line breaks from both ends."""
    junk = r"(?:\s|&nbsp;|<br\s*/?>)+"
    return re.sub(rf"^{junk}|{junk}$", "", s or "")


def match_word(raw):
    """The Word field as plain text, with typo fixes, for matching SIMILAR.md."""
    text = html.unescape(re.sub(r"<[^>]+>", "", raw)).replace("\xa0", " ").strip()
    return WORD_FIXES.get(text, text)


def fix_word(raw):
    value = clean_value(raw)
    return WORD_FIXES.get(value, value)


def normalize_pos(raw):
    tokens = [t for t in re.split(r"\s*/\s*", clean_value(raw).strip()) if t]
    return "/".join(POS_FIXES.get(t.lower(), t) for t in tokens)


def category(pos):
    tokens = [t.lower() for t in pos.split("/")]
    if "v" in tokens:
        return "verb"
    t = tokens[0] if tokens else ""
    if t.startswith("adj"):
        return "adj"
    if t.startswith("adv"):
        return "adv"
    if t.startswith("n") and t != "num":
        return "noun"
    return "other"


def rank_number(raw):
    digits = re.sub(r"\D", "", raw or "")
    return int(digits) if digits else 10**9


def link_url(raw):
    value = clean_value(raw)
    m = re.search(r'href="([^"]+)"', value)
    return html.unescape(m.group(1)) if m else value


def prefix_line(pos, value):
    if value.lower().startswith("<div>"):
        return f"<div>{pos}: {value[5:]}"
    return f"{pos}: {value}"


def parse_similar(path):
    rows, in_table = [], False
    for line in path.read_text().splitlines():
        if line.startswith("|---"):
            in_table = True
            continue
        if not (in_table and line.startswith("|")):
            continue
        words = []
        for cell in line.strip().strip("|").split("|"):
            for w in cell.split(","):
                w = w.strip()
                if w and w not in words:
                    words.append(w)
        if words:
            rows.append(words)
    return rows


def anki_is_running():
    return subprocess.run(["pgrep", "-x", "Anki"], capture_output=True).returncode == 0


def md(value):
    """A field value as an inline-code table cell."""
    value = (value or "").replace("\n", " ").replace("|", "\\|").replace("`", "'")
    return f"`{value}`" if value else ""


# ---------------------------------------------------------------- merge

class Member:
    def __init__(self, note, card):
        self.note, self.card = note, card
        self.word = fix_word(note["Word"])
        self.pos = normalize_pos(note["Part-of-Speech"])
        self.cat = category(self.pos)
        self.rank = rank_number(note["Rank"])
        self.fields = {f: clean_value(note[f]) for f in ALL_FIELDS}

    def sort_key(self):
        return (CATEGORY_ORDER[self.cat], self.rank)

    def describe(self):
        c = self.card
        state = "suspended" if c.queue == SUSPENDED else "active"
        kind = {0: "new", 1: "learning", 2: "review", 3: "relearning"}.get(c.type, c.type)
        return f"{self.word} ({self.pos}, rank {self.rank}, {kind}, {state}, ivl {c.ivl}d)"


def merged_fields(members):
    out = {}
    for f in SLASH_FIELDS:
        vals = []
        for m in members:
            v = {"Word": m.word, "Part-of-Speech": m.pos}.get(f, m.fields[f])
            vals.append(v or "–")
        out[f] = " / ".join(vals)
    for f in BR_FIELDS:
        out[f] = "<br>".join(prefix_line(m.pos, m.fields[f]) for m in members if m.fields[f])
    for f in LINK_FIELDS:
        out[f] = "<br/>".join(
            f'<a href="{html.escape(link_url(m.fields[f]))}">{html.escape(m.pos)} - {html.escape(m.word)}</a>'
            for m in members if m.fields[f])
    return out


def run(col_path, preview_path, mode):
    col = Collection(str(col_path))
    report, problems = [], []
    try:
        deck_id = col.decks.id_for_name(DECK)
        nt = col.models.by_name(NOTETYPE)
        if not deck_id or not nt:
            sys.exit("Could not find the Spanish deck or its note type; stopping.")
        missing = [f for f in ALL_FIELDS if f not in col.models.field_names(nt)]
        if missing:
            sys.exit(f"Note type is missing fields {missing}; stopping.")

        nids = col.find_notes(f"did:{deck_id} mid:{nt['id']}")
        total_before = col.note_count()
        members_by_nid, by_word = {}, {}
        for nid in nids:
            note = col.get_note(nid)
            cards = note.cards()
            if len(cards) != 1 or cards[0].did != deck_id:
                sys.exit(f"Note {nid} ({note['Word']!r}) has unexpected cards; stopping.")
            members_by_nid[nid] = Member(note, cards[0])
            by_word.setdefault(match_word(note["Word"]), []).append(nid)

        # Families from SIMILAR.md -> notes.
        families, used, unknown = [], {}, []
        for words in parse_similar(HERE / "SIMILAR.md"):
            fam = []
            for w in words:
                if w not in by_word:
                    unknown.append(w)
                    continue
                for nid in by_word[w]:
                    if nid in used:
                        sys.exit(f"Note {w!r} is in two families ({used[nid]} and {words}); stopping.")
                    used[nid] = words
                    fam.append(members_by_nid[nid])
            if len(fam) >= 2:
                families.append(sorted(fam, key=Member.sort_key))
            else:
                problems.append(f"Row {words} matches fewer than 2 notes; skipped.")
        if unknown:
            problems.append(f"Words in SIMILAR.md not found in the deck: {', '.join(unknown)}")

        moved = sum(len(f) - 1 for f in families)
        merged_nids = {m.note.id for f in families for m in f}

        # Typo fixes and POS normalization for notes that are not merged.
        cleaned = []
        for nid, m in members_by_nid.items():
            if nid in merged_nids:
                continue
            word, pos = fix_word(m.note["Word"]), m.pos
            if word != clean_value(m.note["Word"]) or pos != m.note["Part-of-Speech"]:
                cleaned.append((m.note["Word"], m.note["Part-of-Speech"], word, pos))
                if word != clean_value(m.note["Word"]):
                    m.note["Word"] = word
                m.note["Part-of-Speech"] = pos
                col.update_note(m.note)

        merged_deck = col.decks.id(MERGED_DECK)
        family_reports = []
        for fam in families:
            main, others = fam[0], fam[1:]
            values = merged_fields(fam)
            for f, v in values.items():
                main.note[f] = v
            for m in fam:
                for t in m.note.tags:
                    if t not in main.note.tags:
                        main.note.tags.append(t)
            main.note.tags.append("merged")
            col.update_note(main.note)

            active = [m for m in fam if m.card.queue != SUSPENDED]
            source = max(active, key=lambda m: (m.card.ivl, m.card.type == 2, m is main), default=None)
            if source is not None and source is not main:
                for a in SCHED_ATTRS:
                    if hasattr(source.card, a):
                        setattr(main.card, a, getattr(source.card, a))
                col.update_card(main.card)

            tag = "merged-into-" + re.sub(r"\s+", "_", main.word)
            for m in others:
                m.note.tags.append(tag)
                col.update_note(m.note)
            other_cids = [m.card.id for m in others]
            col.set_deck(other_cids, merged_deck)
            col.sched.suspend_cards(other_cids)
            family_reports.append((main, fam, source, values))

        # Back template.
        nt = col.models.get(nt["id"])
        old_afmt = nt["tmpls"][0]["afmt"]
        nt["tmpls"][0]["afmt"] = new_back_template(old_afmt)
        col.models.update_dict(nt)

        # Checks after the merge.
        kept_after = len(col.find_notes(f"did:{deck_id} mid:{nt['id']}"))
        in_merged = len(col.find_notes(f'"deck:{MERGED_DECK}"'))
        checks = [
            ("Notes in Spanish deck before", len(nids), len(nids)),
            ("Notes folded in", moved, in_merged),
            ("Notes in Spanish deck after", len(nids) - moved, kept_after),
            ("Total notes in collection (nothing deleted)", total_before, col.note_count()),
        ]
        failed = [c for c in checks if c[1] != c[2]]

        samples = []
        for word in ["espantar", "ser", "activar", "agradecer"]:
            for main, *_ in family_reports:
                if main.word == word:
                    samples.append((word, main.card))
        for main, *_ in family_reports:
            if "href" in main.note["CompareLink1"]:
                samples.append((main.word + " (CompareLink)", main.card))
                break
        rendered = [(w, col.get_card(c.id).answer()) for w, c in samples]
    finally:
        col.close()

    # ------------------------------------------------------------ report
    r = report.append
    title = "Merge preview (dry run on a copy)" if mode == "dry" else "Merge report (applied)"
    r(f"# {title}\n")
    r(f"Generated {datetime.datetime.now():%Y-%m-%d %H:%M} by `merge.py`. "
      + ("The real collection was not changed." if mode == "dry" else f"Collection: `{col_path}`") + "\n")
    r("## Checks\n")
    r("| Check | Expected | Actual | |\n|---|---|---|---|")
    for name, exp, act in checks:
        r(f"| {name} | {exp:,} | {act:,} | {'OK' if exp == act else '**MISMATCH**'} |")
    r(f"\n- Families merged: {len(families):,}")
    r(f"- Families whose scheduling comes from a sibling card: "
      f"{sum(1 for main, _, src, _ in family_reports if src is not None and src is not main):,}")
    r(f"- Families where every card is suspended: "
      f"{sum(1 for _, _, src, _ in family_reports if src is None):,}")
    r(f"- Unmerged notes with a typo or part-of-speech fix: {len(cleaned):,}\n")
    if problems:
        r("## Warnings\n")
        r("\n".join(f"- {p}" for p in problems) + "\n")
    r("## Back template\n")
    r("### Before\n\n```html\n" + old_afmt + "\n```\n")
    r("### After\n\n```html\n" + new_back_template(old_afmt) + "\n```\n")
    r("## Sample rendered backs\n")
    for w, a in rendered:
        r(f"### {w}\n\n```html\n{a}\n```\n")
    r("## Typo and part-of-speech fixes (unmerged notes)\n")
    r("| Word before | POS before | Word after | POS after |\n|---|---|---|---|")
    for wb, pb, wa, pa in cleaned:
        r(f"| {md(wb)} | {md(pb)} | {md(wa)} | {md(pa)} |")
    r("\n## Families\n")
    for main, fam, source, values in sorted(family_reports, key=lambda x: x[0].word.lower()):
        r(f"### {main.word}\n")
        r("Members, in merged order:\n")
        for m in fam:
            r(f"- {'**main** ' if m is main else ''}{m.describe()}")
        if source is None:
            r("\nScheduling: every card is suspended, so the main card keeps its own.\n")
        elif source is main:
            r("\nScheduling: the main card's own.\n")
        else:
            r(f"\nScheduling: copied from **{source.word}** ({source.pos}, ivl {source.card.ivl}d).\n")
        r("| Field | Before (main) | After |\n|---|---|---|")
        for f in ALL_FIELDS:
            before = main.fields[f]
            if before or values[f]:
                r(f"| {f} | {md(before)} | {md(values[f])} |")
        r("")
    preview_path.write_text("\n".join(report) + "\n")
    return failed


def snapshot(src, dst):
    """Consistent read-only copy of a live SQLite database (Anki may be open)."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    for p in dst.parent.glob(dst.name + "*"):
        p.unlink()
    source = sqlite3.connect(f"file:{src}?mode=ro", uri=True)
    target = sqlite3.connect(dst)
    with target:
        source.backup(target)
    source.close()
    target.close()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--apply", action="store_true", help="merge the real collection (Anki must be closed)")
    ap.add_argument("--profile", type=Path, default=PROFILE, help="Anki profile folder")
    args = ap.parse_args()
    live = args.profile / "collection.anki2"

    if not args.apply:
        copy = HERE / "dryrun" / "collection.anki2"
        snapshot(live, copy)
        failed = run(copy, HERE / "MERGE_PREVIEW.md", "dry")
        print(f"Dry run finished on {copy}. See MERGE_PREVIEW.md.")
    else:
        if anki_is_running():
            sys.exit("Anki is running. Sync, quit Anki, then try again.")
        copy = HERE / "dryrun" / "collection.anki2"
        snapshot(live, copy)
        if run(copy, HERE / "MERGE_PREVIEW.md", "dry"):
            sys.exit("Dry run checks failed; nothing applied. See MERGE_PREVIEW.md.")
        stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        backup_dir = HERE / "backups" / stamp
        backup_dir.mkdir(parents=True)
        for p in args.profile.glob("collection.anki2*"):
            shutil.copy2(p, backup_dir / p.name)
        print(f"Backup saved to {backup_dir}")
        failed = run(live, HERE / f"MERGE_REPORT-{stamp}.md", "apply")
        print("Merge applied. See the MERGE_REPORT file. Open Anki, spot-check, then sync.")

    if failed:
        print("CHECKS FAILED:", failed)
        sys.exit(1)


if __name__ == "__main__":
    main()
