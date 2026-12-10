"""Storage unit parameters and the derived power ratings."""
from dataclasses import dataclass, asdict


@dataclass
class Unit:
    E: float = 79.8          # usable nameplate energy, kWh
    pinv: float = 24.0       # inverter rating, kW
    eta: float = 0.96        # one-way efficiency
    smax: float = 0.95       # upper state of charge
    sbk: float = 0.20        # grid-service floor (backup reserve kept for the home)
    hours: float = 4.0       # duration of the qualified discharge block, h
    ch_hours: float = 6.0    # recharge duration, h

    @property
    def p4h(self):           # sustained discharge power for `hours` hours, kW (14.364 kW for the default unit)
        return min(self.pinv, self.E * (self.smax - self.sbk) * self.eta / self.hours)

    @property
    def pch(self):           # recharge power, kW (10.39 kW for the default unit)
        return min(self.pinv, self.E * (self.smax - self.sbk) / self.eta / self.ch_hours)

    def key(self):
        return f'E{self.E:g}_s{self.smax:g}_b{self.sbk:g}_n{self.eta:g}_h{self.hours:g}_c{self.ch_hours:g}_p{self.pinv:g}'

    def to_dict(self):
        d = asdict(self); d['p4h'] = round(self.p4h, 3); d['pch'] = round(self.pch, 3); return d


def from_params(p):
    u = Unit()
    for k in ('E', 'pinv', 'eta', 'smax', 'sbk', 'hours', 'ch_hours'):
        if p.get(k) is not None: setattr(u, k, float(p[k]))
    return u
