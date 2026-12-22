# Plan: Merge similar words in the "Spanish" deck

Status: **dry-run script written (`merge.py`).** Nothing in Anki has been changed.

## Scope

- **Deck:** `Spanish` only (5,289 notes, all using the note type *A Frequency Dictionary of Spanish*, one card per note).
- **Not touched:** `Unused::Spanish::Espanol::Mi Espanol` and everything else under `Unused`. "Mi Espanol" uses different note types (*Spanish (Cloze)* and *Spanish*), and the script filters by deck **and** note type.
- **Source of truth:** the word families in `SIMILAR.md`.

## Step 1: Update SIMILAR.md and fix typos

In SIMILAR.md:
- Add **correr / corredor**. It's missing because the card's Word field is `corredor (3)`.
- Add **igualar / igualito**, after the typo fixes below.
- Add a row for each word that has several notes with the same spelling (56 words, such as *ser* nm + v, *poder*, *saber*, *chiquito* ×2). If the word already belongs to a family, its extra note joins that family instead. For example, *claro* (adj and adv) joins *claridad*.

Typos in the Word field, fixed during the merge run:

| Current | Fix |
|---|---|
| iqualar | igualar |
| iqualito | igualito |
| ruiquísimo | riquísimo |
| antiquisímo | antiquísimo |
| corredor (3) | corredor |

**Cleanup in merged notes:**
- Trailing `&nbsp;` and stray spaces are stripped from each value before joining.
- Part-of-speech values are shortened to one style across the whole Spanish deck, not only merged notes: *adjective → adj*, *verb → v*, *noun → n*, *adverb → adv*. Combined values lose their inner spaces (*v / n → v/n*), so ` / ` only ever separates merged words.

## Step 2: Pick the main note for each family

The main note is the one that's kept. The rest are folded into it.

1. The **verb**.
2. If there are several verbs (e.g. *agradar / agradecer*), the **most frequent** one, meaning the lowest Rank number.
3. If there's no verb, the **adjective**, then the noun, then the adverb, then anything else.
4. Any remaining tie (e.g. two *chiquito* adjectives) goes to the most frequent note.

## Step 3: Merge the fields

**Order of values:** main note first. The others follow SIMILAR.md's column order (verb, adjective, noun, adverb, other), most frequent first within a column. Every field uses the same order, so the positions line up across fields.

Example for *espantar*:

**Fields joined with " / "**
- **Word:** `espantar / espantoso / espanto`
- **Rank:** `<rank v> / <rank adj> / <rank nm>`
- **Part-of-Speech:** `v / adj / nm`
- **Freq:** `… / … / …`

An empty value becomes `–` so the positions still line up (about 290 notes have no Freq).

**Fields joined with `<br>`, each line prefixed by its part of speech**
- **Definition:** `v: scare, frighten<br>adj: horrible, awful<br>nm: fright, ghost`
- **Spanish, English, Mnenomic:** same format.
- **Similar:** same format. It often holds multi-line HTML and links, so " / " would be messy.

Empty values are left out. A value that is already multi-line only gets the prefix on its first line.

The field names in Anki are spelled **Rank** and **Mnenomic**, and the script uses those names.

**CompareLink1 / CompareLink2: labeled links.** Each field keeps its own links, and every link in a merged note becomes a labeled anchor tag, separated by `<br/>`:

```
<a href="https://…">v - poder</a><br/><a href="https://…">n - poder</a>
```

- Two notes already have a full `<a href=…>` tag in CompareLink1 instead of a bare URL. The script takes the URL out of the tag.

- Each member's CompareLink1 goes into the merged CompareLink1, and each CompareLink2 into CompareLink2.
- Members with an empty link are skipped.
- Notes that aren't merged keep their bare URLs. The template handles both formats (see step 6).
- Only 79 notes have CL1 and 3 have CL2.

**Tags:** the main note gets every tag from the family, such as `leech` and `Hard`, plus `merged`.

## Step 4: Scheduling

The merged card takes the scheduling of the **most-advanced active (non-suspended) card in the family**, meaning the one with the longest interval. This includes the main card itself.
- **What's copied:** card type, queue, due date, interval, ease, reps, lapses, and the FSRS memory state. FSRS is on: 4,658 cards have memory-state data.
- **If every card in the family is suspended,** the main card keeps its own scheduling and stays suspended.
- **This applies to 97 families,** where the verb is suspended but a sibling is active (e.g. *activar* / *actividad*).
- **Review history:** each card's history stays with its original card. The merged card's Browser history will only show the main card's past reviews. FSRS uses the copied memory state, so scheduling is unaffected.

## Expected counts

| | Notes |
|---|---|
| Spanish deck today | 5,289 |
| Families being merged (SIMILAR.md + same-word duplicates + correr/corredor) | 796 families, covering 1,874 notes |
| Notes folded in and moved to `Unused::Merged` | 1,078 |
| **Spanish deck after the merge** | **4,211** |
| Total notes in the collection | unchanged, 25,435 across all decks (nothing deleted) |

The dry run recomputes these numbers. It stops if they don't add up: 4,211 kept + 1,078 moved = 5,289.

## Step 5: The other notes

Nothing is deleted. Each folded-in note is:
- moved to a new deck, `Unused::Merged`,
- suspended,
- tagged `merged-into-<main word>`.

This keeps their review history and makes the merge reversible. You can delete that deck later.

## Step 6: Card template, JavaScript fix (approved)

The back of the card builds lookup links from whole fields:
- `wordreference.com/esen/{{Word}}` and Google Translate `text={{Word}}` would search for `espantar / espantoso / espanto`.
- `GT-en` uses `{{Definition}}`, which will now contain the `v:` prefixes and `<br>` tags.
- `<a href="{{CompareLink1}}">CL1</a>` would put anchor tags inside an `href`.

**Fix:** edit the back template only. Fields and the note type stay the same, so no full sync is needed.
- **WR and GT-es links:** JavaScript builds them from the first word (the text before ` / `).
- **GT-en link:** JavaScript uses the first definition line, without its `v:` prefix.
- **CompareLink1/2:** the template outputs the field into a container instead of an `href`. JavaScript then wraps a bare URL as `CL1` / `CL2`, the way it looks now. Labeled anchors from a merged note are shown as they are.

The dry run prints the old and new back template side by side. It also checks that no card front uses these fields in a way that breaks; the front only shows Word, Part-of-Speech and Spanish, which is fine.

## How it will be run

1. **Sync every device** (phone, AnkiWeb), then sync and **close Anki** on this Mac. It's running right now, and the collection can't be edited safely while it's open.
2. **Back up:** use *File → Create Backup* in Anki, plus a copy of `collection.anki2` in this folder.
3. **Dry run:** a Python script using the official `anki` library, installed in a venv in this folder, writes:
   - `MERGE_PREVIEW.md`: every family's before and after, the chosen main note, and the scheduling source.
   - **Sanity checks:** each note is used once, no note is outside the Spanish deck or note type, and the note count adds up (4,211 kept + 1,078 moved = 5,289).
   Nothing is written to Anki.
4. **You review the preview.**
5. **Real run:** the same script with `--apply`.
6. **Check:** reopen Anki and spot-check a few merged cards (front and back), such as *espantar*, *ser*, *activar*, *agradecer*, and one with a CompareLink. Then sync.
7. **Undo, if needed:** restore the backup from step 2 (*File → Switch Profile → Open Backup*), or move the notes back out of `Unused::Merged`.

## Notes on your answers

- **Q4 ("highest rank or freq"):** I read this as the **most frequent** word, meaning the lowest Rank number (Rank 1 = most common). If you meant the largest number, tell me and I'll flip it.
- **Earlier suggestion withdrawn:** I'd suggested putting the lowest Rank first in the Rank field. That would break the alignment with Word and Part-of-Speech, so Rank follows the same order as every other field. Sorting by Rank in the Browser will sort by the main note's rank, as text.
