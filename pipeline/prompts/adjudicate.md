# Task: check a translator's statements against a koseki scan — {{PAGE_ID}}

A human translator turned this Japanese family-register page into an English table. Some of
the table's statements may be wrong (typos, copy-paste from another page, misread dates). You
check specific statements against the scan. Be a careful, conservative examiner: the
translator is right unless the scan clearly shows otherwise.

Never open anything under `{{ROOT}}/dataset/` or `{{ROOT}}/runs/`. Work from `{{ROOT}}`.

## Inputs
- Page views: `{{VIEWS_DIR}}/full.png` (decoloured), `{{VIEWS_DIR}}/color.jpg`,
  `{{VIEWS_DIR}}/full_grid.png` (100 px coordinate grid), zoomed quadrants `{{VIEWS_DIR}}/q_*.png`.
- Zoom: `.venv/bin/python -m koseki.zoom {{PAGE_ID}} x0 y0 x1 y1 [scale] [--color]` prints the
  path of a crop to view with Read. Zoom to 3-4x on every cell and date you judge.
- Dates: `.venv/bin/python -m koseki.dates '<Japanese date>'` converts era/daiji dates to ISO.
- Statements to check: `{{DISPUTES}}` — a list of `{row, person, field, translator_says}`.

Page layout: handwritten registers are vertical, read right to left. The bottom band has one
cell per person (role such as 戸主/妻/長女 at the top; 父, 母, 続柄 birth order, 出生 birth
date, and the name). Each person's events (婚姻 marriage, 離婚 divorce, 死亡 death, 養子縁組
adoption, 入籍/除籍) are recorded in the columns above their cell. Women's names are often
katakana; old registers often omit dakuten. Typed modern certificates are horizontal forms.

## For each statement
Find the person on the scan and read the relevant field yourself at high zoom. Then give:
- `label_right`: the scan supports the translator's statement (or a reasonable reading of it).
- `label_wrong`: you can clearly read the scan and it says something different. Say what.
- `unclear`: the scan is not legible enough to decide, or you cannot find the person/record.
Some statements contradict themselves (an event before birth, a divorce before the marriage);
still check the scan. For a name, the question is whether the characters written can be read
as the translator's romanisation; a different but valid reading is `label_right`.

Write a JSON list to `{{OUT}}`, one entry per statement, same order:
`{"row": <row>, "field": "<field>", "verdict": "label_right|label_wrong|unclear",
  "scan_says": "<what you read, in Japanese and English>", "evidence": "<where on the page>"}`
Reply with one line: `{{PAGE_ID}}: <n> right, <n> wrong, <n> unclear`.
