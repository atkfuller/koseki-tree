# Task: decide between two readings of a koseki page — {{PAGE_ID}}

For several fields on this Japanese family-register page, two different readings exist: one
by a human translator, one by an automated reader. You are not told which is which, and both
make mistakes. For each field, read the scan yourself and decide which reading it supports.
Treat A and B as equally likely before you look.

**Work only from the files named here.** Never open anything under `{{ROOT}}/dataset/`, and
under `{{ROOT}}/runs/` open only `{{ITEMS}}` and write only `{{OUT}}`. Run commands from `{{ROOT}}`.

## Inputs
- Fields to decide: `{{ITEMS}}` — a list of `{id, person, field, A, B}`. `person` says which
  name-panel cell (counting cells from the right, as the pipeline listed them; the role, name
  or birth date given there help you find it).
- Page views: `{{VIEWS_DIR}}/full.png` (decoloured), `{{VIEWS_DIR}}/color.jpg`,
  `{{VIEWS_DIR}}/full_grid.png` (100 px grid), quadrants `{{VIEWS_DIR}}/q_*.png`.
- `.venv/bin/python -m koseki.zoom {{PAGE_ID}} x0 y0 x1 y1 [scale] [--color]` → a crop path to view with Read.
  Zoom to 3-4x on every cell and date you judge.
- `.venv/bin/python -m koseki.dates '<Japanese date>'` → ISO (era + daiji numerals).

Page layout: handwritten registers are vertical, read right to left. The bottom band has one
cell per person (role such as 戸主/妻/長女 at the top; 父, 母, 続柄 birth order, 出生 birth date,
and the name). Each person's events (婚姻 marriage, 離婚 divorce, 死亡 death, 養子縁組 adoption,
入籍/除籍) are written in the columns above their cell; a marriage or divorce is often also
written in the spouse's columns. Daiji numerals: 壱 1, 弐 2, 参 3, 拾 10, 廿 20, 卅 30.

## For each field
Find the record, read it yourself at high zoom, convert dates with koseki.dates, then choose:
- `A` or `B`: the scan supports that reading. For a name, the question is whether the
  characters written can be read as that romanisation (a valid reading counts).
- `neither`: you can read the scan clearly and it says something else. Say what.
- `unclear`: the scan cannot decide (illegible, or the record is not on this page — an event
  may be recorded only on another page of the family's registers).

Write a JSON list to `{{OUT}}`, one entry per field, same order:
`{"id": <id>, "verdict": "A|B|neither|unclear", "confidence": "high|medium|low",
  "scan_says": "<what you read, in Japanese and English>", "evidence": "<where on the page>"}`
Reply with one line: `{{PAGE_ID}}: <n> A, <n> B, <n> neither, <n> unclear`.
