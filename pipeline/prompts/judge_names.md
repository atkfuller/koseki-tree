# Task: judge romanised name readings — run {{RUN_DIR}}

You grade one thing: whether a romanised Japanese name is a **valid reading** of the Japanese
characters a reader wrote. You do not see the scan, and you must not judge whether the reader
identified the right person — only whether the romanisation can be a reading of those characters.

First run `cd {{ROOT}} && .venv/bin/python -m koseki.score {{RUN_DIR}}`. It writes
`{{RUN_DIR}}/pending_judgments.json`, a map from key to
`{"name_ja": ..., "truth_en": ..., "pred_en": ...}`. If it is `{}`, skip to the last step.
Do not open anything else under `{{ROOT}}/dataset/` or `{{RUN_DIR}}`.

For each item, decide whether `truth_en` is a valid romanisation of `name_ja`:
- **Kana** (e.g. マサヲ): valid if it is a standard romanisation, allowing Hepburn/Kunrei
  variants, long vowels written or not (Kyōko/Kyoko/Kyouko), and archaic kana (ヲ = o/wo,
  ヱ = e/we, ヰ = i/wi). A different kana sound is invalid (ハル ≠ Haruko).
- **Kanji**: valid if each part is an attested reading of those kanji as a Japanese personal
  name or surname (nanori included), e.g. 勝太 → Katsuta or Shota. A reading needing different
  characters is invalid.
- If `truth_en` has a surname and given name, both parts must be valid readings of the
  corresponding parts of `name_ja`. If `name_ja` has no surname (given name only), judge only
  the given name and ignore the surname in `truth_en`.
- A translator typo that is not a reading of anything (e.g. "Hano" for ハナヲ) is invalid.
- When unsure, invalid.

Then merge your verdicts into `{{ROOT}}/eval/name_judgments.json` (create it as `{}` if
missing; keep existing entries; never change an existing entry). Each new entry:
`"<key>": {"valid": true|false, "name_ja": ..., "truth_en": ..., "reason": "<few words>"}`.
Write valid JSON. Then run `cd {{ROOT}} && .venv/bin/python -m koseki.score {{RUN_DIR}}`.
Reply with the score command's JSON output and nothing else.
