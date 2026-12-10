"""Network data for the user interface: element list (lines, transformers, ratings) and map geometry. Both are cached
in the case working folder."""
import os, re, glob, json


def elements(case):
    f = os.path.join(case.work, 'elements.json')
    if os.path.exists(f): return json.load(open(f))
    from . import dssnet
    out = dssnet.element_list(case); json.dump(out, open(f, 'w')); return out


def _b(s): return s.split('.')[0].lower()


def map_data(case):
    f = os.path.join(case.work, 'map.json')
    if os.path.exists(f): return json.load(open(f))
    src = os.path.join(case.src, case.meta['opendss'])
    xy = {}
    for fn in sorted(glob.glob(src + '/**/[Bb]uscoords.dss', recursive=True)) + sorted(glob.glob(src + '/**/[Bb]uscoords.csv', recursive=True)):
        for line in open(fn):
            p = re.split(r'[,\s]+', line.strip())
            if len(p) >= 3:
                try: xy[p[0].lower()] = (float(p[1]), float(p[2]))
                except ValueError: pass
    seg_x, seg_y, sw_x, sw_y, op_x, op_y = [], [], [], [], [], []
    for fn in sorted(glob.glob(src + '/**/Lines.dss', recursive=True)):
        for line in open(fn):
            if not line.startswith('New Line'): continue
            m1 = re.search(r'bus1=(\S+)', line, re.I); m2 = re.search(r'bus2=(\S+)', line, re.I)
            if not (m1 and m2): continue
            a, c = _b(m1.group(1)), _b(m2.group(1))
            if a not in xy or c not in xy: continue
            off = re.search(r'enabled=(n|false)', line, re.I)
            X, Y = (op_x, op_y) if off else (seg_x, seg_y)
            X += [round(xy[a][0], 6), round(xy[c][0], 6), None]; Y += [round(xy[a][1], 6), round(xy[c][1], 6), None]
    feeder_bus = {}
    for c in case.cust:
        if c['bus'] in xy: feeder_bus.setdefault(c['feeder'], []).append(c['bus'])
    fx = {fd: ([round(xy[b][0], 6) for b in bs], [round(xy[b][1], 6) for b in bs]) for fd, bs in feeder_bus.items()}
    out = dict(has_coords=bool(xy), lines=dict(x=seg_x, y=seg_y), open_ties=dict(x=op_x, y=op_y),
               customers={fd: dict(x=v[0], y=v[1]) for fd, v in fx.items()},
               xy={k: [round(v[0], 6), round(v[1], 6)] for k, v in xy.items()})
    json.dump(out, open(f, 'w')); return out
