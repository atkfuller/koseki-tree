"""Prompt templates must not contain any name or date from dev/test ground truth."""
import json
import re
from pathlib import Path

import pytest

from koseki.run import DEV_PAGES
from koseki.preprocess import pages

PROMPTS = sorted(Path("pipeline/prompts").glob("*.md"))
# reader_v1 predates this check and is kept unchanged as the iteration-1 record.
PROMPTS = [p for p in PROMPTS if p.stem != "reader_v1"]
# the invented worked example the readers get when no translated pages exist
PROMPTS += sorted(Path("pipeline/examples").glob("*.json"))


def truth_tokens():
    ids = set(DEV_PAGES) | {r["page_id"] for r in pages("test")}
    toks = set()
    for pid in ids:
        rec = json.loads(next(Path("dataset").glob(f"*/translations/{pid}.json")).read_text())
        for p in rec["people"]:
            text = " ".join(str(p.get(k) or "") for k in ("name", "relationship", "life_story"))
            toks |= {w for w in re.findall(r"[A-Z][a-z]{3,}", text)}
            if p["birth"]["iso"]:
                toks.add(p["birth"]["iso"])
    generic = {"Daughter", "Married", "Died", "Born", "Divoced", "Divorced", "Fukuoka", "Ukiha", "Same", "Adopted",
               "Brazil", "Paulo", "Japan", "Younger", "Sister", "Brother", "Older", "With", "From", "Moved", "Date",
               "None", "Noroeste", "Ikuha", "Line", "Unknown", "Settle", "Land", "Home", "City", "Oita", "Asakura"}
    return toks - generic


@pytest.mark.parametrize("prompt", PROMPTS, ids=lambda p: p.stem)
def test_no_truth_tokens(prompt):
    text = prompt.read_text()
    hits = sorted(t for t in truth_tokens() if re.search(rf"\b{re.escape(t)}\b", text))
    assert not hits, f"{prompt.name} contains ground-truth tokens: {hits}"
