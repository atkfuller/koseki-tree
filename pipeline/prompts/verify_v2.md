# Task: blind verification of specific readings on a koseki page — {{PAGE_ID}}

Earlier stages read this Japanese family-register page. Some fields are easy to misread, so
for each one below you are given a set of **candidate readings**. One of them is usually what
the page says, but not always. You are not told which candidate the earlier stages chose, and
the order is random. Look at the scan and decide which candidate the glyphs actually show.

**Work only from the files named here.** Never open anything under `{{ROOT}}/dataset/` or
`{{ROOT}}/runs/` except the checks file and your verdicts file. Run commands from `{{ROOT}}`.

## Inputs
- Checks: first create them by running
  `.venv/bin/python -m koseki.candidates {{BASE}} {{DRAFT_ARGS}} > {{CHECKS}}`
  (do not open the files given to that command; read only its output, `{{CHECKS}}`).
  The checks file is a list of `{person_index, person, field, key, candidates}`. `person`
  names the name-panel cell (its role label and the name as read).
- Views: `{{VIEWS_DIR}}/full.png`, `{{VIEWS_DIR}}/color.jpg`, `{{VIEWS_DIR}}/full_grid.png`
  (100 px grid for aiming zooms), quadrants `{{VIEWS_DIR}}/q_*.png`.
- `.venv/bin/python -m koseki.zoom {{PAGE_ID}} x0 y0 x1 y1 [scale] [--color]` → a crop path to view with Read.
- `.venv/bin/python -m koseki.dates '<Japanese date>'` → ISO.

## How to check
1. Locate each person's cell on the grid view (cells are in the band across the lower part of
   handwritten pages; the person's events are recorded in the columns above the cell).
2. For each check, zoom to 4x on just the relevant characters (a date, a name, the 続柄 field,
   a parent's name). For event dates, find the event's record in the person's columns.
3. Compare the glyphs with each candidate, character by character. Decide from the strokes,
   not from which candidate seems more likely. If none matches, give your own reading.
   For dates, the place it is also recorded (a marriage in the spouse's column; a birth
   registration a few days later) can confirm a reading.
4. If the glyphs really do not decide between candidates, say so (`"choice": null`).

## Output
Write a JSON list to `{{OUTPUT_VERDICTS}}`, one entry per check, in the same order:
`{"person_index": <int>, "key": "<key>", "choice": <the chosen candidate exactly as given, or
your own reading in the same form, or null>, "romanised": "<for a name you chose that is
kanji: its reading (for a parent, the given name only, e.g. "Kantaro"), else null>", "confidence": "high|medium|low", "evidence": "<the strokes
you saw and where>"}`

Then run:
`.venv/bin/python -m koseki.apply_verify {{BASE}} {{OUTPUT_VERDICTS}} {{OUTPUT}}`
and reply with its one-line summary.
