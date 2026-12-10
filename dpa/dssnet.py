"""OpenDSS engine shared by the analyses: compile the case, one constant-P load per unit home, per-step solve with
loading, power and voltage records. Every analysis runs in its own worker process, so the global OpenDSS state never
carries over between runs."""
import os, re, glob, numpy as np
import opendssdirect as dss


def compile_net(case, edits=(), ratings=None):
    os.chdir(case.od); dss.Text.Command('Clear'); dss.Text.Command(f"Compile {case.meta['master']}")
    dss.Text.Command('Set mode=yearly stepsize=15m number=1')
    dss.Text.Command('Set controlmode=static maxcontroliter=50 maxiterations=100')
    for el, amps in (ratings or {}).items(): dss.Text.Command(f'Edit {el} normamps={amps}')
    for cmd in edits: dss.Text.Command(cmd)


def goto(k): dss.Solution.Hour(k // 4); dss.Solution.Seconds((k % 4) * 900)


def xf_phases(case):
    out = {}
    for f in sorted(glob.glob(case.od + '/**/Transformers.dss', recursive=True)):
        for line in open(f):
            if not line.startswith('New Transformer'): continue
            nm = re.search(r'New Transformer\.(\S+)', line).group(1)
            mb = re.search(r'(?<![a-z])bus=(\S+)', line, re.I) or re.search(r'buses=\(?\[?\s*(\S+?)[,\s]', line, re.I)
            if not mb: continue
            ph = int(re.search(r'phases=(\d)', line).group(1)); b1 = mb.group(1).split('.')
            out[nm] = [int(x) for x in b1[1:] if x != '0'] if ph == 1 and len(b1) > 1 else [1, 2, 3]
    return out


def add_unit_loads(case, homes, prefix='aux'):
    for i in homes:
        c = case.cust[i]
        if c['kv'] < 0.2: dss.Text.Command(f'New Load.{prefix}_{i} bus1={c["bus"]}.1.2 phases=1 kV=0.24 model=1 kW=0 kvar=0 vminpu=0.7 vmaxpu=1.3')
        else: dss.Text.Command(f'New Load.{prefix}_{i} bus1={c["bus"]}.1.2.3 phases=3 kV={c["kv"]} model=1 kW=0 kvar=0 vminpu=0.7 vmaxpu=1.3')


class Net:
    def __init__(self, case, watch, homes=(), ratings=None, edits=()):
        self.case = case
        compile_net(case, edits, ratings); self.homes = list(homes); add_unit_loads(case, self.homes)
        self.names = list(dss.PDElements.AllNames()); self.watch = list(watch)
        low = {n.lower(): j for j, n in enumerate(self.names)}
        miss = [w for w in self.watch if w.lower() not in low]
        if miss: raise ValueError('element not found in the network: ' + ', '.join(miss))
        self.wi = [low[w.lower()] for w in self.watch]
        kv = []
        for n in self.names:
            dss.Circuit.SetActiveElement(n); bb = dss.CktElement.BusNames()[0].split('.')[0]
            try: dss.Circuit.SetActiveBus(bb); kv.append(dss.Bus.kVBase() * np.sqrt(3))
            except Exception: kv.append(np.nan)
        kv = np.nan_to_num(np.array(kv)); self.mv = kv >= 10; self.lv = ~self.mv
        self.mv_o = self.mv.copy(); self.mv_o[self.wi] = False

    def run(self, ks, home_kw=None, progress=None):
        K = len(ks); W = len(self.wi)
        out = dict(pct=np.zeros((K, W)), p=np.zeros((K, W)), q=np.zeros((K, W)), amps=np.zeros((K, W)),
                   pph=np.zeros((K, W, 3)), qph=np.zeros((K, W, 3)), iph=np.zeros((K, W, 3)),
                   mv_other=np.zeros(K), mv_other_name=[], lv_max=np.zeros(K), vmin=np.zeros(K), vmax=np.zeros(K), conv=np.zeros(K, bool))
        for j, k in enumerate(ks):
            goto(k)
            for h, i in enumerate(self.homes):
                dss.Loads.Name(f'aux_{i}'); dss.Loads.kW(float(home_kw[h, j]) if home_kw is not None else 0.0)
            dss.Solution.Solve()
            if not dss.Solution.Converged():
                dss.Text.Command('Set controlmode=off'); goto(k); dss.Solution.Solve(); dss.Text.Command('Set controlmode=static')
            out['conv'][j] = dss.Solution.Converged()
            a = np.nan_to_num(np.array(dss.PDElements.AllPctNorm(False)))
            out['pct'][j] = a[self.wi]
            am = np.where(self.mv_o, a, -1); out['mv_other'][j] = am.max(); out['mv_other_name'].append(self.names[int(am.argmax())])
            out['lv_max'][j] = np.where(self.lv, a, -1).max()
            for w, el in enumerate(self.watch):
                dss.Circuit.SetActiveElement(el); pw = dss.CktElement.Powers(); nc = dss.CktElement.NumConductors()
                out['p'][j, w] = sum(pw[0:2 * nc:2]); out['q'][j, w] = sum(pw[1:2 * nc:2])
                cm = dss.CktElement.CurrentsMagAng(); out['amps'][j, w] = max(cm[0:2 * nc:2])
                if nc >= 3:
                    out['pph'][j, w] = pw[0:6:2]; out['qph'][j, w] = pw[1:6:2]; out['iph'][j, w] = cm[0:6:2]
            v = np.array(dss.Circuit.AllBusMagPu()); vv = v[(v > 0.3) & (v < 2.0)]
            out['vmin'][j] = vv.min() if vv.size else np.nan; out['vmax'][j] = vv.max() if vv.size else np.nan
            if progress and j % 8 == 0: progress(j / K)
        return out


def element_list(case, kinds=('Line', 'Transformer')):
    """names of PD elements with their normal amps (for the element pickers)"""
    compile_net(case)
    out = []
    for n in dss.PDElements.AllNames():
        if n.split('.')[0].lower() not in [k.lower() for k in kinds]: continue
        dss.Circuit.SetActiveElement(n)
        try: na = dss.CktElement.NormalAmps()
        except Exception: na = 0
        out.append(dict(name=n, normamps=round(float(na), 1)))
    return out
