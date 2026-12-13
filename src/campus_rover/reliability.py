"""Pick the route that arrives on time most reliably, not only on average.

The planner (`planner.py`) uses one expected crowd number per walkway and minute. Real crowds
scatter around that number: some days the mall is half empty at a class change, some days an
event fills it, and a class lets out two minutes early. The route that is fastest on average
can still be the one that makes the rover late one run in five. The owner's choice
(2026-12-13) is to minimise a high percentile of arrival time: "on time 9 runs in 10".

The model (each part an assumption until counts calibrate it, all in `Uncertainty`):

    density(edge, t) = (prior(edge, t + shift) + floor) * r_edge * day

- `prior` is the class-schedule crowd model (`crowd.py`).
- `shift ~ Normal(0, timing_sd_min)`: the whole surge comes early or late.
- `day ~ LogNormal(mean 1, day_sigma)`: a busy or a quiet day on every walkway at once (exam
  week, rain, an event). Because it is shared, a bad day is bad everywhere; that correlation is
  why a percentile of the trip is not the sum of the walkways' percentiles.
- `r_edge ~ Gamma(shape + N, rate = shape + M)`: how this walkway runs against the prior. With
  no counts it has mean 1. Each time the rover counts N people on the walkway where the prior
  (plus floor) expected M, the Gamma-Poisson update moves it, so the rover's own counts take
  over from the class-schedule guess, walkway by walkway and ten-minute slot by slot.
- `floor` is the few people any walkway has that no model expects (and what lets a count on
  a walkway the prior calls empty mean something).
- speed = speed_mps / (1 + density / crowd_halfspeed_density), as in the planner.

Choosing: candidate routes (the planner's crowd-aware and shortest routes, and the k best
loopless paths by expected cost and by pessimistic time) are each simulated over the same
scenarios (common random numbers: the comparison is between routes, not between dice rolls),
and the lowest `percentile` arrival wins, ties going to the lower mean. A trip through several
landmarks chooses leg by leg, each leg starting from the previous leg's simulated arrivals.

Departure advice (`best_departure`) scores the arrival clock time over departures from now to
`wait_min` later, waiting included, so "leave 6 minutes later and still arrive sooner" can
come out when a class change is about to clear.
"""

from __future__ import annotations

import itertools
import json
import math
import zlib
from dataclasses import dataclass, field
from pathlib import Path

import networkx as nx
import numpy as np

from .crowd import _key
from .planner import CROWD_AWARE, SHORTEST, NoRouteError, Plan, RoutePlanner
from .schedule import MINUTES_PER_DAY, MINUTES_PER_WEEK, WeekTime


@dataclass
class Uncertainty:
    """How far real crowds stray from the prior. Assumptions until real counts calibrate them;
    set under `planner: reliability:` in site.yaml."""

    shape: float = 2.0            # Gamma shape per walkway: spread +/- 1/sqrt(shape) (71 %)
    day_sigma: float = 0.35       # log-sd of the whole-day factor
    timing_sd_min: float = 2.0    # how early or late a surge comes
    floor: float = 0.5            # people/100 m on any walkway that no model expects
    percentile: float = 90.0      # "on time this share of runs"
    tie_s: float = 10.0           # percentiles this close are a tie; the lower mean wins
    samples: int = 400            # scenarios simulated
    candidates: int = 6           # loopless paths tried per leg and weighting
    slot_min: int = 10            # time slot of the learned counts
    seed: int = 0

    @classmethod
    def from_site(cls, site) -> Uncertainty:
        data = ((site.raw.get("planner") or {}).get("reliability") or {})
        unknown = set(data) - set(cls.__dataclass_fields__)
        if unknown:
            raise ValueError(f"planner.reliability: unknown fields {sorted(unknown)}")
        return cls(**data)

    def describe(self) -> str:
        spread = 1 / math.sqrt(self.shape) if self.shape > 0 and math.isfinite(self.shape) else 0
        return (f"walkway spread +/-{spread:.0%}, day factor +/-{self.day_sigma:.0%}, "
                f"surge timing +/-{self.timing_sd_min:g} min, floor {self.floor:g}/100 m")


# ---- the rover's own counts ---------------------------------------------------------------------


@dataclass(frozen=True)
class Count:
    """People counted on one walkway on one pass: aggregate only, no images or identities."""

    u: str
    v: str
    t: WeekTime
    people: float
    length_m: float


@dataclass
class CrowdCounts:
    counts: list[Count] = field(default_factory=list)

    def add(self, u: str, v: str, t: WeekTime, people: float, length_m: float) -> None:
        if length_m <= 0 or people < 0:
            raise ValueError("a count needs a positive length and a non-negative number")
        self.counts.append(Count(u, v, t, float(people), float(length_m)))

    @classmethod
    def load(cls, path: Path | None) -> CrowdCounts:
        out = cls()
        if path is None or not Path(path).exists():
            return out
        for line in Path(path).read_text().splitlines():
            if line.strip():
                rec = json.loads(line)
                u, v = rec["edge"]
                out.add(u, v, WeekTime(float(rec["week_min"])), rec["people"], rec["length_m"])
        return out

    def save(self, path: Path) -> None:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_text("".join(
            json.dumps({"edge": [c.u, c.v], "week_min": round(c.t.minutes, 2),
                        "time": str(c.t), "people": c.people, "length_m": c.length_m}) + "\n"
            for c in self.counts))

    def stats(self, planner: RoutePlanner, unc: Uncertainty) -> dict:
        """(edge, day, slot) -> (people counted N, people the prior expected M)."""
        out: dict[tuple, list[float]] = {}
        for c in self.counts:
            if not planner.graph.g.has_edge(c.u, c.v):
                continue
            expect = (planner.crowd.density(c.u, c.v, c.t) + unc.floor) * c.length_m / 100
            key = (_key(c.u, c.v), c.t.day, int(c.t.minute_of_day // unc.slot_min))
            acc = out.setdefault(key, [0.0, 0.0])
            acc[0] += c.people
            acc[1] += expect
        return {k: tuple(v) for k, v in out.items()}


@dataclass
class PassCounter:
    """Turns the tracker's people into `Count`s, one per walkway the rover drives: the distinct
    people it saw while on that walkway. Only the number leaves this object; track ids are
    forgotten when the walkway ends."""

    edge: tuple[str, str] | None = None
    start: WeekTime | None = None
    length_m: float = 0.0
    ids: set = field(default_factory=set)

    def on_edge(self, u: str, v: str, t: WeekTime, length_m: float) -> Count | None:
        """Call as the rover drives; returns the finished count when it moves to a new walkway
        (or None)."""
        if self.edge == _key(u, v):
            return None
        done = self.finish()
        self.edge, self.start, self.length_m = _key(u, v), t, length_m
        return done

    def saw(self, person_ids) -> None:
        self.ids.update(person_ids)

    def finish(self) -> Count | None:
        if self.edge is None:
            return None
        out = Count(self.edge[0], self.edge[1], self.start, float(len(self.ids)), self.length_m)
        self.edge, self.start, self.length_m, self.ids = None, None, 0.0, set()
        return out


# ---- scenarios ----------------------------------------------------------------------------------


class Scenarios:
    """The shared draws for one planning question: day factors, surge shifts, and one uniform
    per scenario and walkway (turned into that walkway's crowd multiplier by its posterior)."""

    GRID_S = 15.0

    def __init__(self, planner: RoutePlanner, t0: WeekTime, unc: Uncertainty,
                 counts: CrowdCounts | None = None, horizon_s: float = 3 * 3600) -> None:
        self.planner, self.t0, self.unc = planner, t0, unc
        n = unc.samples
        rng = np.random.default_rng(unc.seed)
        s = unc.day_sigma
        self.day = rng.lognormal(-s * s / 2, s, n) if s > 0 else np.ones(n)
        self.shift_s = rng.normal(0, unc.timing_sd_min * 60, n) if unc.timing_sd_min > 0 \
            else np.zeros(n)
        self.stats = (counts or CrowdCounts()).stats(planner, unc)
        lo = -4 * unc.timing_sd_min * 60 - 60
        self.grid_t = np.arange(lo, horizon_s + self.GRID_S, self.GRID_S)
        self._prior: dict[tuple, np.ndarray] = {}
        self._uniform: dict[tuple, np.ndarray] = {}

    def prior(self, u: str, v: str, t_s: np.ndarray) -> np.ndarray:
        key = _key(u, v)
        if key not in self._prior:
            self._prior[key] = np.array([self.planner.crowd.density(
                u, v, self.t0.plus_seconds(float(x))) for x in self.grid_t])
        return np.interp(t_s, self.grid_t, self._prior[key])

    def multiplier(self, u: str, v: str, t_s: np.ndarray) -> np.ndarray:
        """This walkway's crowd multiplier in each scenario, from its posterior at the slot
        the rover reaches it."""
        k = self.unc.shape
        if not (k > 0 and math.isfinite(k)):
            return np.ones(len(t_s))
        key = _key(u, v)
        if key not in self._uniform:
            seed = zlib.crc32(f"{key[0]}|{key[1]}".encode()) ^ self.unc.seed
            self._uniform[key] = np.random.default_rng(seed).random(self.unc.samples)
        week = (self.t0.minutes + t_s / 60.0) % MINUTES_PER_WEEK
        day = (week // MINUTES_PER_DAY).astype(int)
        slot = ((week % MINUTES_PER_DAY) // self.unc.slot_min).astype(int)
        a = np.full(len(t_s), k)
        b = np.full(len(t_s), k)
        if self.stats:
            for d, sl in set(zip(day.tolist(), slot.tolist(), strict=True)):
                got = self.stats.get((key, d, sl))
                if got:
                    sel = (day == d) & (slot == sl)
                    a[sel] += got[0]
                    b[sel] += got[1]
        from scipy.special import gammaincinv

        return gammaincinv(a, self._uniform[key]) / b

    def run(self, nodes: list[str], start_s: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """Drive `nodes` in every scenario from `start_s` (seconds after t0). Returns arrival
        times (seconds after t0) and people passed."""
        p = self.planner.params
        g = self.planner.graph.g
        t = np.array(start_s, float)
        people = np.zeros_like(t)
        for u, v in itertools.pairwise(nodes):
            length = g.edges[u, v]["length"]
            dens = ((self.prior(u, v, t + self.shift_s) + self.unc.floor)
                    * self.multiplier(u, v, t) * self.day)
            speed = p.speed_mps / (1.0 + dens / p.crowd_halfspeed_density)
            t = t + length / speed
            people += dens * length / 100.0
        return t, people


# ---- candidates and choice ----------------------------------------------------------------------


def candidate_routes(planner: RoutePlanner, src: str, dst: str, t: WeekTime,
                     unc: Uncertainty) -> list[list[str]]:
    """Distinct passable routes worth simulating, best guesses first."""
    out: list[list[str]] = []

    def add(nodes):
        if nodes and nodes not in out:
            out.append(list(nodes))

    for mode in (CROWD_AWARE, SHORTEST):
        legs = planner._search(src, dst, t, mode)
        add([src] + [leg.v for leg in legs])
    g = planner.graph.g
    h = nx.Graph()
    p = planner.params
    # pessimistic: crowds at the 90th percentile of the day factor and walkway spread together
    worst = math.exp(1.2816 * unc.day_sigma) * (1 + 1.2816 / math.sqrt(unc.shape)
                                                  if unc.shape > 0 and math.isfinite(unc.shape)
                                                  else 1)
    for u, v, data in g.edges(data=True):
        if not planner.passable(data):
            continue
        leg = planner.evaluate(u, v, t, CROWD_AWARE)
        dens = (leg.density + unc.floor) * worst
        h.add_edge(u, v, cost=leg.cost,
                   slow=data["length"] * (1 + dens / p.crowd_halfspeed_density))
    for weight in ("cost", "slow"):
        try:
            for path in itertools.islice(nx.shortest_simple_paths(h, src, dst, weight=weight),
                                         unc.candidates):
                add(path)
        except (nx.NetworkXNoPath, nx.NodeNotFound):
            pass
    return out


@dataclass
class Option:
    nodes: list[str]
    arrive_s: np.ndarray        # per scenario, seconds after the trip's departure
    people: np.ndarray
    distance_m: float
    label: str

    def q(self, pct: float) -> float:
        return float(np.percentile(self.arrive_s, pct))

    @property
    def mean_s(self) -> float:
        return float(self.arrive_s.mean())


@dataclass
class ReliablePlan:
    depart: WeekTime
    unc: Uncertainty
    legs: list[list[Option]]      # per leg: options, the chosen one first
    baseline: Plan                # the planner's own crowd-aware choice
    baseline_option: Option       # ... simulated over the same scenarios
    wait_s: float = 0.0

    @property
    def chosen(self) -> Option:
        """The whole trip: chosen legs joined, with the last leg's arrival times."""
        nodes = list(self.legs[0][0].nodes)
        for leg in self.legs[1:]:
            nodes += leg[0].nodes[1:]
        last = self.legs[-1][0]
        return Option(nodes, last.arrive_s, sum(leg[0].people for leg in self.legs),
                      sum(leg[0].distance_m for leg in self.legs),
                      " / ".join(leg[0].label for leg in self.legs))

    def reasons(self) -> list[str]:
        pct = self.unc.percentile
        c, b = self.chosen, self.baseline_option
        if c.nodes == b.nodes:
            return [f"The usual crowd-aware route is also the most reliable: "
                    f"{c.mean_s / 60:.1f} min on average, {c.q(pct) / 60:.1f} min or less "
                    f"{pct:.0f} runs in 100."]
        return [
            f"Chosen: {c.q(pct) / 60:.1f} min or less {pct:.0f} runs in 100 "
            f"(average {c.mean_s / 60:.1f} min, {c.distance_m:.0f} m).",
            f"The usual crowd-aware route ({b.label}) averages {b.mean_s / 60:.1f} min but "
            f"needs {b.q(pct) / 60:.1f} min to be on time {pct:.0f} runs in 100: its bad days "
            f"are worse ({(b.q(pct) - c.q(pct)) / 60:+.1f} min).",
            f"People passed: {np.percentile(c.people, pct):.0f} vs. "
            f"{np.percentile(b.people, pct):.0f} on a bad day.",
        ]


def _label(planner: RoutePlanner, nodes: list[str]) -> str:
    g = planner.graph.g
    names = []
    for u, v in itertools.pairwise(nodes):
        name = g.edges[u, v].get("name") or g.edges[u, v].get("zone") or f"{u}-{v}"
        if not names or names[-1] != name:
            names.append(name)
    return " > ".join(names)


def _option(planner, sc: Scenarios, nodes, start_s) -> Option:
    g = planner.graph.g
    arrive, people = sc.run(nodes, start_s)
    dist = sum(g.edges[u, v]["length"] for u, v in itertools.pairwise(nodes))
    return Option(nodes, arrive, people, dist, _label(planner, nodes))


def plan_reliable(planner: RoutePlanner, waypoints: list[str], depart: WeekTime,
                  unc: Uncertainty | None = None, counts: CrowdCounts | None = None,
                  scenarios: Scenarios | None = None, wait_s: float = 0.0) -> ReliablePlan:
    """The route through `waypoints` with the lowest `unc.percentile` arrival time."""
    unc = unc or Uncertainty()
    sc = scenarios or Scenarios(planner, depart, unc, counts)
    t_start = depart.plus_seconds(wait_s)
    start = np.full(unc.samples, sc_offset(sc, t_start))
    legs: list[list[Option]] = []
    for src, dst in itertools.pairwise(waypoints):
        when = sc.t0.plus_seconds(float(start.mean()))
        cands = candidate_routes(planner, src, dst, when, unc)
        if not cands:
            raise NoRouteError(f"no route from {src} to {dst}")
        opts = rank([_option(planner, sc, nodes, start) for nodes in cands], unc)
        legs.append(opts)
        start = opts[0].arrive_s
    baseline = planner.plan(waypoints, t_start, CROWD_AWARE)
    base_opt = _option(planner, sc, baseline.nodes, np.full(unc.samples, sc_offset(sc, t_start)))
    # report times from this plan's own departure
    offset = sc_offset(sc, t_start)
    for leg in legs:
        for o in leg:
            o.arrive_s = o.arrive_s - offset
    base_opt.arrive_s = base_opt.arrive_s - offset
    return ReliablePlan(t_start, unc, legs, baseline, base_opt, wait_s)


def rank(opts: list[Option], unc: Uncertainty) -> list[Option]:
    """Best first: the lowest percentile arrival, except that options within `tie_s` of it
    count as equal and the one with the lower mean wins (a few seconds less on a bad day is
    not worth a minute more every day)."""
    pct = unc.percentile
    opts = sorted(opts, key=lambda o: (o.q(pct), o.mean_s))
    if not opts:
        return opts
    best_q = opts[0].q(pct)
    near = [o for o in opts if o.q(pct) <= best_q + unc.tie_s]
    first = min(near, key=lambda o: o.mean_s)
    return [first] + [o for o in opts if o is not first]


def sc_offset(sc: Scenarios, t: WeekTime) -> float:
    """Seconds from the scenarios' start to `t` (on the weekly circle, forward)."""
    return ((t.minutes - sc.t0.minutes) % MINUTES_PER_WEEK) * 60.0


@dataclass
class Departure:
    wait_min: float
    plan: ReliablePlan

    def arrive_q(self) -> float:
        """Seconds after *now* by which the rover arrives `percentile` runs in 100."""
        return self.wait_min * 60 + self.plan.chosen.q(self.plan.unc.percentile)


def best_departure(planner: RoutePlanner, waypoints: list[str], now: WeekTime,
                   wait_min: float = 15, step_min: float = 1,
                   unc: Uncertainty | None = None, counts: CrowdCounts | None = None
                   ) -> tuple[Departure, list[Departure]]:
    """Leave now, or wait for a crowd to clear? Every departure from `now` to `wait_min` later
    is planned over the same scenarios; the one with the earliest `percentile` arrival clock
    time wins, ties (within 5 s) to leaving sooner."""
    unc = unc or Uncertainty()
    sc = Scenarios(planner, now, unc, counts,
                   horizon_s=wait_min * 60 + 3 * 3600)
    out = []
    steps = int(round(wait_min / step_min))
    for i in range(steps + 1):
        w = i * step_min
        out.append(Departure(w, plan_reliable(planner, waypoints, now, unc, counts, sc,
                                              wait_s=w * 60)))
    best = min(out, key=lambda d: (round(d.arrive_q() / 5), d.wait_min))
    return best, out
