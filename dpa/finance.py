"""Per-unit annual cash flow and payback (per-unit cash-flow model):
  gross market revenue  = RA + ancillary services + ELRP   (all settled through the scheduling coordinator)
  CFADS = gross x (1 - SC fee - reserve) + energy arbitrage + bill savings - O&M (share of unit cost per year) - host payment
  simple payback = cost / CFADS;  discounted payback = first year when cumulative discounted CFADS >= cost;
  NPV = CFADS x annuity factor(r, n) - cost.  Each metric is given without and with the investment tax credit (ITC).
RA revenue = qualifying capacity (kW) x RA price (USD/kW-month) x 12.  ELRP revenue = price (USD/kWh) x event hours x kW."""
import math, json, os

DEFAULTS = dict(cost=18717.7, itc=0.30, om_rate=0.05, host=120.0, sc=0.05, reserve=0.0031, rate=0.07, years=15,
                rate2=0.08, years2=10, nodes=50000)


def af(r, n): return (1 - (1 + r) ** -n) / r if r > 0 else n


def disc_payback(capex, a, r, n):
    if a <= 0 or a * af(r, n) < capex: return None
    if r <= 0: return math.ceil(capex / a)
    return math.ceil(-math.log(1 - capex * r / a) / math.log(1 + r))


def evaluate(s, g):
    """s: scenario dict (qc_kw, ra_price, as_usd, elrp_usd_kwh, elrp_hours, elrp_kw, arb_usd, bill_usd, ra_usd optional)
    g: general inputs (cost, itc, om_rate, host, sc, reserve, rate, years, rate2, years2)"""
    s = {k: (0.0 if v is None and k not in ('ra_usd', 'label', 'key') else v) for k, v in s.items()}
    ra = s['ra_usd'] if s.get('ra_usd') is not None else s['qc_kw'] * s['ra_price'] * 12
    elrp = s.get('elrp_usd_kwh', 0) * s.get('elrp_hours', 0) * s.get('elrp_kw', 0)
    gross = ra + s.get('as_usd', 0) + elrp
    ded = gross * (g['sc'] + g['reserve']); om = g['om_rate'] * g['cost']
    cf = gross - ded + s.get('arb_usd', 0) + s.get('bill_usd', 0) - om - g['host']
    capex_itc = g['cost'] * (1 - g['itc'])
    be = lambda capex: (capex / af(g['rate'], g['years']) + om + g['host'] - s.get('arb_usd', 0) - s.get('bill_usd', 0)
                        - (s.get('as_usd', 0) + elrp) * (1 - g['sc'] - g['reserve'])) / (12 * s['qc_kw'] * (1 - g['sc'] - g['reserve'])) if s.get('qc_kw') else None
    r2 = lambda x: round(x, 2) if x is not None else None
    return dict(label=s.get('label', ''), qc_kw=round(s.get('qc_kw', 0), 3), ra=round(ra, 1), as_=round(s.get('as_usd', 0), 1), elrp=round(elrp, 1),
                market_gross=round(gross, 1), deduction=round(ded, 1), arbitrage=round(s.get('arb_usd', 0), 1), bill_saving=round(s.get('bill_usd', 0), 1),
                om=round(om, 1), host=g['host'], cfads=round(cf, 1),
                simple_payback=round(g['cost'] / cf, 2) if cf > 0 else None, simple_payback_itc=round(capex_itc / cf, 2) if cf > 0 else None,
                disc_payback=disc_payback(g['cost'], cf, g['rate'], g['years']), disc_payback_itc=disc_payback(capex_itc, cf, g['rate'], g['years']),
                npv=round(cf * af(g['rate'], g['years']) - g['cost']), npv_itc=round(cf * af(g['rate'], g['years']) - capex_itc),
                npv2_itc=round(cf * af(g['rate2'], g['years2']) - capex_itc),
                breakeven_ra=r2(be(g['cost'])), breakeven_ra_itc=r2(be(capex_itc)),
                fleet_cfads_musd=round(g.get('nodes', 0) * cf / 1e6, 1))


def presets(case, ra_price=10.11, p4h=14.364):
    """the scenario rows of the reference finance table; ledger values come with the case (finance_inputs.json)"""
    f = case.extra('finance_inputs.json') if case is not None else None
    L = json.load(open(f)) if f and os.path.exists(f) else dict(arb_e1=0, arb_e2=0, as_e1=0, as_e2=0, bill_b10=0, bill_b19=0)
    ra_e1 = {10.11: L.get('ra_e1_10_11'), 26.26: L.get('ra_e1_26_26')}.get(round(ra_price, 2))
    ci_qc = 1.067 * p4h
    rows = [
        dict(key='res_e1', label='Home, current counting rules (QC 1.789 kW)', qc_kw=1.789, ra_price=ra_price, ra_usd=ra_e1, as_usd=L['as_e1'], arb_usd=L['arb_e1']),
        dict(key='res_e2', label='Home, storage-type qualification', qc_kw=p4h, ra_price=ra_price, arb_usd=L['arb_e2']),
        dict(key='res_e2_as', label='Home, storage-type + ancillary services', qc_kw=p4h, ra_price=ra_price, as_usd=L['as_e2'], arb_usd=L['arb_e2']),
        dict(key='res_e2_as_elrp_lo', label='Home, + AS + ELRP (10 h)', qc_kw=p4h, ra_price=ra_price, as_usd=L['as_e2'], arb_usd=L['arb_e2'],
             elrp_usd_kwh=2.0, elrp_hours=10, elrp_kw=p4h),
        dict(key='res_e2_as_elrp_hi', label='Home, + AS + ELRP (60 h)', qc_kw=p4h, ra_price=ra_price, as_usd=L['as_e2'], arb_usd=L['arb_e2'],
             elrp_usd_kwh=2.0, elrp_hours=60, elrp_kw=p4h),
        dict(key='ci', label='Commercial site, full qualification', qc_kw=ci_qc, ra_price=ra_price),
        dict(key='ci_b10', label='Commercial + B-10 demand-charge savings', qc_kw=ci_qc, ra_price=ra_price, bill_usd=L['bill_b10']),
        dict(key='ci_b19', label='Commercial + B-19 demand-charge savings', qc_kw=ci_qc, ra_price=ra_price, bill_usd=L['bill_b19']),
        dict(key='ci_b19_half', label='Commercial + B-19 savings shared 50/50', qc_kw=ci_qc, ra_price=ra_price, bill_usd=0.5 * L['bill_b19']),
        dict(key='company', label='Company base case (NQC 17.7 kW, RA 26, arbitrage 600)', qc_kw=17.7, ra_price=26.0, arb_usd=600.0),
    ]
    for r in rows:
        if r.get('ra_usd') is None: r.pop('ra_usd', None)
    return rows


def run(case, p, progress=lambda f, m: None):
    g = dict(DEFAULTS); g.update({k: float(v) for k, v in p.get('general', {}).items() if v is not None})
    g['years'] = int(g['years']); g['years2'] = int(g['years2'])
    rows = p.get('scenarios') or presets(case, float(p.get('ra_price', 10.11)))
    out = [dict(evaluate(s, g), key=s.get('key', f's{j}')) for j, s in enumerate(rows)]
    # RA price sweep for the selected scenarios
    prices = [round(x * 0.5, 2) for x in range(0, 81)]
    sweep = {}
    for s in rows:
        if s.get('key') == 'company': continue
        pts = []
        for pr in prices:
            s2 = dict(s, ra_price=pr); s2.pop('ra_usd', None)
            e = evaluate(s2, g); pts.append(e['simple_payback_itc'])
        sweep[s.get('key', s['label'])] = pts
    return dict(params=p, general=g, rows=out, sweep=dict(ra_price=prices, simple_payback_itc=sweep))
