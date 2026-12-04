# Hill-climb log: OCR + LLM translation

Goal: ≥95% per-field accuracy against the translator's ground truth (decisions 2026-11-10:
per-field over all four columns; ground truth scored as typed; name readings graded leniently
by a separate LLM grader; the LLM stage runs as Claude Code subagents).

## Setup

- **Metric** (`koseki/score.py`): per ground-truth person: name, birth date, birth order + sex,
  parents, plus one field per dated life-story event (type + date). Accuracy =
  correct / (fields + spurious predicted people). The full dataset has 972 scorable fields.
- **Dev set** (hill-climbing): 8 training pages (`koseki/run.py:DEV_PAGES`), every family, one
  typed page. Full-train checks at milestones; the 8 test pages are touched only at the end.
- **Worked examples** shown to a reader always come from a different register than the page.
- **OCR** (cached, `cache/ocr/`): yomitoku and PaddleOCR (PP-OCRv5 *mobile*; the server
  models crash with a bus error on this 8 GB M1), both on decoloured 2x-upscaled scans.
  ndlocr-lite is installed but running it was blocked by the auto-mode safety check (code
  cloned from GitHub); it needs the user's permission.
- One iteration = 8 reader agents (one per page) + 1 grader agent, run as a workflow.

## Iterations

| # | run | change | dev acc | notes |
|---|-----|--------|--------:|-------|
| 1 | it01_reader_v1 | baseline: one reader agent per page; page + colour + 2x quadrants; yomitoku hints; 1 worked example | 81.4% | names 91%, birth 82%, order 91%, parents 76%, events 68%. Errors: daiji digit misreads (~10 fields), ground-truth errors (~12), unread parents, kana "corrected" (シケノ→シゲノ). Readers' `uncertain` notes flagged most of their own errors. |
| 2 | it02_reader_v2 | + zoom tool and coordinate grid, mandatory self-check (`koseki.check`), glyph-by-glyph date protocol, kana copied as written, parents confirmed from body records | 81.3% | Flat overall, but *which* fields fail changed: Naka→チカ, Shizuko's month, new 続柄 errors appeared while others were fixed. Errors are partly uncorrelated between independent reads, so an ensemble + scan-grounded synthesis should help. |
| 3 | it03_synth_v1 | synthesis agent over drafts it01 + it02: diff the drafts (`koseki.diff`), resolve every disagreement against the zoomed scan, re-verify high-risk fields | **86.3%** (88.5% excl. label errors) | +5 pts. Remaining: daiji glyph misreads (5), implausible kanji readings of parents (童太郎 "Dotaro" for 重太郎), shared misreads both drafts made (ハジメ→フジノ), 続柄 (2), facts only on other pages (2), translator typo "Maso" (3). |

### Label adjudication (dev)

An adjudicator agent per page checked each disputed truth field against the scan without seeing the
reader's answer (`pipeline/prompts/adjudicate.md`). 38 fields: 31 label right, **4 label wrong**
(Riichi born 九月 not 五月; Kiyota divorced 1926 not 1925; Hanshiro married 1909-07-15 not
1907-01-15; Kise died 1923 not 1922), 3 unclear (two facts are not on the page at all; one birth
date illegible). It also overturned a reading that two drafts and I shared: the hidden 長女 name is
ハジメ (Hajime, 1907-12-06) as the translator wrote, not フジノ. Dev ceiling ≈ 96% scored as typed.
| 4 | it04_reader_v3_synth_v2 | + third draft (reader_v3: hypothesis-testing + name/date plausibility prior); synth_v2 over 3 drafts with explicit look-alike candidates | 85.0% (87.2% excl.) | No gain (within noise of it03): fixed 1, broke 3 (majority of drafts read ナカ as チカ). 17 misses shared with it03 — the same glyphs fool every reader, so more drafts can't fix them. v3 draft alone 80.1%. |
| 5 | it05_verify_v1 | blind forced-choice verification on it03: `koseki.candidates` expands each high-risk field (dates: confusable-numeral swaps; katakana: ≤2 look-alike swaps; 続柄 neighbours; other drafts' values) into shuffled candidates; a verifier picks from the zoomed glyphs without knowing the pipeline's choice | 86.3% → **87.5%** when low-confidence choices are applied too (89.7% excl.) | Verifier mostly re-reads glyphs the same way (Naka's 廿壱 vs 拾壱 again). Applying its low-confidence picks fixed Hajime's name and Shizuko's birth, broke nothing. Adopted: apply all non-null choices. |
| 6 | it06_full_v1 | full pipeline on all 42 pages, high-res originals: readers v2 + v3 in parallel → synth_v1 → blind verify_v2; hints from ndl + yomitoku + paddle on hires_decolor | **89.4%** dev (test 76.5%, train 85.0%, all 82.9%) | Best dev so far. Test is lower: 33 of its 76 misses are a missing event (20) or a missing mother (15) that the page itself leaves to another page (later register, spouse's register, the head's wife). 23 of the 33 missed test events have the correct date on some other page's prediction, so bundle reconciliation is the next lever. Events 62%, parents 78% overall. |
| 7 | it07_bundle_v2 | cross-page reconciliation over the whole collection (`koseki.bundle`, bundle_v2): one agent per register, all 42 pages as read-only context. Report: same person on several pages (disagreements, missing events), possible matches (same name + father or close birth date; same birth date + father with a different name), one-sided spouse marriages/divorces, missing parents with siblings' mothers and the father's marriages, sibling-order checks. Every lead is checked against the scan. | **92.5%** dev (test 87.7%, train 88.5%, all 88.9%) | 57 fields fixed, 0 broken. Every missing test event recovered; events 62→77%, parents 78→87%, birth 86→91%. Remaining misses are single-glyph misreads (dates, katakana) and translator renderings ("Maso" for マサヲ, ~12 fields). Only 10 of the 57 remaining date misses have the right value on any other page. |
| 8 | it08_verify_v3 | blind per-part date verification (year / month / day from one-glyph-edit candidates) + verify_v3 prompt, on it07 | 88.8% dev (test 85.2%, all 86.3%) | **Rejected.** 4 fixed, 29 broken: reading digits blind, without the cross-page context, the verifier overrides values the bundle had settled by agreement between pages (Mito 03-24, Riichi 05-10). Re-applying its verdicts offline under stricter policies (high confidence only, no dates, names only) at best ties it07 (+1 field). |

### What the OCR contributes (2026-11-10)

For the 15 hardest strings on the dev pages (the stubborn misses: ナカ, ハジメ, 拾壱日, 猪之助, キクヱ,
参男, 重太郎, 二男, シケノ …), neither yomitoku nor PaddleOCR output contains the correct string anywhere
on the page; the only hits are easy names the vision model already reads (矢野平七, キセ). On these
~1100 px scans the OCR engines add little: the vision model does the reading. ndlocr-lite (handwriting
models, the best brush engine in docs/ocr-baseline.md) is untested here because running it was blocked.

### Plateau analysis

Per-page reading has plateaued at ~86-88% on dev (89-90% excl. label errors; ceiling ≈ 96% as typed).
17 misses are shared by every synthesis run: the same glyphs fool every reader and verifier at this
resolution. Body characters are ~10 px tall; the notes' 300 dpi renders were ~3x larger.
Remaining levers, by expected value:
1. **Higher-resolution source scans** (the original PDF/scans, if they exist) — every stubborn miss is a
   glyph-resolution problem.
2. **Bundle-level reconciliation** (`koseki/bundle.py`): the same person is restated on several pages
   (and on the typed certificates); cross-page disagreements give the verifier real hypotheses, and
   events recorded on other pages (2 dev misses) can be carried over. Needs predictions for every page
   of a family bundle, i.e. a full 42-page run.
3. ndlocr-lite as a third OCR engine (needs permission).

## High-resolution originals (2026-11-11)

`koseki-pictures/*.pdf` (Adobe Scan for iOS, ~200 ppi; Kaneko 10 pages, Tagomori 4, Takagi 18,
Yano 9). Native JPEGs extracted with `pdfimages -j`; each dataset page matched to its original by
ORB features + RANSAC homography (`koseki/hires.py`; 900-1,600 inliers vs ≤140 for the runner-up),
then resampled onto the workbook page's frame at native resolution (median 1.78x the workbook
image), so layout and coordinates line up. **37 of 42 pages** have an original; the 5 Takagi
maternal pages do not (the Takagi PDF is the 18-page paternal bundle) and fall back to the
workbook image. Every tool now defaults to the original (`KOSEKI_SOURCE=hires`).

Side-by-side crops show the originals carry about the same information as the workbook images:
they are the same phone scan, only less downscaled. The ambiguous glyphs (Naka's 廿壱/拾壱, the ハ
under the X) are just as ambiguous in the original, so the gain is expected mainly on the ~10 px
body text, not on the stubborn name-panel glyphs.

**ndlocr-lite** (approved 2026-11-11) works only on full-height vertical strips (640 px, 160 px
overlap): on a whole page its 1024x1024 detector returns one page-sized garbage box. With strips
it reads long body lines coherently (福岡縣浮羽郡椿子村大字朝田六百五拾壱番地,
昭和弐拾四年八月拾日午後…) where the other engines garble them; like them it misses short katakana names.


## Verifier candidate coverage (2026-11-11)

After it07, only 8 of 57 remaining date misses had the true date among verify_v2's candidates.
Two causes: synthesis often writes common numerals (十, 一, 三), so the daiji swap table (拾↔廿,
壱↔弐↔参) never fired and the 拾-insertion produced invalid strings (拾十五日); and the real
confusions are broader than the table (六↔七, 拾↔七, 四↔参, a dropped 拾 in the year).
`koseki.candidates` now canonicalises to daiji and checks each date **part by part** (era year,
month, day): every number whose daiji spelling is one character away from what was read. That
covers 23 of the 39 train/dev date misses that have a prediction (whole-date lists would have
had a median of 33 options; per-part lists have ~10-15).

## Where the remaining errors are (after it07)

108 misses of 972 fields. Only 7 of the 57 date misses appear in **either** independent reader
draft, and only 10 on any other page: both readers, the synthesiser and the verifier read these
glyphs the same wrong way (or the translator's value is itself wrong; adjudication on dev found 4
of 38 disputes to be label errors). Better arbitration between passes cannot fix a value no pass
produced. About 12 parent fields are the translator's consistent "Maso" for マサヲ, plus
spelling slips such as "Hatusmi"; these are wrong when scored as typed.
## Blind check of the remaining misses (it07, 2026-11-11)

`koseki.blind_check`: for each of the 108 missed fields, a checker agent saw two readings, A and
B, in random order without knowing which was the translator's, read the scan, and chose
(`runs/blind_it07/`, answer key in `key/`, joined in `tally.json`).

| | all pages | test pages |
|---|---:|---:|
| scan supports the pipeline (answer key likely wrong) | 68 (37 high confidence) | 21 (7 high) |
| scan supports the translator (genuine misread) | 32 | 14 |
| unclear | 8 | 5 |

Spot checks agree with the checker: Chiyo's birth day is 十 stacked on 五 (15), not 廿五;
Toyo's day is 拾壱 (two glyphs, 11), not 弐拾壱; Katsumi (a grandson whose father was born
1879) cannot be born in 1885. Caveat: the checker is the same model family as the pipeline and
may share its glyph biases, so "supports the pipeline" is evidence, not proof.

Accuracy if the disputed labels are corrected: all pages 88.9% → 92.7% (high-confidence
verdicts only) to 95.9% (all); test 87.7% → 89.8% to 94.1%.

## Human review of flagged fields (option 3, 2026-11-11)

`koseki/flags.py` collects each field's doubt signals (reader drafts disagree, `uncertain` note,
verifier or bundle changed it, the per-part date verifier of it08 would change it, value
missing); `scripts/review_sim.py` ranks fields by those signals (weights = each signal's
precision on train+dev) and assumes a reviewer fixes every wrong field in the top X%.

Test pages, accuracy after reviewing the top X% of fields:

| answer key | no review | 10% | 15% | 20% | 30% |
|---|---:|---:|---:|---:|---:|
| as typed | 87.7% | 90.4% | 91.7% | 92.3% | 92.9% |
| blind-check disputes (high confidence) fixed | 89.8% | 92.3% | 93.5% | 94.1% | 94.4% |
| all blind-check disputes fixed | 94.1% | 96.3% | 97.2% | 97.2% | 97.5% |

The flags miss fields the pipeline read confidently and the translator typed differently,
which are mostly the disputed labels; so whether review reaches 95% depends on who is right
about those.

## Age / date checks and the AI identity judge (2026-11-20)

- **Checks** (`koseki.checks`): after cross-page reconciliation the tree had only 2 impossible
  combinations, both birth-order contradictions. The re-read agents (`koseki.reread`,
  `runs/it10_checked`) confirmed both readings on the scans and changed nothing:
  - Masumi's 続柄 is a bare 男 with no number. The pipeline had read that as "1st son"; a bare
    男 / 女 now means the order is unknown.
  - The other is the register's own inconsistent numbering, and stays flagged in the tree.
- **AI judge** (`koseki.judge`, `runs/it11_judge_v1`): 27 identity questions, 6 agents with the
  reviewer's answers as a casebook (never their own). It agreed with the reviewer on **27 / 27**,
  all at high confidence. That includes Shime / Shina, the one case where the reviewer overruled
  the rules.

## Phase 1 simplification (2026-11-20)

Stage ablation on it06 (all pages, names graded): reader_v2 alone 81.5%, reader_v3 alone 80.2%,
both + synthesis 83.3%, + check pass (verify_v2) 82.9%. The check pass is dropped
(`"verify": null` in `pipeline/configs/pipeline.json`); the second reader stays.

OCR hints, same 16 pages (8 dev + 8 train), with (it06) vs without (it12_nohints) the three
OCR engines' text in the prompt:

| stage | with OCR | without | change |
|---|---|---|---|
| reader_v2 | 82.2% | 77.0% | −5.3 |
| reader_v3 | 77.7% | 77.1% | −0.6 |
| synthesis | 83.4% | 80.5% | −2.9 (dev −1.3, train −4.4) |

The OCR text is worth about 3 points and costs little (a few KB of text per page against
roughly 336k tokens of agent work per page), so it stays.
Without OCR the agents were not cheaper either: about 363k tokens per page (5.8M for 16 pages,
all stages), against roughly 336k with it. The check pass hurt again on this run (synthesis
80.5% → 77.9% after it), which confirms dropping it.

`python -m koseki.pipeline run <name>` now runs every stage as headless `claude -p` agents
and logs each agent's cost (`python -m koseki.pipeline cost <name>`).

Cost, measured end to end with the runner on one 2-page register (`p1cost`,
takagi-maternal_kiyota): **$4.57, about $2.30 per page**:

| stage | agents | cost |
|---|---|---|
| read (2 readers + synthesis per page) | 6 | $4.12 |
| bundle | 1 | $0.22 |
| mentions | 1 | $0.23 |
| checks / judge (nothing to check or ask) | 0 | $0 |

Readers took about 1.5 minutes each. The synthesis agents took 13 minutes, mostly waiting out
three temporary API errors. Accuracy on these 2 pages was 89.7% (26 of 29 fields), against
93.1% for the best run (it10_checked), one field apart. The whole 42-page collection would cost
about $100, plus about $0.60 per 5 identity questions for the judge.

Folding the mentions step into the readers would save about 5% ($0.23 per register) but means
re-validating the readers, so it stays a separate step.

## Phase 2: scans only, no workbooks (2026-11-21)

New users have plain scans and no translations, so two things the readers had came from the
workbooks: the page crop (the hand-cropped workbook image, matched to the high-res PDF) and the
worked example (another register's translated page). Tested on the 8 dev pages, read from the
original PDFs through `koseki.collection add`:

| setup | dev accuracy |
|---|---|
| it06: workbook crop + a real translated page as the example | 88.8% (142/160) |
| it13: whole PDF page + invented example (`pipeline/examples/invented_page.json`) | 81.4% (131/161) |

The drop was almost all on two Kaneko pages. Re-running only those two separated the causes:

| Kaneko page | it06 | cropped + invented example | whole page | whole page again |
|---|---|---|---|---|
| 1-1 | 20 | 20 | 14 | 13 |
| 1-5 | 17 | 16 | 14 | 17 |

So the invented example does as well as a real one. The whole-page scan is the problem: the wide
security-paper margin shrinks the register in every view the readers get (the quadrant views
are fixed fractions of the page). `koseki.collection` now crops each scan to the register's
ruled frame (`frame_box`) and keeps the original next to it. Against the 37 hand-cropped
pages the frame crop overlaps 0.93 on average (lowest 0.86). Checked by eye where it differs:
what it leaves out is margin (the city's certification stamp, serial numbers, the issue
footer). A first version cut off a page's bottom row of name boxes, where handwriting breaks
the rulings; the top and bottom edges now grow through any band as inky as register content.

Cost on these busier pages (4-5 people each) was $4.28 per page, against $2.30 on the
2-3-person pages measured before; budget about $4 per page.

Final scans-only result with the frame crop (it15, 8 dev pages, invented example):
**82.6% (133/161)**, against 88.8% for it06. Seven of the eight pages read as before (120/141
against 122/140). The rest of the gap is Kaneko 1-1. All three runs from the PDF scan read one
child's birth month and mother one character off (拾壱/拾弐, チカ/ナカ). That made her record
fail to match the answer key (5 fields), which neither run from the workbook image did. On 8
pages a 1-2 point difference cannot be told from noise. Readers now use a translated page as
their example when the project has one (this dataset) and the invented page otherwise
(`koseki.run.exemplar_mode`).

## Handwriting reference sheet (it16, 2026-11-26)

Two-thirds of the remaining misses are one-glyph misreads (dates 49, names 28 of 108), so
readers and the synthesis agent were given a reference sheet: 27 date lines from other
Meiji–Showa documents (みんなで翻刻 Noto/Wajima papers and the Ina roster), each checked by eye
against its volunteer transcription, with notes on the traps: 十 stacked on the next numeral
(十一 like 士, 十四 like 古), 廿 against 十, 二十 written out, 五 against 六
(`pipeline/reference/`, config `reference_v1.json`, key `reference`). No katakana names: the
samples hold almost none.

Same 16 pages as the it06 read stage (8 dev + 8 train), reading stage only:

| | it06 (no sheet) | it16 (sheet) |
|---|---:|---:|
| all fields | 83.4% (286/343) | 81.4% (280/344) |
| dates | 99/127 | 97/127 |
| names | 64/71 | 63/71 |

9 fields fixed, 14 broken. The fixes are 5 dates on one page, the breaks dates on four others,
plus one person left out (4 fields). That is the churn between any two runs, not a gain.
Cost $77.92 ($4.87 a page against about $3.20, from reading the two sheet images in every
agent). **Rejected**: `pipeline.json` does not use the sheet.

## Owner's blind check of disputed dates (Phase 3, option 2, 2026-12-04)

15 date disputes drawn at random from the 45 distinct date misses left in the library, shown to
the owner (who does not read Japanese) as a shape-matching task: a red box round the one mark
that decides the date, that mark enlarged, and the two candidate shapes with a tip (count the
uprights: 十 / 廿 / 卅 / 卌; 六 against 七; one character or two), A/B in random order
(`review/option2/shapes.html`, not committed: real scans).

| scan matched | items |
|---|---:|
| the pipeline (answer key wrong) | 7 |
| the answer key (genuine misread) | 5 |
| can't tell | 3 (one skipped as too cursive) |

The owner agreed with the AI blind checker on 8 of 12; the 4 disagreements all had the checker
siding with the pipeline. Estimate: about 7 in 12 disputed dates are key errors, so true
accuracy is roughly 92-93% (90-94% given 12 answers), not 88.9%. The 12 verdicts are in
`eval/label_errors.json`; the 5 confirmed misreads were corrected in `library/`
(`library/owner_fixes.json`). One of them, Susumu's death, is written 16th on one register and
17th on another, and keeps both.

## Doubt signals on dates (option 1 groundwork)

Date fields of it07 (owner-confirmed key errors counted as right): 362 scored, 41 wrong.

| rule | dates re-read | wrong | right |
|---|---:|---:|---:|
| any signal | 201 | 37 | 164 |
| drafts and uncertain | 43 | 11 | 32 |
| alt (rejected per-part verifier) or verify | 46 | 19 | 27 |
| 3+ signals | 34 | 13 | 21 |

Even the best rule re-reads more right dates than wrong ones, and about half of the "wrong" ones
are key errors by the owner's check, so a perfect re-reader gains about 10 fields (1 point)
while putting 27 right ones at risk; it08 broke 29 to fix 4. The two best signals (alt, verify)
come from passes the simplified pipeline no longer runs. Zoomed re-reads were not run.
