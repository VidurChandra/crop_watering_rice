from datetime import date, timedelta

import pytest

from model import (DRY_DAYS_BEFORE_IRRIGATION, MAX_DEPTH_MM, SOILS, VARIETIES, advice,
                   kc_for_day, simulate)

TODAY = date(2026, 7, 20)


def weather(start, days, rain=0.0, et0=5.0, prob=0):
    return [{"date": start + timedelta(i), "rain_mm": rain, "et0_mm": et0, "rain_probability": prob}
            for i in range(days)]


def test_kc_follows_fao_curve():
    assert kc_for_day(0, 100) == 1.05             # initial
    assert kc_for_day(30, 100) == pytest.approx(1.125)  # halfway through development
    assert kc_for_day(60, 100) == 1.20            # mid season
    assert kc_for_day(100, 100) == 0.75           # end of season


def test_one_day_balance_by_hand():
    # Day 50 of PR 131 (mid season, Kc 1.20), loam percolation 4 mm, ET0 5 mm, no rain.
    transplant = TODAY - timedelta(50)
    days = simulate(weather(TODAY, 2), transplant, "PR 131", "Loam", TODAY, TODAY)
    assert days[0].loss_mm == pytest.approx(5 * 1.20 + SOILS["Loam"])  # 10 mm
    assert days[0].depth_mm == pytest.approx(MAX_DEPTH_MM - 10)


def test_wet_dry_cycle_irrigates_two_days_after_water_is_gone():
    transplant = TODAY - timedelta(40)
    days = simulate(weather(TODAY, 20), transplant, "PR 131", "Loam", TODAY, TODAY)
    first_dry = next(i for i, d in enumerate(days) if d.depth_mm == 0)
    first_irrigation = next(i for i, d in enumerate(days) if d.irrigation_mm > 0)
    # water gone by the end of day N -> irrigate on the morning of day N + 2
    assert first_irrigation == first_dry + DRY_DAYS_BEFORE_IRRIGATION
    assert days[first_irrigation].irrigation_mm == MAX_DEPTH_MM


def test_flood_period_never_runs_dry():
    transplant = TODAY
    days = simulate(weather(TODAY, 14, et0=8), transplant, "PR 126", "Sandy loam", TODAY, TODAY)
    assert all(d.depth_mm > 0 for d in days)


def test_no_irrigation_in_last_two_weeks():
    transplant = TODAY - timedelta(VARIETIES["PR 126"] - 20)
    days = simulate(weather(TODAY, 30), transplant, "PR 126", "Sandy loam", TODAY, TODAY)
    late = [d for d in days if (d.date - transplant).days >= VARIETIES["PR 126"] - 14]
    assert late and all(d.irrigation_mm == 0 for d in late)


def test_expected_case_weights_rain_by_probability_dry_case_ignores_it():
    transplant = TODAY - timedelta(50)
    w = weather(TODAY, 3, rain=20, prob=50)
    exp = simulate(w, transplant, "PR 131", "Loam", TODAY, TODAY)
    dry = simulate(w, transplant, "PR 131", "Loam", TODAY, TODAY, dry_forecast=True)
    assert exp[0].rain_mm == 10 and dry[0].rain_mm == 0


def test_past_rain_counts_in_full():
    transplant = TODAY - timedelta(50)
    w = weather(TODAY - timedelta(2), 4, rain=20, prob=10)
    days = simulate(w, transplant, "PR 131", "Loam", TODAY - timedelta(2), TODAY, dry_forecast=True)
    assert days[0].rain_mm == 20 and days[2].rain_mm == 0


def test_advice_says_irrigate_when_due_today():
    transplant = TODAY - timedelta(40)
    last = TODAY - timedelta(15)
    w = weather(last, 25)
    exp = simulate(w, transplant, "PR 131", "Loam", last, TODAY)
    dry = simulate(w, transplant, "PR 131", "Loam", last, TODAY, dry_forecast=True)
    # 15 dry days since the last irrigation: overdue, so irrigate today
    assert advice(exp, dry, TODAY).startswith("Irrigate today")
    assert all(d.irrigation_mm == 0 for d in exp if d.date < TODAY)
    # just irrigated today -> nothing to do today
    exp = simulate(w, transplant, "PR 131", "Loam", TODAY, TODAY)
    dry = simulate(w, transplant, "PR 131", "Loam", TODAY, TODAY, dry_forecast=True)
    assert advice(exp, dry, TODAY).startswith("No irrigation today")
