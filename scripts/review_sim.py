"""Human-review simulation: how much accuracy does reviewing the top-flagged fields buy?

    .venv/bin/python scripts/review_sim.py

Ranks every predicted field of it07 by its doubt signals (koseki.flags; signal weights = their
precision on train+dev), assumes a reviewer fixes every wrong field in the top X%, and prints
accuracy per split, against the answer key as typed and with the blind-check disputes fixed.
"""
import json, sys, itertools
from pathlib import Path
sys.path.insert(0, '.')
from koseki.flags import load_flags, reviewable_fields
from koseki.score import NameJudge, score_page
FINAL, DRAFTS, ALT = Path('runs/it07_bundle_v2'), Path('runs/it06_full_v1'), [Path('runs/it08_verify_v3')]
TEST = ('kaneko_chotaro_1', 'tagomori_tokichi_1', 'takagi-paternal_jutaro_1', 'yano_heishichi_1')
judge = NameJudge()
data = []
for f in sorted((FINAL / 'pred').glob('*.json')):
    final, fl = load_flags(FINAL, f.stem, DRAFTS, ALT)
    pg = score_page(f.stem, final, judge)
    data.append((f.stem, reviewable_fields(final), fl, pg))
SIGNALS = ['drafts', 'uncertain', 'verify', 'bundle', 'alt', 'missing']
def evaluate(use, split):
    rev = tot_rev = correct = total = caught = wrong = 0
    for pid, nrev, fl, pg in data:
        if (split == 'test') != pid.startswith(TEST):
            continue
        fl2 = {k for k, v in fl.items() if set(v) & use}
        rev += len(fl2); tot_rev += nrev
        for pp in pg['people']:
            for fld in pp['fields']:
                total += 1
                if fld['ok']:
                    correct += 1; continue
                wrong += 1
                if pp['pred_index'] is not None and (pp['pred_index'], fld['field']) in fl2:
                    caught += 1
    return rev / tot_rev, caught, wrong, correct / total, (correct + caught) / total
for split in ('train+dev', 'test'):
    print('==', split)
    for k in range(1, len(SIGNALS) + 1):
        for use in itertools.combinations(SIGNALS, k):
            if k not in (1, len(SIGNALS)) and use != ('drafts', 'uncertain', 'verify', 'bundle', 'missing'):
                continue
            r, c, w, a0, a1 = evaluate(set(use), split)
            print(f"{'+'.join(use):45s} review {r:5.1%} of fields  catches {c}/{w} errors  {a0:.1%} -> {a1:.1%}")

print('\n== ranked review (signal weights learned on train+dev)')
from koseki.flags import values
import json as _j
def records(split):
    recs, total, correct = [], 0, 0
    for pid, nrev, fl, pg in data:
        if (split == 'test') != pid.startswith(TEST):
            continue
        final = _j.loads((FINAL / 'pred' / f'{pid}.json').read_text())
        errs = set()
        for pp in pg['people']:
            for fld in pp['fields']:
                total += 1
                if fld['ok']: correct += 1
                elif pp['pred_index'] is not None: errs.add((pp['pred_index'], fld['field']))
        for i, p in enumerate(final['people']):
            for f in values(p):
                recs.append((fl.get((i, f), []), (i, f) in errs))
        # errors on fields the pipeline left out entirely (cannot be ranked): never caught
    return recs, total, correct
tr, ttot, tcor = records('train+dev')
prec = {}
for s in SIGNALS:
    hits = [e for sig, e in tr if s in sig]
    prec[s] = (sum(hits) + 0.5) / (len(hits) + 2)
print({k: round(v, 2) for k, v in prec.items()})
def score(sig):
    q = 1.0
    for s in sig: q *= 1 - prec[s]
    return 1 - q
for split in ('train+dev', 'test'):
    recs, total, correct = records(split) if split == 'test' else (tr, ttot, tcor)
    ranked = sorted(recs, key=lambda r: -score(r[0]))
    out = []
    for frac in (0.05, 0.10, 0.15, 0.20, 0.25, 0.30):
        n = int(len(ranked) * frac)
        caught = sum(e for _, e in ranked[:n])
        out.append(f"{frac:.0%}->{(correct + caught) / total:.1%}")
    print(split, f"base {correct/total:.1%}", ' '.join(out))

print('\n== same, counting blind-check "scan supports pipeline" fields as correct')
bl = _j.loads(Path('runs/blind_it07/tally.json').read_text())
for conf_set, label in ((('high',), 'high-confidence only'), (('high', 'medium', 'low'), 'all')):
    fixed = {(r['page_id'], r['row'], r['field']) for r in bl if r['class'] == 'pipeline' and r['confidence'] in conf_set}
    for split in ('train+dev', 'test'):
        recs, total, correct = [], 0, 0
        for pid, nrev, fl, pg in data:
            if (split == 'test') != pid.startswith(TEST): continue
            final = _j.loads((FINAL / 'pred' / f'{pid}.json').read_text())
            errs = set()
            for pp in pg['people']:
                for fld in pp['fields']:
                    total += 1
                    if fld['ok'] or (pid, pp['row'], fld['field']) in fixed: correct += 1
                    elif pp['pred_index'] is not None: errs.add((pp['pred_index'], fld['field']))
            for i, p in enumerate(final['people']):
                for f in values(p):
                    recs.append((fl.get((i, f), []), (i, f) in errs))
        ranked = sorted(recs, key=lambda r: -score(r[0]))
        out = [f"{fr:.0%}->{(correct + sum(e for _, e in ranked[:int(len(ranked)*fr)])) / total:.1%}" for fr in (0.05, 0.10, 0.15, 0.20, 0.30)]
        print(f"{label:22s} {split:10s} base {correct/total:.1%}", ' '.join(out))
