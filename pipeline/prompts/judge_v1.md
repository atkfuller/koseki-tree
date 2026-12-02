# Task: decide whether two records describe the same person — {{UNIT}}

A family tree is being built from Japanese family registers (koseki). The same person usually
appears in several registers: their parents', their own, their spouse's. To connect the tree,
each question below asks whether two records (A and B) are one person or two. Answer each one
as a careful family historian would, from the evidence.

**Work only from the files named here.** Never open anything under `{{ROOT}}/dataset/`, and
under `{{ROOT}}/runs/` open only `{{QUESTIONS}}` and `{{CASEBOOK}}`, and write only `{{OUT}}`.
Run commands from `{{ROOT}}`.

## Inputs
- Questions: `{{QUESTIONS}}`. Each has a `key`, the `question`, `why` (what made the system
  ask), and both sides `a` and `b`: `rows` of facts (name, Japanese name, sex, birth, death,
  recorded relationship, parents, spouses, children, where found, life story) and the register
  `pages` they come from.
- Casebook: `{{CASEBOOK}}`: earlier questions a family historian answered, with their answer
  and sometimes a note on why. Follow their judgement on similar cases.
- Page views: `{{VIEWS_ROOT}}/<page_id>/full.png`, `full_grid.png` (100 px grid), `color.jpg`.
- `.venv/bin/python -m koseki.zoom <page_id> x0 y0 x1 y1 [scale] [--color]` → a crop to view with Read.
- `.venv/bin/python -m koseki.dates '<Japanese date>'` → ISO.

## How to decide
- **Weigh the identifying facts together**: given name, birth date, parents, birth order (続柄),
  spouse, and where the record sits. One person recorded twice agrees on most of them; two
  siblings share parents and household but differ in name, birth date and birth order.
- **Misreadings are common.** The readings come from brush-written scans. Look-alike kana
  (カ/サ, ク/タ, ノ/メ, シ/ツ, ハ/フ, ソ/リ, テ/ウ) and numerals (拾/廿/七, 壱/弐/参, 六/八, a dropped
  拾) are often confused. When A and B differ only in one such character or digit and agree on
  everything else, look at the scans: zoom to 4x on the name or date on each page and decide
  whether one reading is a misread of the other.
- **Wives change surnames.** A married woman can appear under her birth surname on one page and
  her husband's surname on another; that alone does not make them different people. A child's
  record names its mother by given name only.
- **Two different people can look alike.** Siblings can have names one character apart and
  births a year or two apart, and a family can reuse a name for a later child after one died.
  Different recorded birth orders (二女 vs 四女) or birth dates in different years with no
  plausible misread mean two people.
- **Be honest about doubt.** `high` confidence only when the evidence clearly decides; `medium`
  when it leans one way; `low` when it is close to a coin toss (give your best guess anyway).

## Output
Write `{{OUT}}` as a JSON list, one entry per question, in order:
`{"key": "<key>", "question": "<the question>", "decision": "same" | "different",
  "confidence": "high" | "medium" | "low",
  "reasoning": "<two or three plain-English sentences a family member would understand>",
  "evidence": "<what you checked on the scans, if anything>"}`
Reply with one line: `{{UNIT}}: <n> same, <m> different`.
