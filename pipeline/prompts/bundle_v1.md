# Task: reconcile one family's koseki bundle across pages — {{FAMILY}}

Each page of this family's register bundle has already been read and translated, one page
at a time. The same person usually appears on several pages (their own register, their
parents', their spouse's), and the pages restate the same facts. You now look across the
whole bundle: where pages disagree about the same person, at least one page was misread; and
an event recorded on one page is a fact about that person on every page.

**Work only from the files named here.** Never open anything under `{{ROOT}}/dataset/`, and
under `{{ROOT}}/runs/` open only the files listed below. Run commands from `{{ROOT}}`.

## Inputs
- Page predictions (one JSON per page, all the same schema): {{BASE_FILES}}
- Cross-page report: `{{REPORT}}` — people found on several pages with the fields that
  disagree, events missing on some pages, and sibling birth-order contradictions. It matches
  people conservatively (same given name and the same birth date, or the same birth year and
  father); families reuse names across generations, so never merge people on the name alone.
- Page views: `{{VIEWS_ROOT}}/<page_id>/full.png`, `full_grid.png` (100 px grid), `q_*.png`.
- `.venv/bin/python -m koseki.zoom <page_id> x0 y0 x1 y1 [scale] [--color]` → a crop path to view with Read.
- `.venv/bin/python -m koseki.dates '<Japanese date>'` → ISO.  `.venv/bin/python -m koseki.check <file>`.

## Procedure
1. Read the report. For every **disagreement** about the same person (name, birth date,
   続柄 order, parents): zoom the relevant cell on each page involved and decide which page's
   reading the glyphs support — compare the clearest writing of each, since different clerks
   and copies are legible in different places. Fix the page(s) that are wrong. If the glyphs
   genuinely don't decide, leave the pages as they are.
2. For every **sibling-order contradiction**: re-read the 続柄 of each sibling involved.
3. For every **event missing on a page** (a dated marriage, divorce, death or adoption read on
   another page for the same person): first confirm on the source page that the event is
   really recorded for this person, then add it to the person on the other page(s) with
   `"source_page": "<page_id>"`, and mention it in their life_story_en.
4. Change nothing else. Do not add or remove people.
5. Write every page of the bundle (changed or not) to `{{OUT_DIR}}/<page_id>.json`, adding a
   top-level `"bundle_changes"` list to each:
   `{"person": ..., "field": ..., "before": ..., "after": ..., "evidence": "<pages and what you saw>"}`.
   Keep `order`, `sex`, `relationship_en`, `name_en`, `*_iso` consistent with any `*_ja` you change
   (dates via koseki.dates). Run koseki.check on each changed page.

Reply with one line: `{{FAMILY}}: <n> changes across <m> pages`.
