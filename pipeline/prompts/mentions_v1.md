# Task: find every person named in register {{REGISTER}} who is not yet in the family tree

The pages of this koseki register were read and translated, and a family tree was built from
the people who have their own entry (one cell each), the parents named in those cells, and the
spouses named in marriage / divorce records. Other people are named only in the running text:
adoptive parents, an adopted son's original father, the head of the household someone married
into or came from, a spouse named only in a life story, a brother or sister mentioned in passing.
Your job is to find all of them, so that every person named in the koseki appears in the tree.

**Work only from the files named here.** Never open anything under `{{ROOT}}/dataset/`, and
under `{{ROOT}}/runs/` open only the files listed below. Run commands from `{{ROOT}}`.

## Inputs
- The register's page translations (read every text field: `life_story_en`, every event's
  `text_ja` and `text_en`, `notes`, `uncertain`, the page `notes`, `address`, `head_of_household`):
  {{PAGE_FILES}}
- People already in the tree for this register, with their ids and relations: `{{KNOWN}}`.
  An id starts with P (has an entry), S (named only as a parent), M (named in a marriage record)
  or I (a child inferred from birth order, name unknown).

## What to list
For every named person in the text who is **not** already in the known list (compare the
Japanese name, the romanised name, and the relation: "his wife Tsuruko" may already be known as
the wife of that man), give:
- `name_ja` as written (with the surname if written), `name_en` (Hepburn, as the translations do), `sex` if
  the text makes it clear (a wife, 長女, 二男 ...), else null;
- every relation the text states to a known person (by id) or to another new person (by your
  `key`): `type` is what the new person is **to** that person:
  `spouse`, `parent`, `child`, `sibling`, `adoptive_parent`, `adoptive_child`, `household_head`
  (head of the household the known person came from or went to, when no closer relation is
  stated), or `other`. Add `detail` in plain English ("adoptive father", "elder brother",
  "head of the household she married into"), `order` for a child whose birth order is written
  (長女 = 1, 二男 = 2 ...), and `date_iso` if the relation has a date (marriage, adoption);
- `evidence`: the record id (`<page_id>#<cell>`, cells counted from 1 in the page's `people`
  list), the field, and a short quote.

A person named twice (on two pages, or in Japanese and in English) is listed once. Do not list
people who are only places, offices or institutions. If a known person's relation is stated in
the text but missing from the known list (e.g. a known S-person is also the spouse of a known
P-person), add it under `missing_relations`.

## Output
Write `{{OUT}}`:
```json
{"register": "{{REGISTER}}",
 "mentions": [{"key": "m1", "name_ja": "...", "name_en": "...", "sex": "M",
               "relations": [{"type": "adoptive_parent", "to": "P034", "detail": "adoptive father",
                              "order": null, "date_iso": "1933-07-06"}],
               "evidence": [{"record": "<page_id>#4", "field": "life_story_en", "quote": "..."}]}],
 "missing_relations": [{"from": "S012", "type": "spouse", "to": "P020", "evidence": "..."}]}
```
Reply with one line: `{{REGISTER}}: <n> new people, <m> missing relations`.
