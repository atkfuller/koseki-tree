# Task: re-read readings that cannot all be right — {{UNIT}}

A family tree was built from the translations of these koseki pages, and age / date checks
found the problems below: readings that cannot all be true together (a mother aged 9 at a
birth, a 2nd son born before the 1st ...). Usually one character was misread: a numeral
(拾 / 廿 / 七, 壱 / 弐 / 参, 六 / 八, a dropped or extra 拾) or the birth order in the 続柄 field.
Sometimes the register really says something unusual (an adoption, a late registration, a
clerk's own mistake); then the reading stays as it is.

**Work only from the files named here.** Never open anything under `{{ROOT}}/dataset/`, and
under `{{ROOT}}/runs/` open only `{{PROBLEMS}}` and the page files it names, and write only
`{{OUT}}`. Run commands from `{{ROOT}}`.

## Inputs
- Problems: `{{PROBLEMS}}` — each with a plain-English `message` and the `fields` involved:
  `record` (`<page_id>#<cell>`, cells counted from 1 in that page's `people` list), `person`,
  `field`, `key`, and the current reading (`ja`, `iso`).
- Page translations, for context (where on the page the person and the event are):
  `{{BASE_DIR}}/<page_id>.json`.
- Page views: `{{VIEWS_ROOT}}/<page_id>/full.png`, `full_grid.png` (100 px grid), `color.jpg`, `q_*.png`.
- `.venv/bin/python -m koseki.zoom <page_id> x0 y0 x1 y1 [scale] [--color]` → a crop to view with Read.
- `.venv/bin/python -m koseki.dates '<Japanese date>'` → ISO (era + daiji numerals).
- `.venv/bin/python -m koseki.candidates parts '<Japanese date>'` → for the era year, month and
  day, the numbers one character away from what was read: the likely misreadings to test.

## For each problem
1. Find every field involved on its page and zoom to 4x on just those characters. For a date,
   read the era year, month and day glyph by glyph (count the characters between 年, 月, 日).
   For a birth order, read the 続柄 (長男, 二男, 参女 ...).
2. Test the alternatives: which single reading, if wrong, explains the problem, and do the
   glyphs support the alternative at least as well as the current reading? Other entries for
   the same family (the siblings' dates and orders, the parents' marriage) help decide.
3. Change a reading only if the scan supports the new reading **and** it resolves the problem.
   Never change a reading just to make the numbers fit. If nothing is clearly misread, leave it
   and say what the register appears to say.

## Output
Write `{{OUT}}`:
```json
{"problems": [{"id": "C001", "resolved": true,
  "changes": [{"record": "<page_id>#3", "key": "birth_iso", "before_ja": "...", "after_ja": "...",
               "after_iso": "YYYY-MM-DD", "confidence": "high|medium|low", "evidence": "<the strokes you saw and where>"}],
  "explanation": "<one or two plain-English sentences>"}]}
```
For a birth-order change use `"key": "relationship_ja"`, `after_ja` like `四男`, and no `after_iso`.
Leave `changes` empty and `resolved` false when the reading stands. Reply with one line:
`{{UNIT}}: <n> problems, <m> readings changed`.
