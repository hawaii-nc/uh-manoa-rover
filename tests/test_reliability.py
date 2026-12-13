import math

import numpy as np
import pytest

from campus_rover.cli import main
from campus_rover.reliability import (
    CrowdCounts,
    Option,
    PassCounter,
    Scenarios,
    Uncertainty,
    best_departure,
    candidate_routes,
    plan_reliable,
    rank,
)
from campus_rover.schedule import WeekTime

FAST = dict(samples=200)


def test_with_no_spread_the_simulation_is_the_planner(demo_planner):
    t = WeekTime.parse("Mon 09:20")
    plan = demo_planner.plan(["eng", "center"], t)
    unc = Uncertainty(shape=math.inf, day_sigma=0, timing_sd_min=0, floor=0, samples=3)
    arrive, people = Scenarios(demo_planner, t, unc).run(plan.nodes, np.zeros(3))
    assert np.ptp(arrive) == 0
    assert arrive[0] == pytest.approx(plan.duration_s, rel=0.01)


def test_spread_makes_bad_days_slower_than_the_average(demo_planner):
    t = WeekTime.parse("Mon 09:20")
    rp = plan_reliable(demo_planner, ["eng", "center"], t, Uncertainty(**FAST))
    c = rp.chosen
    assert c.q(90) > c.mean_s > 0 and c.q(50) < c.q(90)
    assert c.nodes[0] == "eng" and c.nodes[-1] == "center"
    # every option was simulated over the same scenarios
    assert all(len(o.arrive_s) == 200 for o in rp.legs[0])


def test_reliable_route_beats_the_usual_one_on_a_bad_day(demo_planner):
    # Route B just before lunch: the food court is usually fine at 11:10, but lunch starts at
    # 11:15 and a surge that comes a little early catches the rover there.
    t = WeekTime.parse("Mon 11:10")
    rp = plan_reliable(demo_planner, ["center", "design"], t, Uncertainty(**FAST))
    c, b = rp.chosen, rp.baseline_option
    assert c.nodes != b.nodes
    assert c.q(90) < b.q(90) - 30                    # clearly better on a bad day
    assert len(rp.reasons()) == 3 and "bad days" in rp.reasons()[1]


def test_quiet_time_keeps_the_usual_route(demo_planner):
    t = WeekTime.parse("Sat 07:00")
    rp = plan_reliable(demo_planner, ["eng", "center"], t, Uncertainty(**FAST))
    assert rp.chosen.nodes == rp.baseline_option.nodes
    assert rp.reasons()[0].startswith("The usual crowd-aware route is also")


def test_multi_leg_trip_chains_arrivals(demo_planner):
    t = WeekTime.parse("Tue 10:00")
    rp = plan_reliable(demo_planner, ["eng", "center", "design"], t, Uncertainty(**FAST))
    assert len(rp.legs) == 2
    assert np.all(rp.legs[1][0].arrive_s > rp.legs[0][0].arrive_s)
    assert rp.chosen.nodes[0] == "eng" and "center" in rp.chosen.nodes
    assert rp.chosen.nodes[-1] == "design"


def test_candidates_are_distinct_passable_routes(demo_planner):
    t = WeekTime.parse("Mon 09:20")
    cands = candidate_routes(demo_planner, "eng", "center", t, Uncertainty())
    assert len(cands) >= 2 and len({tuple(c) for c in cands}) == len(cands)
    g = demo_planner.graph.g
    for nodes in cands:
        for u, v in zip(nodes, nodes[1:], strict=False):
            assert demo_planner.passable(g.edges[u, v])


def test_tie_goes_to_the_lower_mean():
    unc = Uncertainty(tie_s=10)

    def opt(label, values):
        return Option([label], np.array(values, float), np.zeros(len(values)), 0.0, label)

    steady = opt("steady", [600] * 10)                     # p90 600, mean 600
    usually_fast = opt("fast", [520] * 8 + [600, 650])     # p90 605, mean 541
    assert steady.q(90) < usually_fast.q(90) < steady.q(90) + 10
    # 5 s worse on a bad day is not worth a minute more every day ...
    assert rank([steady, usually_fast], unc)[0] is usually_fast
    # ... unless the tie tolerance is switched off
    assert rank([steady, usually_fast], Uncertainty(tie_s=0))[0] is steady
    late = opt("late", [700] * 10)
    assert [o.label for o in rank([late, steady, usually_fast], unc)] == \
        ["fast", "steady", "late"]
    assert rank([], unc) == []


def test_counts_take_over_from_the_prior(demo_planner, tmp_path):
    t = WeekTime.parse("Mon 09:20")
    unc = Uncertainty(**FAST)
    u, v = "mall_w", next(iter(demo_planner.graph.g.adj["mall_w"]))
    length = demo_planner.graph.g.edges[u, v]["length"]
    prior = Scenarios(demo_planner, t, unc).multiplier(u, v, np.zeros(200))
    assert prior.mean() == pytest.approx(1.0, abs=0.1)

    counts = CrowdCounts()
    expect = (demo_planner.crowd.density(u, v, t) + unc.floor) * length / 100
    for _ in range(8):                                     # eight Mondays, five times busier
        counts.add(u, v, t, 5 * expect, length)
    path = tmp_path / "counts.jsonl"
    counts.save(path)
    loaded = CrowdCounts.load(path)
    assert len(loaded.counts) == 8 and loaded.counts[0].t.minutes == pytest.approx(t.minutes)
    post = Scenarios(demo_planner, t, unc, loaded).multiplier(u, v, np.zeros(200))
    assert post.mean() > 3.5 and post.std() < prior.std()
    # a different slot of the week is not affected
    other = Scenarios(demo_planner, WeekTime.parse("Tue 15:00"), unc, loaded)
    assert other.multiplier(u, v, np.zeros(200)).mean() == pytest.approx(1.0, abs=0.1)
    with pytest.raises(ValueError):
        counts.add(u, v, t, 3, 0)
    assert len(CrowdCounts.load(tmp_path / "none.jsonl").counts) == 0


def test_pass_counter_counts_distinct_people_per_walkway():
    pc = PassCounter()
    t = WeekTime.parse("Mon 09:00")
    assert pc.on_edge("a", "b", t, 50.0) is None
    pc.saw([1, 2])
    pc.saw([2, 3])
    assert pc.on_edge("b", "a", t, 50.0) is None           # same walkway, either direction
    done = pc.on_edge("b", "c", t.plus_seconds(40), 30.0)
    assert done.people == 3 and done.length_m == 50.0 and done.t == t
    pc.saw([3])                                            # ids are forgotten between walkways
    assert pc.finish().people == 1 and pc.finish() is None


def test_waiting_is_only_advised_when_it_arrives_sooner(demo_planner):
    now = WeekTime.parse("Mon 11:10")
    best, deps = best_departure(demo_planner, ["center", "design"], now, wait_min=6,
                                step_min=2, unc=Uncertainty(**FAST))
    assert [d.wait_min for d in deps] == [0, 2, 4, 6]
    assert 0 <= best.wait_min <= 6
    assert best.arrive_q() <= deps[0].arrive_q() + 5


def test_reliability_settings_come_from_site_yaml(demo_site):
    demo_site.raw.setdefault("planner", {})["reliability"] = {"percentile": 95, "samples": 50}
    unc = Uncertainty.from_site(demo_site)
    assert unc.percentile == 95 and unc.samples == 50 and "floor" in unc.describe()
    demo_site.raw["planner"]["reliability"] = {"percentil": 95}
    with pytest.raises(ValueError, match="unknown fields"):
        Uncertainty.from_site(demo_site)


def test_cli_reliable(sites_dir, tmp_path, capsys):
    code = main(["--sites-dir", str(sites_dir), "reliable", "--site", "demo_campus",
                 "--route", "B", "--time", "Mon 11:10", "--samples", "100", "--wait", "2",
                 "--counts", str(tmp_path / "none.jsonl")])
    assert code == 0
    out = capsys.readouterr().out
    assert "p90" in out and "Assumed:" in out and ("Leave now" in out or "Leave at" in out)
