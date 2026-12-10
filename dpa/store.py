"""Saved runs: DATA_DIR/runs/<id>.json (full result) and <id>.meta.json (name, kind, case, time, key numbers)."""
import os, json, time, uuid, csv, io
from . import paths


def _summary(kind, r):
    try:
        if kind == 'restoration':
            m = r['modes']; s = {}
            for k, v in m.items():
                s[f'{k}_restored_mw'] = v['restored_mw']; s[f'{k}_customers'] = v['n_restored']; s[f'{k}_critical_pct'] = v['critical_restored_pct']
            if r.get('compare'): s['gain_pct'] = r['compare']['restored_mw_gain_pct']
            s['area_demand_mw'] = next(iter(m.values()))['area_demand_mw']; s['start'] = r['info']['start_label']
            return s
        if kind == 'relief':
            return {f'{k}_max_pct': v['max_loading_pct'] for k, v in r['strategies'].items()} | dict(units=r['info']['units'], day=r['info']['day_label'])
        if kind == 'ride':
            c = r['cases'][0]; return dict(homes=r['info']['homes'], **{k: v for k, v in c.items() if k.startswith('through')}, avoided=c['outage_hours_avoided_share'])
        if kind == 'finance':
            return {x['key']: x['simple_payback_itc'] for x in r['rows'][:5]}
    except Exception:
        return {}
    return {}


def save(kind, case_id, name, params, result, group=None):
    rid = time.strftime('%Y%m%d-%H%M%S') + '-' + uuid.uuid4().hex[:4]
    meta = dict(id=rid, kind=kind, case=case_id, name=name or f'{kind} {time.strftime("%m-%d %H:%M")}', created=time.time(),
                summary=_summary(kind, result), group=group, seconds=result.get('seconds'))
    json.dump(result, open(os.path.join(paths.RUNS, rid + '.json'), 'w'))
    json.dump(meta, open(os.path.join(paths.RUNS, rid + '.meta.json'), 'w'))
    return rid


def list_runs():
    out = []
    for f in os.listdir(paths.RUNS):
        if f.endswith('.meta.json'):
            try: out.append(json.load(open(os.path.join(paths.RUNS, f))))
            except Exception: pass
    return sorted(out, key=lambda m: -m['created'])


def get(rid):
    return dict(meta=json.load(open(os.path.join(paths.RUNS, rid + '.meta.json'))), result=json.load(open(os.path.join(paths.RUNS, rid + '.json'))))


def delete(rid):
    for s in ('.json', '.meta.json'):
        f = os.path.join(paths.RUNS, rid + s)
        if os.path.exists(f): os.remove(f)


def rename(rid, name):
    f = os.path.join(paths.RUNS, rid + '.meta.json'); m = json.load(open(f)); m['name'] = name; json.dump(m, open(f, 'w'))


def _flat(prefix, d, out):
    for k, v in d.items():
        if isinstance(v, dict): _flat(f'{prefix}{k}.', v, out)
        elif isinstance(v, list): continue
        else: out[prefix + k] = v


def tables(kind, r):
    """(name, header, rows) tables for CSV export"""
    T = []
    if kind == 'restoration':
        keys = ['n_area', 'n_restored', 'area_demand_mw', 'restored_mw', 'restored_share', 'eens_mwh', 'home_backup_homes', 'home_backup_served_mwh',
                'eens_after_home_backup_mwh', 'critical_restored_pct', 'critical_with_backup_pct', 'fleet_units', 'fleet_units_area', 'fleet_units_receiving',
                'support_kw_per_unit', 'units_export_capped', 'fleet_discharge_mw', 'n_closed', 'power_flows']
        T.append(('summary', ['quantity'] + list(r['modes']), [[k] + [r['modes'][m].get(k) for m in r['modes']] for k in keys]))
        for m, v in r['modes'].items():
            T.append((f'series_{m}', ['time', 'area_mw', 'restored_mw', 'unit_discharge_mw'],
                      [list(x) for x in zip(v['time_labels'], v['area_mw_series'], v['restored_mw_series'], v['fleet_mw_series'])]))
            T.append((f'ties_{m}', ['tie', 'second_switch', 'live_feeder', 'sections', 'customers'],
                      [[t['sw1'], t['sw2'], t['live_feeder'], t['sections'], t['customers']] for t in v['ties']]))
            T.append((f'closed_switches_{m}', ['switch'], [[s] for s in v['closed']]))
    elif kind == 'relief':
        st = r['strategies']; keys = [k for k, v in next(iter(st.values())).items() if not isinstance(v, list)] + ['fleet_discharge_mwh']
        T.append(('summary', ['quantity'] + list(st), [[k] + [st[s].get(k) for s in st] for k in keys]))
        T.append(('loading_pct', ['local_hour'] + list(st), [[h] + [st[s]['loading_pct'][j] for s in st] for j, h in enumerate(r['info']['hours'])]))
        T.append(('amps', ['local_hour'] + list(st), [[h] + [st[s]['amps'][j] for s in st] for j, h in enumerate(r['info']['hours'])]))
    elif kind == 'ride':
        keys = [k for k in r['cases'][0] if k not in ('powered_share_curve',)]
        T.append(('cases', keys, [[c.get(k) for k in keys] for c in r['cases']]))
        T.append(('powered_share', ['hour'] + [c['label'] for c in r['cases']],
                  [[h] + [c['powered_share_curve'][j] for c in r['cases']] for j, h in enumerate(r['info']['grid_h'])]))
    elif kind == 'finance':
        keys = [k for k in r['rows'][0]]
        T.append(('scenarios', keys, [[x.get(k) for k in keys] for x in r['rows']]))
        sw = r['sweep']; ks = list(sw['simple_payback_itc'])
        T.append(('payback_vs_ra_price', ['ra_price'] + ks, [[p] + [sw['simple_payback_itc'][k][j] for k in ks] for j, p in enumerate(sw['ra_price'])]))
    pr = {}; _flat('', r.get('params', {}), pr)
    T.append(('parameters', ['parameter', 'value'], [[k, v] for k, v in pr.items()]))
    return T


def export(rid, folder=None):
    """write the run as JSON plus one CSV per table into a folder; returns the folder"""
    d = get(rid); m, r = d['meta'], d['result']
    base = folder or os.path.join(os.path.expanduser('~'), 'Downloads', 'CustomerStorageGridAnalyzer')
    safe = ''.join(ch if ch.isalnum() or ch in ' ._-' else '_' for ch in m['name']).strip()
    out = os.path.join(base, f"{safe}_{m['id']}"); os.makedirs(out, exist_ok=True)
    json.dump(dict(meta=m, result=r), open(os.path.join(out, 'result.json'), 'w'), indent=1)
    for name, head, rows in tables(m['kind'], r):
        with open(os.path.join(out, name + '.csv'), 'w', newline='') as f:
            w = csv.writer(f); w.writerow(head); w.writerows(rows)
    return out
