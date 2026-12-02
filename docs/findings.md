# Findings

What earlier attempts at this project measured or learned, kept so the next
version does not have to rediscover it. Everything here comes from one real
sample: an 18-page koseki bundle for a family from Fukuoka that emigrated to
São Paulo State, Brazil, in the 1920s-30s. The bundle was issued by a city
office on 2024-01-22. It is real personal data and is never committed.

## 1. The documents

A koseki request returns a **bundle** of several registers. The sample's 18
pages are five certificate sets:

| Pages | Type                                            | Script                               | Difficulty |
| ----- | ----------------------------------------------- | ------------------------------------ | ---------- |
| 1-3   | 全部事項証明, the current computerised register | modern print, horizontal             | easy       |
| 4-5   | 改製原戸籍, the pre-computerisation register    | brush, vertical, Shōwa               | moderate   |
| 6-9   | 除籍, a closed register                         | brush, vertical                      | moderate   |
| 10-15 | 除籍                                            | brush, vertical, Meiji/Taishō, dense | hard       |
| 16-18 | 除籍                                            | brush, vertical                      | moderate   |

- **It is not kuzushiji.** The handwriting is upright clerical brush script
  (楷書/行書) in ruled grids, not connected cursive. KuroNet, KMNIST and
  cursive fine-tuning are the wrong tools. An earlier design document
  assumed kuzushiji before anyone looked at a page. Don't inherit that.
- **The printed pages restate the handwritten ones.** Pages 1-3 list the same
  people, birth dates and parents as the older registers, because a clerk
  transcribed them. That makes the printed pages free ground truth for
  checking anything read from the brush pages.
- **Printed pages are a labelled form.** Fields appear as 【名】【生年月日】【父】
  【母】【続柄】【出生日】【出生地】【届出日】【届出人】.
- **Page furniture:** `(3の1)` = page 1 of 3, `以下次頁` = continued on the
  next page, `以下余白` = the rest is blank. A diagonal ✗ through a name box
  means the person left this register (death, marriage, transfer). Red 除籍
  stamps and clerk seals overlap the text.

## 2. Domain knowledge the model needs

### Dates

- **Daiji numerals** (anti-tampering forms) are used in every handwritten date:
  壱=1, 弐/貳=2, 参/參=3, 拾=10, 廿=20, 卅=30, and 元年 = year 1.
  For example, 昭和五年拾壱月弐拾九日 = 29 November 1930. The printed page gives
  the same date as 昭和5年11月29日, which is how this was checked.
- **Eras go back to late Edo.** The oldest page has a head of household born
  天保九年 (1838), and 慶応三年 also appears. The era table must include 天保 through 慶応.
- **Transition years overlap:** 明治45年 and 大正元年 are both 1912, and
  昭和64年 and 平成元年 are both 1989. Check the month against the transition date.
- Date conversion is deterministic. Do it in code, not in the model. The full
  spec is in Appendix B.

### Names

- **The registry spelling is the legal spelling.** Never normalise or
  "correct" a name.
- **Women's given names in older registers are in katakana**, often with
  archaic kana: ヲ, ヰ, ヱ (for example, a name ending in ヲ, not オ). Keep them exactly as written.
- **Old and variant kanji** (髙/高, 惠/恵, 澤/沢 …) both appear legitimately,
  sometimes for the same family in the same bundle. The full list of 30 pairs
  is in Appendix A.4.
- **The registry doesn't record how kanji names are read.** Any romanisation of
  a kanji name is a guess and must be labelled as one.
- **Families reuse kanji across generations.** A grandfather and grandson can
  have names one character apart, so matching people on name similarity alone is unsafe.

### Relationships and events

- **続柄 (relationship / birth-order) terms:** 長男, 二男/弐男, 三男 … 長女, 二女 … 妻,
  母, 父, 孫, 婦, 姪, 弟妻. 二男 and 弐男 mean the same thing. Birth order is
  legally significant for inheritance.
- **Event terms:** 戸主/前戸主 head of household / previous head, 出生 birth, 婚姻 marriage,
  死亡 death, 入籍/除籍 entry into / removal from the register, 転籍 register moved to a
  new address, 改製 register reformatted by law, 縁組 adoption, 届出/届出人 filing / filer,
  受附 received, 証書提出 certificate submitted (foreign marriages).

### Emigration places

General machine translation mangles these. They belong in the glossary.

- **Kanji abbreviations:** 伯国 = Brazil, 聖州 = São Paulo State, and ブラジル国
  is the same country written another way.
- **Katakana station and town names** along the Noroeste railway, where Japanese
  colonies settled: ビリグヰ/ビリグイ = Birigui, バルパライゾ = Valparaíso,
  ミランドポリス = Mirandópolis, アラサツバ = Araçatuba, ロンドリーナ = Londrina.
  Restore the Portuguese spelling. Don't re-romanise the katakana ("Biligui" is wrong).
- **Japanese addresses change as municipalities merge.** The same plot appears
  under Meiji, mid-century and post-2005 names, and the register itself
  records the change (【更正事由】).

## 3. OCR, measured

Benchmarked 2026-08-26, CPU only, Apple Silicon. Pages rendered at 300 dpi
(the scans are about 200 dpi).

### Printed pages (1-3): solved

- **PaddleOCR (PP-OCR, lang=japan) with `box_thresh=0.5`** is best: 74 of 75
  parsed fields exact. Character accuracy is 95.4% / 97.1% / 95.3% on pages
  1-3 against reference transcriptions. Each page takes 1-2 min the first
  time, so cache the results.
- **Reading order is the largest single win.** Engines return lines in
  detection order, which on a koseki is close to meaningless. Sorting lines
  by their boxes cut one engine's error from 0.815 to 0.095 CER, with no change to the model.
  Group rows by vertical centre. Use the top edge for boxes the detector draws
  taller than their text.
- **PaddleOCR's errors are confident.** It read a kanji given name with the old
  form 惠 instead of 恵 at 0.996 confidence. **Confidence can't decide what
  gets reviewed.** A second engine (yomitoku), weaker overall, read that name
  correctly. Cross-checking names across engines caught the one real error in 19.
- **Recurring slips**, fixed by a lexicon pass that never touches name fields
  (Appendix A.5):
  - プラジル → ブラジル (the dakuten is dropped)
  - ビリグキ → ビリグヰ (PaddleOCR's vocabulary has no ヰ)
  - the 出 of 出生 missing on page 3.

### Handwritten pages: partly measured

- **The security paper, not the handwriting, breaks OCR first.** The pages have a
  cyan background, a tiled micro-text watermark, an orange city mascot and a
  copy-evident ghost pattern. The text layer already embedded in the PDF is garbage.
- **Watermark removal:** take the per-pixel `max(B,G,R)`. This erases the
  coloured background and leaves the ink. Token recall went 0.706 → 0.765 (p12)
  and 0.632 → 0.737 (p5). It slightly _hurts_ printed pages (0.944 → 0.889), so
  apply it to the brush pages only.
- **Strip tiling** for ndlocr-lite: its detector takes a fixed 1024×1024 input,
  so a whole page shrinks the characters until nothing is detected. Page 12 went
  from 1 line to 30. Tiles must be full-height strips for vertical text, because
  square tiles split lines.
- **Best results:** ndlocr-lite tiled + decoloured gives 73.7% token recall on
  p5. yomitoku decoloured gives 76.5% on p12.
- **What failed:**
  - Binarisation (Sauvola) made every engine worse.
  - Cropping to the name panel dropped recall from 0.737 to 0.286. Run whole pages.
  - ndlocr-lite's confidence isn't calibrated: correct names scored 0.26-0.38.
- **The failure that matters most:** every OCR engine missed the **short katakana
  women's names** and the **続柄 birth-order field** on the Meiji page.
  Systematic substitutions on brush pages: 父 → 文/又, 太 → 大, 五 → 丸.

### Not yet measured: a vision model reading the page image directly

While ground truth was being prepared, Claude read names, birth orders and
daiji dates from 1400px page images of pages 5 and 12 well enough to
cross-check against the printed register. That is better than any OCR engine
managed, but it was never benchmarked. Two caveats:

- It returns no bounding boxes.
- Its errors are fluent, not garbled. A misread name looks like a real name,
  which makes hallucination _harder_ to spot.

This is the most promising untested lever for pages 4-18.

## 4. Evaluation assets

- `data/truth/p-01.txt`, `p-02.txt`, `p-03.txt`: full reference
  transcriptions of the printed pages.
- `data/truth/p-05-names.txt`: page 5's name panel, cross-checked against
  the printed page's restatement of the same birth dates.
- `data/truth/tokens/`: known-correct names, dates and places for pages 1-3, 5
  and 12, scored by token recall (does each appear anywhere in the output).
  Page 12 has no full transcription. Its token list mixes hard names with easy
  tokens (明治, 除籍), so page-12 recall overstates how well it is read.
- Only 3 of 18 pages have been scored at all.
- **These files contain real names.** Gitignore them, or make a copy with
  invented names, before the repo goes anywhere public.

# Appendices: reference data from the earlier code

## Appendix A. Glossary tables

Fixed renderings, so the same term reads the same on every page. Names,
places and legal terms are what machine translation damages most, so these
come from tables, not the model. Anything not in a table stays in Japanese,
never half-translated. A half-romanised address is worse than the Japanese,
because it looks finished.

### A.1 Field labels (【label】 on the printed pages)

| Label          | English                  | Label            | English                    |
| -------------- | ------------------------ | ---------------- | -------------------------- |
| 本籍           | Registered domicile      | 婚姻日           | Date of marriage           |
| 氏名           | Name                     | 配偶者氏名       | Spouse's name              |
| 名             | Given name               | 配偶者の国籍     | Spouse's nationality       |
| 生年月日       | Date of birth            | 配偶者の生年月日 | Spouse's date of birth     |
| 父             | Father                   | 婚姻の方式       | Form of marriage           |
| 母             | Mother                   | 証書提出日       | Date certificate submitted |
| 続柄           | Relationship to parents  | 新本籍           | New registered domicile    |
| 出生日         | Date of birth            | 従前戸籍         | Previous registry          |
| 出生地         | Place of birth           | 特記事項         | Special notes              |
| 届出日         | Date of notification     | 死亡日           | Date of death              |
| 届出人         | Notified by              | 死亡時分         | Time of death              |
| 送付を受けた日 | Date record was received | 死亡地           | Place of death             |
| 受理者         | Accepted by              | 除籍日           | Date of removal            |
| 改製日         | Date of revision         | 更正日           | Date of correction         |
| 改製事由       | Reason for revision      | 更正事項         | Item corrected             |
| 従前の記録     | Previous record          | 更正事由         | Reason for correction      |

### A.2 Events

| Japanese        | English                      | Japanese        | English                         |
| --------------- | ---------------------------- | --------------- | ------------------------------- |
| 出生            | Birth                        | 入籍            | Entry into registry             |
| 婚姻            | Marriage                     | 除籍            | Removal from registry           |
| 死亡            | Death                        | 転籍            | Transfer of registered domicile |
| 離婚            | Divorce                      | 分籍            | Separation from registry        |
| 養子縁組 / 縁組 | Adoption                     | 戸籍改製 / 改製 | Registry revision               |
| 認知            | Acknowledgement of paternity | 更正            | Correction                      |
| 消除            | Cancellation                 |                 |                                 |

On the printed pages, each 身分事項 (personal events) block starts with a field
that names its event. Use this when the event label itself was not read:

- 出生日 → 出生
- 婚姻日 → 婚姻
- 死亡日 → 死亡
- 離婚日 → 離婚
- 縁組日 → 養子縁組
- 認知日 → 認知
- 入籍日 → 入籍
- 転籍日 → 転籍
- 改製日 → 戸籍改製
- 更正日 → 更正
- 消除日 → 消除

### A.3 Places, people and relationship terms

**Toponyms.** When a value contains several, match the longest key first.
Write the result most specific first, e.g. "Birigui Station, Noroeste Line,
São Paulo State, Brazil". If any part of the value is not in the table,
leave the whole value in Japanese.

| Japanese                             | English              |
| ------------------------------------ | -------------------- |
| ブラジル国, ブラジル, 伯国, 伯剌西爾 | Brazil               |
| サンパウロ州, 聖州                   | São Paulo State      |
| サンパウロ                           | São Paulo            |
| ノロエステ線                         | Noroeste Line        |
| ビリグヰ駅, ビリグイ駅               | Birigui Station      |
| バルパライゾ駅                       | Valparaíso Station   |
| ミランドポリス駅                     | Mirandópolis Station |
| アラサツバ                           | Araçatuba            |
| ロンドリーナ市                       | Londrina             |
| バウルー                             | Bauru                |

**Officials:**

- 在<place>領事 → "Consul at <place>"
- 在<place>総領事 → "Consul General at <place>"

For example, 在バウルー領事 → Consul at Bauru.

**Form of marriage:** <country>の方式 → "Under the law of <country>".

**続柄 (relationship / birth order).** These are two characters: an ordinal
plus 男 (son) or 女 (daughter).

| Ordinal | English | Ordinal | English |
| ------- | ------- | ------- | ------- |
| 長      | eldest  | 六      | sixth   |
| 二 / 弐 | second  | 七      | seventh |
| 三      | third   | 八      | eighth  |
| 四      | fourth  | 九      | ninth   |
| 五      | fifth   |         |         |

So 長男 = eldest son, 弐女 = second daughter.

**Single kin terms:**

| Japanese | English | Japanese | English          |
| -------- | ------- | -------- | ---------------- |
| 父       | Father  | 孫       | Grandchild       |
| 母       | Mother  | 姪       | Niece            |
| 妻       | Wife    | 甥       | Nephew           |
| 夫       | Husband | 養子     | Adopted son      |
| 本人     | Self    | 養女     | Adopted daughter |

**Which glossary applies to which field:**

- 続柄 and 届出人 → kin terms
- 受理者 → officials
- 出生地, 死亡地, 配偶者の国籍, 婚姻地 → toponyms
- 婚姻の方式 → form of marriage

### A.4 Old and variant kanji in names (old form → everyday form)

```
惠恵 髙高 﨑崎 邊辺 邉辺 澤沢 濱浜 齋斎 齊斉 廣広 國国 榮栄 德徳 藏蔵 眞真
龍竜 壽寿 櫻桜 彌弥 實実 淺浅 關関 瀨瀬 條条 嶋島 冨富 學学 將将 靜静 黑黒
```

Registers print either form legitimately, and OCR swaps them freely. A name
containing either side of a pair gets **flagged for review**, never rewritten.

### A.5 OCR fix-ups

Only apply substitutions that cannot be a real reading:

- プラジル → ブラジル
- ビリグキ → ビリグヰ

**Never apply them to a name field.** The name fields are:

- 名
- 父
- 母
- 配偶者氏名
- 養父
- 養母

Log every fix together with the original text.

## Appendix B. Date conversion spec

**Gregorian year = era offset + era year.** 元年 means year 1.

| Era         | Offset | Era         | Offset | Era         | Offset |
| ----------- | ------ | ----------- | ------ | ----------- | ------ |
| 天保 Tenpō  | 1829   | 文久 Bunkyū | 1860   | 昭和 Shōwa  | 1925   |
| 弘化 Kōka   | 1843   | 元治 Genji  | 1863   | 平成 Heisei | 1988   |
| 嘉永 Kaei   | 1847   | 慶応 Keiō   | 1864   | 令和 Reiwa  | 2018   |
| 安政 Ansei  | 1853   | 明治 Meiji  | 1867   |             |        |
| 万延 Man'en | 1859   | 大正 Taishō | 1911   |             |        |

**Era start dates.** Use these to reject a date that falls outside its era. The
changeover day itself is valid under both names, because registers written on
that day do use the old era.

| Era  | Started    |
| ---- | ---------- |
| 大正 | 1912-07-30 |
| 昭和 | 1926-12-25 |
| 平成 | 1989-01-08 |
| 令和 | 2019-05-01 |

So 昭和64年1月7日 is valid but 昭和64年2月1日 is an error, and 令和元年3月1日 is an
error too.

**Before 1873-01-01 (明治6年) the calendar was lunisolar.** For those dates the
year is right but the month and day are not Gregorian. Flag such dates as
year-accurate only.

**Numerals.** NFKC-normalise first, so full-width digits fold to ASCII.

| Value | Characters  |
| ----- | ----------- |
| 0     | 〇 零       |
| 1     | 一 壱 壹    |
| 2     | 二 弐 貳 弍 |
| 3     | 三 参 參 叁 |
| 4     | 四 肆       |
| 5     | 五 伍       |
| 6     | 六 陸       |
| 7     | 七 漆 柒    |
| 8     | 八 捌       |
| 9     | 九 玖       |
| 10    | 十 拾 什    |
| 100   | 百 佰 陌    |
| 1000  | 千 仟 阡    |

Contracted tens are single glyphs: 廿 = 20, 卅/丗 = 30.

**A unit with no digit before it means one of that unit.** So 拾壱 = 11, not
10 × 11.

**Also accept 西暦YYYY年M月D日.** The printed pages use it for foreign spouses'
birth dates.

**Test cases.** All of these came from the real register; the first four were
cross-checked against the printed restatement of the same date.

| Input                    | Expected         |
| ------------------------ | ---------------- |
| 昭和五年拾壱月弐拾九日   | 1930-11-29       |
| 昭和八年八月拾五日       | 1933-08-15       |
| 昭和拾壱年参月九日       | 1936-03-09       |
| 昭和拾四年壱月四日       | 1939-01-04       |
| 明治参拾六年七月参拾壱日 | 1903-07-31       |
| 明治32年3月15日          | 1899-03-15       |
| 令和六年壱月弐拾弐日     | 2024-01-22       |
| 大正元年七月参拾日       | 1912-07-30       |
| 慶応三年十月廿日         | 1867, lunisolar  |
| 天保九年壱月壱日         | 1838             |
| 昭和五年拾参月弐拾九日   | error (month 13) |

Numerals on their own:

| Input        | Expected |
| ------------ | -------- |
| 拾           | 10       |
| 弐拾九       | 29       |
| 参拾壱       | 31       |
| 千弐百参拾参 | 1233     |
| 三百五十二   | 352      |
| 廿九         | 29       |
| 卅壱         | 31       |

**Lot numbers** use the same numerals: 352番地2 → "352-2".

When scanning noisy OCR text for all dates, skip any match that doesn't
resolve. One bad match must not discard the rest of the line.

## Appendix C. Scoring

Normalise both strings with NFKC and remove all whitespace before scoring.
Koseki print uses full-width digits (３５２), and OCR engines aren't
consistent about width.

- **CER** = Levenshtein distance ÷ reference length. Accuracy = 1 − CER.
  Penalises misread characters _and_ wrong order.
- **Bag-CER** = the same distance over character multisets (surplus +
  shortfall), so order doesn't matter. A large gap between CER and bag-CER means
  the reading order is wrong, not the recognition.
- **Token recall** = the share of known-correct strings that appear anywhere in
  the output (after normalising). It works without a full transcription and
  answers the question that matters: "did we get the names and dates?"

**`data/truth/` file format:**

- UTF-8 text.
- Lines starting with `#` are comments; drop them before scoring.
- `p-NN.txt` is the full page, one printed row per line, in reading order.
- `tokens/p-NN.txt` has one token per line.
- The comment headers in each file give its confidence level and how it was checked.

## Appendix D. Printed-page OCR recipe

The printed-page OCR reached 95-97% character accuracy. Use this recipe if OCR
is kept for pages 1-3.

1. **Render** with `pdftoppm -r 300 -png in.pdf out/p`. This needs poppler
   (`brew install poppler`). Count pages with `pdfinfo`. Rendering is slow, so
   do it once per PDF.
2. **Route by shape.** On this bundle every printed page is portrait and every
   handwritten spread is landscape.
3. **Run PaddleOCR** with these settings:
   ```python
   PaddleOCR(lang="japan", use_doc_orientation_classify=False,
             use_doc_unwarping=False, use_textline_orientation=True, device="cpu")
   ```
   Call `.predict(path, text_det_box_thresh=0.5)`. The default of 0.6 drops
   whole lines on page 3, a slightly tilted photo. Read `rec_texts`,
   `rec_scores` and `rec_polys` from the result. Cache the output per page
   as JSON, because each page takes 1-2 minutes.
4. **Confirm the page type:** the text contains 全部事項証明 and at least three
   【label】 lines.
5. **Drop boxes below 0.7 confidence.** These are margin art; every real line scored ≥ 0.84.
6. **Merge each bare 【label】 with its value.**
   - The value is set in larger type, so its box sits at a different height and
     can sort above its label.
   - Join the nearest unlabelled box to the right: horizontal gap between
     −10 and 200 px, vertical overlap > 30% of the smaller height.
   - Keep the label's y position.
7. **Group boxes into rows.**
   - Sort by vertical centre.
   - A box joins the current row if its centre is within 25 px of the row's first
     box, _or_ its top edge is within 10 px. The second test handles oversized
     boxes, such as 籍 of 本　籍 drawn at twice its height.
   - Don't group on plain box overlap. Rows are close enough that 【更正事項】
     and 【更正事由】 would merge.
   - Within a row, sort left to right.
8. **Join boxes in a row** with two spaces, except consecutive single-character
   boxes. The form letter-spaces 本　　籍, and those are one word.
9. **Apply the OCR fix-ups** from A.5.

**Vertical text (brush pages)** has a different order: columns right to left,
then top to bottom within a column. Group by x-centre with about 40 px tolerance.
To guess the orientation, compare counts: tall boxes (height > 1.5 × width)
against wide ones.

## Appendix E. Translation prompt v1 (baseline)

This is the prompt as it was before the restart, kept as the "before" for
evaluation. It was never run on the real pages. **The original example used a
real family name. It's replaced here with an invented one.**

```text
You translate Japanese family registers (戸籍, koseki) into English for a family
researching its history. The text you get is one page of a computerised
full-record certificate (全部事項証明), read by OCR, one printed row per line.

Rules:
- Translate every input line into exactly one output line, in the same order.
  Copy the Japanese line unchanged into "ja". Never merge, split, drop or reorder lines.
- A line can hold several items side by side, separated by two spaces (a section
  label, then a 【field】). Keep that shape in the English.
- Write 【label】 fields as "Label: value".
- Convert every Japanese era date to the Western calendar, written like
  "29 November 1930". 西暦 dates are already Western.
- Names: write katakana names in Hepburn romanisation (ヤマダ -> Yamada). The
  registry does not record how kanji names are read, so for a kanji name give the
  most likely reading followed by the kanji in brackets, e.g. "Yamada Hanako
  (山田花子)", and add a note that the reading is unconfirmed. Keep family name
  first, as the register does.
- Places: use the glossary for Brazilian places. Romanise Japanese places
  (福岡県 -> Fukuoka Prefecture) and keep lot numbers (352番地2 -> 352-2).
- Keep the legal meaning exact. Where a standard phrase has an established
  English rendering, use it; do not paraphrase.
- The text comes from OCR and may contain misread characters. Translate what is
  written, but if a character looks misread (for example an old kanji form in a
  name, or a word that does not exist), add a note naming the line and what it
  probably should be. Do not silently correct names.
- Page furniture (page counter, issue number, 以下次頁, the city mascot caption)
  is translated like any other line.

Glossary (use these renderings):
<A.1 labels as 【ja】 = en, then A.2 events and A.3 toponyms as ja = en>
```

**Output schema:**

```json
{ "lines": [{ "ja": "...", "en": "..." }], "notes": ["..."] }
```

Both fields are required, and additional properties aren't allowed. After each
call, check that the `ja` values equal the input lines exactly, one for one.
Write two files per page: `p-NN.en.txt` (the English) and `p-NN.en.md`
(Japanese and English side by side, then the notes).

**Known weaknesses to fix in v2:**

- The prompt asks the model to convert dates, which contradicts the rule that
  code converts them.
- It has no worked example.
- The page type is hard-coded to printed pages only.

## Appendix F. OpenAI API notes

- Use the Responses API:
  ```python
  client.responses.create(model=..., instructions=SYSTEM, input=text,
                          max_output_tokens=16000,
                          text={"format": {"type": "json_schema", "name": "...",
                                           "schema": SCHEMA, "strict": True}})
  ```
  Read the result from `response.output_text`.
- Strict mode requires every property to be listed in `required`, and
  `additionalProperties: false` on every object.
- **Failure checks:**
  - `response.status == "incomplete"`: the reply was cut off; see
    `incomplete_details.reason`, e.g. `max_output_tokens`.
  - A content part of `type == "refusal"` inside the message output: the
    model declined.
  - Treat both as a failed page and continue with the next one.
- **Errors worth their own message:**
  - `openai.AuthenticationError`: bad key.
  - `openai.NotFoundError`: unknown model ID.
  - `openai.OpenAIError` when constructing the client: no key at all.
- Load the key from `.env` with `python-dotenv` (`load_dotenv(ROOT / ".env")`);
  variables already set in the shell take precedence. Read the model from
  `OPENAI_MODEL`.
- **Tests** fake the client with a `SimpleNamespace` exposing
  `responses.create(**kwargs)`, record the kwargs, and assert on them. No network.
