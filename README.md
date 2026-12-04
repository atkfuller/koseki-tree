# koseki-tree-project

Reading Japanese koseki (family register) scans and turning them into English family-tree data.

## What's here

| path | what |
|------|------|
| `* Koseki Translation*.xlsx` | Source workbooks: one sheet per koseki page, holding the original scan, English name boxes and a translation table. Read-only inputs. |
| `scripts/build_dataset.py` | Splits the workbooks into untranslated images and translation records, with a train/test split. |
| `koseki/`, `pipeline/` | The code, and the agents' prompts and configs. |
| `collection/`, `library/`, `tree/` | Your registers' scans, everything read from them, and the family tree. Private: gitignored. |
| `dataset/` | The generated dataset. See [`dataset/README.md`](dataset/README.md) for the format and [`dataset/QA_REPORT.md`](dataset/QA_REPORT.md) for issues found in the translations. |

## Setup

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
brew install poppler          # pdfimages / pdftoppm, to take pages out of PDFs
```

You also need [Claude Code](https://claude.com/claude-code) installed and signed in: every
reading step runs as a Claude Code agent (`claude -p`).

Optional, for a little more accuracy (about 3 points): the three OCR engines whose text the
readers get as hints, each in its own virtual environment under `.venvs/`:
`.venvs/paddle` (paddleocr 3.3, paddlepaddle 3.2), `.venvs/yomitoku` (yomitoku), and
`.venvs/ndl` with [ndlocr-lite](https://github.com/ndl-lab/ndlocr-lite) checked out in
`.venvs/ndlocr-lite-src`. `scripts/ocr/run_engine.py` runs them; engines that are not
installed are skipped.

## The web app (local)

    .venv/bin/python -m koseki.web          # then open http://127.0.0.1:8765

A small website on this computer: start a family, upload each register's scans (a PDF or a photo of
each page), see the estimated cost and time, tick to confirm a spending cap, and watch the reading
run stage by stage; then open the family tree or download the GEDCOM. Each family is its own
workspace under `workspaces/` (private, never committed), read by the same pipeline with
`KOSEKI_HOME` pointing at it, so families never mix and no translated pages from another family are
used as examples. The registers this project has already read appear as a read-only demo that
opens instantly at no cost. Reading uses this computer's Claude account; the run stops starting new
agents once it reaches the cap (`KOSEKI_BUDGET_USD`), and starting it again continues where it left off.

## Add your own registers (scans only)

    .venv/bin/python -m koseki.collection add yamada_taichi_1 "Yamada koseki.pdf" --pages 1-4
    .venv/bin/python -m koseki.collection add yamada_kanbei_1 photo1.jpg photo2.jpg
    .venv/bin/python -m koseki.pipeline update add_yamada      # read what is new, rebuild tree/
    open tree/index.html

The viewer has three views: **Tree** (parents with their children below; the + under a person
opens their spouses and children; adopted children hang from a dotted line), **List**, and
**Households**: each register as a household, with its head and address, how it passed from one
head to the next (家督相続) or split off as a branch household (分家), and who joined and left.
A person's details list the households they belonged to.

`add` copies the page scans into `collection/` (private), crops each to the register's ruled
frame (wide margins make the text smaller in every view the readers get; the original is kept,
`--no-crop` skips this) and prepares them for reading. Read from plain scans this way, the 8
test pages scored 82.6% against 88.8% with the hand-cropped workbook images: seven of the
eight pages read as before (docs/hillclimb.md).
`update` reads only registers not read before and keeps every result in `library/`
(private), so each update adds to the same tree. In Claude Code you can also just ask, e.g.
"add my family register from ~/Downloads/koseki.pdf": the project skill
(`.claude/skills/koseki/`) knows these steps.

## Show it to others: the demo

    .venv/bin/python -m koseki.demo     # demo/index.html

The same tree with every name, date and place invented, and no scans. It refuses to write
anything if a real name, place, page id or date is left. The family's shape (who is whose
child or spouse) is still real.

## Run everything (scans → family tree)

    .venv/bin/python -m koseki.pipeline run <name>                    # every page; builds tree/
    .venv/bin/python -m koseki.pipeline run <name> --pages <id>,<id>  # some pages; tree in runs/<name>_tree/
    .venv/bin/python -m koseki.pipeline cost <name>                   # agents, minutes and cost per stage

Each stage runs as headless Claude Code agents (`claude -p`, `--parallel 6` at a time), so
Claude Code must be installed and signed in. The stages, in order (`pipeline/configs/pipeline.json`):

1. **read**: two readers per page (with three OCR engines' text as hints), then a synthesis
   agent that combines them.
2. **bundle**: one agent per register reconciles the people across its pages.
3. **mentions**: people named only in the text (spouses in marriage records and so on).
4. **checks**: age / date checks; impossible readings are re-read on the scans.
5. **judge**: the AI judge decides the "same person?" questions; then the final tree.

A run that stops part-way resumes when you rerun the same command (finished agents are not
run again). `--dry-run` writes the first stages' task files without starting agents.

Cost: about $2.30 to $4.30 per page, more for pages with more people on them; almost all of it
is the reading step (measured; see docs/hillclimb.md). Budget about $4 per page.

## Family tree

    .venv/bin/python -m koseki.tree build                    # from the best run (it07_bundle_v2)
    .venv/bin/python -m koseki.tree build runs/it09_reviewed # e.g. after human review
    open tree/index.html                                     # the viewer (#P001 opens a person, #P001/line their close family)

Writes `tree/` (gitignored: real names):

- `records.json`: every person entry read on every page, one record each (`record_id` = `<page>#<cell>`),
  with names (ja/en), sex, birth, 続柄, parents as written, events and life story.
- `tree.json`: the family tree.
  - `people`: one node per real person, with `id` (`P…`, or `S…` for someone named only as a parent),
    names, sex, `birth`/`death` (ISO and Japanese, lunisolar flag), `events`, `father`, `mother`,
    `spouses`, `children`, `sources` (every page and cell they appear on) and `flags`.
  - `relationships`: `parent` edges (`parent`, `child`, `role`) and `spouse` edges (`people`,
    `marriage`, `divorce` dates).
  - `families`: couples with their children (the GEDCOM grouping).
  - `to_review`: merges and conflicts a person should confirm.
- `tree.ged`: the same tree as GEDCOM 5.5.1 (UTF-8) for Ancestry, MyHeritage, Gramps and similar.
  Dates before 1873 use the Japanese lunisolar calendar and are written as `INT <year> (<Japanese date>)`.

Matching: the same person is merged when the given name matches and either the birth date matches,
or the birth year and the father both match. It is merged and flagged when the father matches and
the births are up to 3 years apart, or when the birth date and father match but the name was read
differently. Records with different sex, or two records on one page with different births, are never merged.
Against the answer key, this makes no wrong merges and misses 3 (on pages where both the name and the
birth date were misread).

### Who is in the tree

- **Entries**: everyone with their own cell in a register.
- **Named only as a parent** (`kind: parent_only`): fathers and mothers named in a child's cell.
- **Named in a record** (`kind: mentioned`): spouses named in marriage / divorce records, and
  people named only in the running text (adoptive parents, an in-law's father or brother ...).
  The text is read by an agent per register (`python -m koseki.mentions prepare <run_id>`, prompt
  `pipeline/prompts/mentions_v1.md`); build with `--mentions runs/<run_id>`. Officials and other
  non-relatives are kept in `other_named` and shown in the related person's details.
- **Inferred** (`kind: inferred`): children the birth order implies but no record names (a 3rd
  daughter means a 1st and 2nd daughter), with a birth range from the recorded siblings.

Wives appear under their birth name, with the surname they married into kept apart
(`married_surnames_en`). When a child's recorded mother does not match the father's wife by
name (a misread, or a different surname), the mother is the wife he was married to at the birth.

### Age and date checks (re-read impossible readings)

    .venv/bin/python -m koseki.checks                              # problems in tree/tree.json
    .venv/bin/python -m koseki.reread prepare it10_checked         # one task per few problems
    # run the tasks (one agent each), then:
    .venv/bin/python -m koseki.reread apply it10_checked           # corrected translations in runs/it10_checked/pred

The checks look for:

- a mother under 14 or over 50, or a father under 15 or over 70, at a birth;
- a child born after the mother's death, or more than 10 months after the father's;
- marriage, divorce or adoption before birth or after death, or a marriage under 12;
- a divorce before the marriage, or a life over 105 years;
- brothers or sisters whose birth order (続柄) contradicts their birth dates;
- children of the same parents born 1–270 days apart.

An agent re-reads exactly the characters involved on the scans (`pipeline/prompts/reread_v1.md`)
and changes a reading only when the scan supports the new reading and it resolves the problem.
Problems still left after rebuilding are flagged on the people involved ("Date check: ...").

### AI judge: same person or not

    .venv/bin/python -m koseki.tree build runs/it10_checked --mentions runs/it09_mentions_v1
    .venv/bin/python -m koseki.judge prepare it11_judge_v1         # questions from tree/identity_questions.json
    # run the tasks (one agent per 5 questions), then:
    .venv/bin/python -m koseki.judge score it11_judge_v1           # agreement with past human answers
    .venv/bin/python -m koseki.tree build runs/it10_checked --mentions runs/it09_mentions_v1 --judge runs/it11_judge_v1

Every uncertain identity choice the builder makes is a question for the judge:

- merges where the pages disagree;
- near misses that were not merged;
- mothers matched to the father's wife;
- spouses or parents written differently;
- people in the text matched to someone already in the tree.

Each agent sees both sides laid out (names, dates, parents, spouses, children, pages, life story),
zooms into the register scans when a misread could explain a difference, and uses a family
historian's past answers and notes (`labels/identity_labels.jsonl`) as worked examples. An agent
never sees the answer to its own questions, so `score` is a fair test. When it is not sure it
still gives its best guess, and the people involved get a "check" note with its reasoning.
Answers a person gave in `tree/identity-decisions.json` still take precedence.
