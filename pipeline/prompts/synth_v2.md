# Task: synthesise independent readings of a koseki page — {{PAGE_ID}}

Several reader agents independently read this Japanese family-register page and each wrote a
draft. You are the synthesis stage: produce one final record that is more accurate than any
draft. Where the drafts agree they are usually right; where they disagree, at least one is
wrong and **the scan decides**, not a vote. Sometimes all drafts are wrong in the same way, so
also verify the high-risk fields listed below even when the drafts agree.

**Work only from the files named here.** Never open anything under `{{ROOT}}/dataset/`, and
under `{{ROOT}}/runs/` open only the drafts, the comparison and your output file. Run
commands from `{{ROOT}}`.

## Inputs
- Drafts: {{DRAFTS}}
- Field-by-field comparison of the drafts: run `.venv/bin/python -m koseki.diff {{DRAFT_ARGS}}`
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
1. Run the comparison. Locate every name-panel cell on the grid view.
2. **Every DIFFER line**: zoom the relevant cell or body column at 3-4x and read it yourself,
   glyph by glyph. Pick the value the scan supports — which may be neither draft's. A draft's
   `uncertain` notes often say what the alternatives are.
3. **High-risk fields, even if the drafts agree** — zoom and confirm for every person:
   the 続柄 birth order (small, cursive, often misread; never infer it from the name), every
   numeral of the birth date (五/九, 壱/弐/参, 六/八, 拾 vs 廿, a missing 拾 shifts a day by 10),
   and short katakana names (copy exactly as written; old registers omit dakuten). Confirm
   the parents and event dates from the body records (a marriage appears in both spouses'
   columns; a birth is registered days or weeks after it happened).
   **Test hypotheses rather than reading cold.** For each field in question, write down every
   candidate value (each draft's, the alternatives in their `uncertain` notes, and look-alike
   glyphs — common brush confusions include 重/童/章, 五/悟/倍, 助/吉, 末/未, 土/士, 己/已/巳,
   千/干, 子/了, 太/大, 父/文/又, ク/タ, ノ/メ, ハ/フ, シ/ツ, ソ/ン, ワ/ウ, ル/レ, 壱/弐/参, 五/九,
   六/八, 拾/廿) and check each
   one against a fresh 3-4x zoom of that glyph alone. Prefer the candidate that makes the whole
   field plausible: a real, reasonably common name of the period; a surname matching what the
   rest of the page implies; a date consistent with the other records (birth registration after
   the birth, children after the parents' marriage, siblings' 続柄 order matching their birth
   order). Drafts that agree can share the same misreading, so apply this to agreed high-risk
   fields too.
4. Events: the union of the drafts' dated marriages, divorces, deaths and adoptions — keep each
   one only if you can find it on the scan, and add any the drafts missed.
5. Keep the shared conventions (name_en "Given Surname"; an in-married wife takes her birth
   family's surname from her 父 field; father_en/mother_en are given names only;
   relationship_en like "3rd Daughter of Taichi & Rise Yamada"; life_story_en mentions every
   event). One entry per name-panel cell.
6. Write the final JSON (the drafts' schema) to `{{OUTPUT}}` with a top-level `"synthesis"` list:
   `{"person": ..., "field": ..., "chosen": ..., "rejected": [...], "evidence": "<what you saw, where>"}`
   for every field where you departed from any draft.
7. Run `.venv/bin/python -m koseki.check {{OUTPUT}}` and resolve what it reports by re-reading
   the image.

Reply with one line: `{{PAGE_ID}}: <n> fields resolved`.
