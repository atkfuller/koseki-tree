# Task: reconcile register {{REGISTER}} against the whole koseki collection

Every page of this collection (several families' registers, which intermarry) has already been
read and translated one page at a time. The same person usually appears on several pages:
their own register, their parents', their spouse's — often in another family's register. Pages
restate the same facts, so where they disagree at least one page was misread, and an event
recorded on one page is a fact about that person everywhere. Translators of these bundles write
each person's full known life on every page they appear on, so carry facts across.

You are responsible for this register's pages only: {{FOCUS_FILES}}.
The other pages' predictions are context (read-only): `{{BASE_DIR}}/<page_id>.json`.

**Work only from the files named here.** Never open anything under `{{ROOT}}/dataset/`, and
under `{{ROOT}}/runs/` open only `{{BASE_DIR}}` and `{{OUT_DIR}}`. Run commands from `{{ROOT}}`.

## Inputs
- Cross-page report for this register: `{{REPORT}}` (sections 1–5, explained in its headings).
- Page views for any page: `{{VIEWS_ROOT}}/<page_id>/full.png`, `full_grid.png` (100 px grid), `q_*.png`.
- `.venv/bin/python -m koseki.zoom <page_id> x0 y0 x1 y1 [scale] [--color]` → a crop to view with Read.
- `.venv/bin/python -m koseki.dates '<Japanese date>'` → ISO.  `.venv/bin/python -m koseki.check <file>`.

## Procedure
Go through the report item by item. Each item is a lead, not a verdict: the report matches by
name and dates, and it cannot see the glyphs.

1. **Disagreements about the same person** (section 1, and section 2 "possible" matches — first
   decide from birth date, parents and household whether they really are one person; families
   reuse names across generations). Zoom the cell on *each* page involved and decide which
   reading the glyphs support; different clerks and copies are legible in different places, and
   two or three pages agreeing against one is strong evidence if the glyphs allow it. Fix this
   register's pages where they are wrong; leave them if the glyphs genuinely don't decide.
2. **Missing events** (section 1) and **one-sided spouse events** (section 3): if the event is
   genuinely about this person (for spouse events: a marriage or divorce is the same event for
   both spouses, same date), add it to the person on this register's page — `type`, `date_ja`,
   `date_iso`, `spouse_ja`/`spouse_en` where known, `"source_page": "<page_id>"` — and mention it
   in their life_story_en. If the date itself disagrees between pages, resolve it as in step 1.
   An event is added once per person: don't duplicate one already present with the same type
   and a date you have just corrected.
3. **Missing parents** (section 4): first look at the person's own cell — the parent may be
   written there (sometimes faintly, or as a ditto mark 仝/同 meaning "same as above"). If the
   page really leaves it unstated, fill it from the other evidence: the same person's parents on
   another page, or for a child of this household the father's wife at the child's birth date
   (use the father's marriage/divorce dates; a man may have had more than one wife). Record
   `"parent_source": "<page_id or reason>"` on the person.
4. **Sibling-order contradictions** (section 5): re-read the 続柄 of each sibling on this register's
   pages; children of different mothers or a misread birth date also explain them.
5. Change nothing else. Do not add or remove people.

## Output
Write every page of this register (changed or not) to `{{OUT_DIR}}/<page_id>.json`, starting from
its base file and adding a top-level `"bundle_changes"` list:
`{"person": ..., "field": ..., "before": ..., "after": ..., "evidence": "<pages and what you saw>"}`.
Keep `order`, `sex`, `relationship_en`, `name_en`, `father_en`/`mother_en`, `*_iso` consistent
with any `*_ja` you change (dates via koseki.dates). Run koseki.check on each changed page.

Reply with one line: `{{REGISTER}}: <n> changes across <m> pages`.
