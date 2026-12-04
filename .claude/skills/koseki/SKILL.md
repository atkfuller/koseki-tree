---
name: koseki
description: Add Japanese family registers (koseki) from scans or photos and build or update the family tree from them, see what a run costs, or make the shareable demo with invented names. Use when the user wants to add a koseki, register, PDF or page photos of a family register, read or translate one, update or open the family tree, or show the project to someone.
---

# Koseki family tree

This project reads Japanese family registers (koseki) from scans with Claude Code agents and
builds an English family tree (a viewer, `tree.json` and a GEDCOM file for genealogy sites).
Run every command from the project root.

## Privacy, always
Registers hold real people's names. `collection/`, `library/`, `tree/`, `runs/`, `cache/` and
`dataset/` stay on this computer: never publish, upload or paste their contents anywhere, and
never open `dataset/` (the answer key used for testing). To show the project to others, use
the demo (last section), and ask the user before sharing even that.

## Add a register
A register is one household's koseki, usually several pages. Ask the user for the files
and a short name if they did not give one (lower case, like `yamada_taichi_1`; the part before
the first `_` is the family name).

    .venv/bin/python -m koseki.collection add <name> <scan.pdf>                # every PDF page
    .venv/bin/python -m koseki.collection add <name> <scan.pdf> --pages 3-10   # a range of one PDF
    .venv/bin/python -m koseki.collection add <name> page1.jpg page2.jpg       # photos, in page order
    .venv/bin/python -m koseki.collection list

A PDF from a scanning app has one register page per PDF page. If one PDF holds several
registers, add each with its own `--pages` range: look at the pages first if the user is
unsure where one register ends (each register starts with a page naming the 本籍 and 戸主).
`add` crops each scan to the register's ruled frame (keeping the original); if a page looks
cut off in the tree's scan view, re-add that register with `--no-crop`. It also runs the OCR
engines that are installed (they help the readers a little; missing
ones are skipped).

## Read them and update the tree

    .venv/bin/python -m koseki.pipeline update <run-name>    # e.g. update add_yamada

This reads only the registers not read yet (two readers and a combining step per page, then
one agent per register to reconcile its pages), finds people named only in the text, checks
ages and dates, lets the AI judge decide "same person?" questions, and rebuilds `tree/`.
Results are kept in `library/`, so the next update only does new work. It runs `claude -p`
agents in the background and can take a while (roughly 5–10 minutes per register with 6 agents at a time).
If it stops, run the same command again: it picks up where it left off.

**Cost:** about $2.30 to $4.30 per page, more for busy pages (see `python -m koseki.pipeline
cost <run-name>` afterwards). Tell the user the estimate (pages × about $4) and get a yes
before starting an update.

## Look at the tree
`open tree/index.html`: click a person for their details, their register pages (scans), the
households they belonged to and anything flagged to check. The Households tab shows each register
as a household: how it passed from head to head or branched off, and who joined and left. `tree/tree.ged` imports into Ancestry, MyHeritage, Gramps and others.

Readings are not perfect (about 85–90% of fields right on test pages). Flags in the tree mark
what was uncertain: a date that cannot be right, two records that may be one person, a
person whose name was read two ways. Point the user to them rather than presenting the tree as
certain.

## Shareable demo

    .venv/bin/python -m koseki.demo          # writes demo/index.html

The same tree with every name, date and place invented (checked against every real one), no
scans. The family's shape (who is whose child or spouse) is still the real one; ask the user
before sharing it.
