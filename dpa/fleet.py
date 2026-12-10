"""Fleet placement. A home can host a unit if it is residential, sits behind a service transformer, and the transformer's
hosting limit is not exhausted. With m = min(charge limit, discharge limit, residential homes) slots behind a transformer,
the m homes are drawn with a seed fixed by the transformer name. A fleet of share s on a feeder takes round(s x residential
homes of the feeder) units at random (seed) from the hostable homes of that feeder."""
import zlib, json, collections, numpy as np


def hostable(case, rows, feeder=None):
    hrows = {r['xf']: r for r in rows}
    by = collections.defaultdict(list)
    for i, c in enumerate(case.cust):
        if c['cls'] == 'res' and c['xf'] and (feeder is None or c['feeder'].endswith(feeder)): by[c['xf']].append(i)
    slots = []
    for x in sorted(by):
        ids = by[x]; r = hrows[x]; m = min(r['m_ch_slow'], r['m_ex_4h'], len(ids))
        slots += ids if m >= len(ids) else sorted(np.random.default_rng(zlib.crc32(x.encode())).choice(ids, m, replace=False).tolist())
    nres = sum(len(v) for v in by.values())
    return sorted(slots), nres


def on_feeder(case, rows, feeder, share, seed=20261103):
    slots, nres = hostable(case, rows, feeder)
    N = min(int(round(share * nres)), len(slots))
    return sorted(np.random.default_rng(seed).choice(slots, N, replace=False).tolist()) if N else []


def all_feeders(case, rows, share, seed=20261103, shares=None):
    """share of residential homes on every feeder (shares: optional per-feeder override {feeder: share})"""
    out = []
    for f in case.feeders():
        s = (shares or {}).get(f, share)
        out += on_feeder(case, rows, f, s, seed) if s > 0 else []
    return out


def from_case_file(case, name, file_order=False):
    """a fleet stored with the case; file_order keeps the stored order (it fixes which home gets which random draw)"""
    spec = case.meta['fleets'][name]
    F = json.load(open(case.extra(spec['file'])))[spec['key']]
    ids = [int(i) for i in F['res_hs1'] + F['res_recv']]
    return ids if file_order else sorted(ids)
