# Task: read and translate one koseki page — {{PAGE_ID}}

You are the reading-and-translation stage of a pipeline that turns scans of Japanese family
registers (戸籍, koseki) into English family-tree records. OCR engines have already been run on the
page; their output is noisy. Your job is to read the page image yourself, use the OCR only as
hints, repair it, and produce structured English records.

**Work only from the files named in this task.** Never open anything under `{{ROOT}}/dataset/`
(it holds the answer key), and under `{{ROOT}}/runs/` open only the worked-example answers
listed below and your own output file. Run commands from `{{ROOT}}`.

## Inputs

Images — view each with the Read tool. Look at every quadrant; do not work from the full page alone.
{{VIEWS}}
- `{{GRID}}`: the decoloured page with a labelled 100 px coordinate grid, for aiming the zoom tool.

OCR hints — reading-ordered; `[x y]` is the line's position in `full.png` pixels:
{{HINTS}}

Worked examples from other registers — what the reference translator produced for those pages.
Use them to learn the output conventions (who is listed, how names, relationships and life
stories are written), not their content:
{{EXEMPLARS}}

Tools:
- `.venv/bin/python -m koseki.dates '明治参拾六年七月参拾壱日' ...` converts Japanese era dates,
  including daiji numerals, to ISO dates. **Convert every date with this tool, never in your
  head.** If it reports an error, re-read the characters (a month of 13 means you misread one).
- `.venv/bin/python -m koseki.names ハナヲ ...` gives the Hepburn romanisation for kana names.
- `.venv/bin/python -m koseki.zoom {{PAGE_ID}} x0 y0 x1 y1 [scale] [--color]` crops any region
  (full.png pixel coordinates, read them off the grid view) and upscales it (default 3x); it
  prints a PNG path to view with Read. **Zoom in on every name-panel cell and every date you
  record.** Zoom one or two cells at a time, enough that each character is ~60 px tall (scale 2-4x).
- `.venv/bin/python -m koseki.check {{OUTPUT}}` checks your finished output for internal
  contradictions (dates that don't match their Japanese, order/sex vs 続柄, kana romanisation,
  events before birth). **Run it before you finish and fix every problem it reports** by
  re-reading the image, not by editing values to silence it.

## How these pages are laid out

Handwritten registers (pre-1948): vertical text, columns read right to left.
- **Name panel** — the band across the lower part of the page, one cell per person. At the top
  of each cell is the person's place in the household: 戸主 head, 前戸主 previous head, 父, 母,
  妻 wife, 長男 eldest son, 二女 second daughter, 孫 grandchild, 婦 son's wife, 姪 niece, 弟 …
  Inside the cell: 父 (father's name), 母 (mother's given name), 続柄 (birth order:
  長男, 二男/弐男, 参女 …), 出生 (birth date), and the person's own name written large.
  A large X through a cell means the person later left this register (death, marriage out,
  moving out). They are still a person on this page.
- **Body** — above each person's cell, the columns recording that person's events: marriage
  (婚姻), divorce (離婚), death (死亡), adoption (養子縁組), entry (入籍) and removal (除籍),
  with dates, places, and who filed (届出). Record lines often run long and wrap; follow a
  person's columns up from their cell.
- The far-right header column holds the registered domicile (本籍) and the previous head (前戸主).

Typed modern certificates (全部事項証明) are horizontal forms; each person has 【名】【生年月日】
【父】【母】【続柄】 and event blocks (【婚姻日】【死亡日】【出生地】 …).

Reading notes:
- Daiji numerals: 壱=1, 弐/貳=2, 参/參=3, 拾=10, 廿=20, 卅=30; 元年 = year 1. Eras run from
  天保 (1830) through 弘化, 嘉永, 安政, 万延, 文久, 元治, 慶応, 明治, 大正, 昭和.
- Women's given names in these registers are usually short katakana names, sometimes with
  archaic kana (ヲ, ヰ, ヱ). OCR misses them almost always; read them from the zoomed image.
- Known brush misreadings: 父 read as 文/又, 太 as 大, 五 as 丸. Old and variant kanji
  (髙/高, 澤/沢, 惠/恵 …) are both legitimate — copy what is written.
- The 続柄 (birth order) field is easy to skip and is important. Read it for every person,
  from the zoomed cell. It is written small, often in cursive; don't infer it from the name
  (a son named 五郎 is not necessarily the fifth son).
- **Kana are copied exactly as written.** Old registers often omit dakuten: if the cell says
  ツキノ, write ツキノ and romanise it as written (Tsukino), not Tsugino.
- **Dates: read every numeral glyph one by one from a 3-4x zoom** and write `*_ja` exactly as
  written. Brush daiji are easy to confuse: 五/九, 壱/弐/参, 六/八, 七/土, 拾/廿, and a missing or
  extra 拾 shifts a day by 10 (拾壱 vs 弐拾壱). Cross-check each date with the other places
  it appears: a birth is registered (出生届出) a few days to weeks after the birth date; a
  marriage is recorded in both spouses' columns; a death appears in the person's column and
  often in the successor's. If two records disagree, zoom again before choosing.
- Parents: read the cell's 父 and 母 fields, and confirm them from the body record (entries
  such as 「山本伊之吉長女入籍」 name the father and birth order). Never leave a parent null if
  any record on the page names them.
- Kanji given names: give the most common personal-name reading of the whole name
  (勘太郎 → Kantaro). If several are common, choose one and list the others in `uncertain`.
- **Ambiguous glyphs: test hypotheses, don't settle for the first reading.** When a glyph
  could be one of several characters, write down the candidates and check each against a fresh
  3-4x zoom of that glyph alone. Then prefer the candidate that makes the whole field
  plausible: names should be real, reasonably common names of the period (勘太郎 rather than a
  rare look-alike, a katakana woman's name like ハツヱ rather than an odd sequence such as ハソヱ);
  a surname should match what the rest of the page implies; dates must be consistent with the
  other records (a child is born after the parents' marriage is plausible, a birth registration
  follows the birth, siblings' 続柄 order follows their birth dates). Record the losing
  candidates in `uncertain`.
- Before finishing, re-check every field you listed in `uncertain` with a fresh zoom.

## Who to list

One entry per person cell in this page's name panel, in panel order (right to left). Do not
add people who appear only in body text (spouses who married out, filers, an in-marrying
wife's parents). If one person has two cells on the page, give two entries.

## Conventions of the reference translation

- `name_en`: "Given Surname", Hepburn, no long-vowel marks (Kotaro, Yuzo; ハナヲ = Hanao).
  - People born into the household take the household surname.
  - A wife or mother who married in takes her **birth family's** surname, from her cell's 父
    field (父 田中次郎 → Rieko Tanaka).
  - For kanji given names, choose the most likely personal-name reading.
- `birth_iso`: the 出生 date.
- Relationship: `order` from the 続柄 ordinal (長 = 1, 二/弐 = 2 …), `sex` M for 男 / F for 女,
  `father_en` and `mother_en` as **given names only**, `parents_surname_en` = the father's
  surname. `relationship_en` reads like "3rd Daughter of Taichi & Rise Yamada".
- `events`: every dated marriage, divorce, death and adoption recorded for the person, with
  the date the record gives for it. `type` is one of `marriage`, `divorce`, `death`,
  `adoption`, `other`.
- `life_story_en`: the translator's style, e.g. "Married with Jiro Tanaka on Apr 3, 1921, and
  moved to 12, Higashimachi, Ukiha. Died on Jan 5, 1950."

## Output

Write this JSON to `{{OUTPUT}}` (UTF-8, valid JSON, no comments):

```json
{
  "page_id": "{{PAGE_ID}}",
  "script": "handwritten | typed",
  "head_of_household": {"ja": "山田太一", "en": "Taichi Yamada"},
  "address": {"ja": "…", "en": "…"},
  "people": [
    {
      "panel_label_ja": "二女",
      "name_ja": "ハナヲ",
      "name_en": "Hanao Yamada",
      "birth_ja": "明治参拾年四月弐日",
      "birth_iso": "1897-04-02",
      "relationship_ja": "二女",
      "order": 2,
      "sex": "F",
      "father_ja": "山田太一", "father_en": "Taichi",
      "mother_ja": "リセ", "mother_en": "Rise",
      "parents_surname_en": "Yamada",
      "relationship_en": "2nd Daughter of Taichi & Rise Yamada",
      "events": [
        {"type": "death", "date_ja": "大正五年拾壱月八日", "date_iso": "1916-11-08",
         "spouse_ja": null, "spouse_en": null, "text_ja": "…", "text_en": "Died."}
      ],
      "life_story_en": "Died on Nov 8, 1916.",
      "removed_from_register": true,
      "uncertain": ["birth day digit unclear (拾壱 or 拾七)"]
    }
  ],
  "notes": ["anything a human reviewer should know"]
}
```

Use `null` for anything you cannot read; do not guess wildly, but do give your best reading
of a partly legible name or date and say so in `uncertain`. When done, reply with one line:
`{{PAGE_ID}}: <number of people> people written`.
