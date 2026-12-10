"""Per-unit fleet linear program (HiGHS through scipy). For unit i and 15-minute step t:
  e[i,t] = e[i,t-1] + eta c[i,t] dt - d[i,t] dt / eta,   floor E <= e <= smax E,   0 <= c <= pch
  X0 (no export at the meter): d[i,t] <= min(pinv, own[i,t])
  X2 (export allowed):         d[i,t] <= min(pinv, own[i,t] + expcap)
Network rows, one set per element phase g with member units M_g (weights w):
  P0_g[t] + sum_{i in M_g} w (c - d)[i,t] <= Pcap_g[t] + s_g[t],  s >= 0
Objective: 1000 x overload slack (kWh) + 1e-6 x throughput. The solution keeps the element within its limit with the
least slack and, among those, the least battery throughput."""
import numpy as np, scipy.sparse as sp
from scipy.optimize import linprog

DT = 0.25


def solve(own, unit, mode='X2', groups=(), W_over=1e3, floor=None):
    own = np.asarray(own, float); N, T = own.shape
    E, SMAX, ETA, PINV = unit.E, unit.smax, unit.eta, unit.pinv
    floor = unit.sbk if floor is None else floor
    e0 = np.full(N, SMAX * E); expcap = np.full(N, unit.p4h); pch = unit.pch
    G = len(groups); nv_u = 3 * T; nS = G * T; nv = N * nv_u + nS
    ci = lambda i: i * nv_u; di = lambda i: i * nv_u + T; ei = lambda i: i * nv_u + 2 * T
    lb = np.zeros(nv); ub = np.full(nv, np.inf)
    for i in range(N):
        ub[ci(i):ci(i) + T] = pch
        dm = np.minimum(PINV, own[i]) if mode == 'X0' else np.minimum(PINV, own[i] + expcap[i])
        ub[di(i):di(i) + T] = np.maximum(dm, 0)
        lb[ei(i):ei(i) + T] = floor * E; ub[ei(i):ei(i) + T] = SMAX * E
    rows, cols, vals = [], [], []; beq = np.zeros(N * T); tt = np.arange(T)
    for i in range(N):
        r = i * T + tt
        rows += [r, r, r]; cols += [ei(i) + tt, ci(i) + tt, di(i) + tt]; vals += [np.ones(T), np.full(T, -ETA * DT), np.full(T, DT / ETA)]
        rows.append(r[1:]); cols.append(ei(i) + tt[:-1]); vals.append(-np.ones(T - 1)); beq[i * T] = e0[i]
    Aeq = sp.csr_matrix((np.concatenate(vals), (np.concatenate(rows), np.concatenate(cols))), shape=(N * T, nv))
    Ar, Ac, Av, bub = [], [], [], []; row = 0
    for g, (members, P0, Pcap) in enumerate(groups):
        for m in members:
            i, w = (m if isinstance(m, tuple) else (m, 1.0))
            Ar += [row + tt, row + tt]; Ac += [ci(i) + tt, di(i) + tt]; Av += [np.full(T, w), np.full(T, -w)]
        Ar.append(row + tt); Ac.append(N * nv_u + g * T + tt); Av.append(-np.ones(T))
        bub.append(np.asarray(Pcap, float) - np.asarray(P0, float)); row += T
    Aub = sp.csr_matrix((np.concatenate(Av), (np.concatenate(Ar), np.concatenate(Ac))), shape=(row, nv)) if row else None
    bub = np.concatenate(bub) if row else None
    cost = np.zeros(nv)
    for i in range(N):
        cost[ci(i):ci(i) + T] = 1e-6; cost[di(i):di(i) + T] = 1e-6
    cost[N * nv_u:N * nv_u + nS] = W_over * DT
    res = linprog(cost, A_ub=Aub, b_ub=bub, A_eq=Aeq, b_eq=beq, bounds=np.column_stack([lb, ub]), method='highs')
    if res.status != 0: raise RuntimeError(res.message)
    x = res.x
    c = np.array([x[ci(i):ci(i) + T] for i in range(N)]); d = np.array([x[di(i):di(i) + T] for i in range(N)])
    e = np.array([x[ei(i):ei(i) + T] for i in range(N)])
    s = x[N * nv_u:N * nv_u + nS].reshape(G, T) if G else np.zeros((0, T))
    return dict(c=c, d=d, e=e, s=s)
