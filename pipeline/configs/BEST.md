# Current best pipeline: it06 + it07 (scored as typed)

| split | pages | accuracy |
|---|---:|---:|
| dev (8 train pages used for decisions) | 8 | 92.5% (148/160) |
| train (excl. dev) | 26 | 88.5% (432/488) |
| **test (held out: 4 registers)** | 8 | **87.7% (284/324)** |
| all | 42 | 88.9% (864/972) |

Per page (`pipeline/configs/full_v1.json`, stages `[[.r1, .r2], [.synth], [.verify]]`):
1. reader_v2 and reader_v3 drafts in parallel (independent; different prompts decorrelate errors)
2. synth_v1 over both drafts (`koseki.diff`, every disagreement resolved against the zoomed scan)
3. verify_v2 blind forced choice on high-risk fields, non-null choices applied

Then per register (`pipeline/configs/bundle_v2_on_it06.json`, stage `[.bundle]`):
4. bundle_v2: cross-page reconciliation against the whole collection (`koseki.bundle` report:
   same person on several pages, possible matches, one-sided spouse events, missing parents,
   sibling order); each lead checked against the scans; only the register's own pages written.

Inputs: high-resolution originals (`koseki-pictures/`, 37 of 42 pages; workbook image otherwise),
decoloured page + colour + quadrants + zoom tool + 100 px grid; OCR hints from ndlocr-lite,
yomitoku and PaddleOCR on the decoloured original; dates via koseki.dates; kana via koseki.names;
self-check via koseki.check.

Tried after it07 and rejected: per-part blind date verification (it08_verify_v3): 4 fixed, 29
broken (it overrides values the bundle settled from cross-page agreement); no apply policy beats
skipping it.
