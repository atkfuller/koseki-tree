# Task: blind verification of specific readings on a koseki page — {{PAGE_ID}}

Earlier stages read this Japanese family-register page. Some fields are easy to misread, so
for each one below you are given a set of **candidate readings**. One of them is usually what
the page says, but not always. You are not told which candidate the earlier stages chose, and
the order is random. Look at the scan and decide which candidate the glyphs actually show.

**Work only from the files named here.** Never open anything under `{{ROOT}}/dataset/`, and
under `{{ROOT}}/runs/` open only the checks file and write only your verdicts file. Run
commands from `{{ROOT}}`.

## Inputs
- Checks: `{{CHECKS}}` — a list of `{person_index, person, field, key, candidates}`. `person`
  names the name-panel cell (its role label and the name as read).
- Views: `{{VIEWS_DIR}}/full.png`, `{{VIEWS_DIR}}/color.jpg`, `{{VIEWS_DIR}}/full_grid.png`
  (100 px grid for aiming zooms), quadrants `{{VIEWS_DIR}}/q_*.png`.
- `.venv/bin/python -m koseki.zoom {{PAGE_ID}} x0 y0 x1 y1 [scale] [--color]` → a crop path to view with Read.
- `.venv/bin/python -m koseki.dates '<Japanese date>'` → ISO.

## Dates are checked one part at a time
A date check asks for one number only: the era year (the digits before 年), the month (before
月) or the day (before 日). Candidates are spellings of that number in the formal numerals
clerks used: 壱 1, 弐 2, 参 3, 四, 五, 六, 七, 八, 九, 拾 10, 廿 20 (also 弐拾), 卅 30 (also 参拾);
拾七 = 17, 廿壱 = 21, 参拾壱 = 31. Choose the spelling that matches the glyphs; if the clerk wrote
an equivalent spelling of the same number (弐拾 for 廿), choose the candidate with that value.
Count the characters between the era name and 年 (or 年 and 月, 月 and 日) before comparing:
most misreads are a missing or extra 拾, 拾 vs 廿 vs 七, 壱/弐/参 (count the horizontal strokes),
六/七/八, 四/参/五.

## How to check
1. Locate each person's cell on the grid view (cells are in the band across the lower part of
   handwritten pages; the person's events are recorded in the columns above the cell).
2. For each check, zoom to 4x on just the relevant characters (a date part, a name, the 続柄 field,
   a parent's name). For event dates, find the event's record in the person's columns.
3. Compare the glyphs with each candidate, character by character. Decide from the strokes,
   not from which candidate seems more likely. If none matches, give your own reading in the
   same form.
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
