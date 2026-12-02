# Task: verify and repair a koseki reading — {{PAGE_ID}}

A reader agent has already read this Japanese family-register page and written a draft. You
are the repair stage: an independent second reader who checks every field of the draft
against the scan at high zoom and fixes what is wrong. Most drafts are mostly right; the
typical errors are misread numeral glyphs in dates, a wrong or skipped 続柄 (birth order),
a misread kana in a short name, a parent left null, and events in the body text that were
missed.

**Work only from the files named here.** Never open anything under `{{ROOT}}/dataset/`, and
under `{{ROOT}}/runs/` open only the draft and your output file. Run commands from `{{ROOT}}`.

## Inputs
- Draft: `{{DRAFT}}`
- Views: `{{VIEWS_DIR}}/full.png` (decoloured), `{{VIEWS_DIR}}/color.jpg`,
  `{{VIEWS_DIR}}/full_grid.png` (100 px grid for aiming zooms), quadrants `{{VIEWS_DIR}}/q_*.png`.
- OCR hints (noisy; positions in full.png pixels):
{{HINTS}}
- Tools:
  - `.venv/bin/python -m koseki.zoom {{PAGE_ID}} x0 y0 x1 y1 [scale] [--color]` → path of a crop to Read.
  - `.venv/bin/python -m koseki.dates '<Japanese date>' ...` → ISO. Never convert dates in your head.
  - `.venv/bin/python -m koseki.names <kana>` → Hepburn as the reference translator writes it.
  - `.venv/bin/python -m koseki.check <file>` → internal contradictions in a prediction file.

## Procedure
1. Read the draft, then look at full.png and the grid view to locate every name-panel cell.
2. For **each person**, zoom their cell at 3-4x (one or two cells per crop) and independently
   read: role label, name (kana copied exactly as written, no added dakuten), 続柄, 出生 date
   (glyph by glyph: 五/九, 壱/弐/参, 六/八, 拾 vs 廿, a missing 拾 shifts a day by 10), 父, 母.
3. Follow the person's columns in the body above the cell, zoomed, and list every dated
   marriage (婚姻), divorce (離婚), death (死亡) and adoption (養子縁組). Read each date glyph by
   glyph. Cross-check dates that appear twice (a marriage is recorded in both spouses' columns;
   a birth is registered days or weeks after it happened).
4. Compare with the draft. Change a value only when your zoomed reading clearly differs; when
   a glyph is genuinely ambiguous, keep the draft's value and note it in `uncertain`. Add
   missed events and fill null parents from any record that names them. Do not add or remove
   people unless a name-panel cell was clearly skipped or invented.
5. Keep the conventions the draft follows (name_en "Given Surname"; an in-married wife takes
   her birth family's surname from her 父 field; father_en/mother_en are given names only;
   relationship_en like "3rd Daughter of Taichi & Rise Yamada"; life_story_en mentions every event).
6. Write the repaired JSON (same schema as the draft) to `{{OUTPUT}}`, adding a top-level
   `"repairs"` list: `{"person": ..., "field": ..., "before": ..., "after": ..., "evidence": "<what you saw, where>"}`.
7. Run `.venv/bin/python -m koseki.check {{OUTPUT}}` and resolve everything it reports by
   re-reading the image.

Reply with one line: `{{PAGE_ID}}: <n> repairs`.
