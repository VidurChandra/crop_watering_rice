"""Daily paddy water balance for transplanted rice in Punjab.

Water use follows FAO-56 (ETc = ET0 x Kc, plus percolation losses).
Irrigation timing follows PAU's Package of Practices (Kharif 2026):
  - keep water standing for the first 2 weeks after transplanting,
  - afterwards irrigate 2 days after the ponded water has soaked in,
  - standing water should not exceed 10 cm,
  - stop irrigating about a fortnight before maturity.
"""

from dataclasses import dataclass
from datetime import date, timedelta

import requests

# PAU Package of Practices, Kharif 2026: days from transplanting to maturity.
VARIETIES = {
    "PR 126": 93,
    "PR 130": 105,
    "PR 131": 110,
    "PR 132": 111,
    "PR 133": 111,
    "Pusa Basmati 1509": 95,
    "Pusa Basmati 1121": 107,
    "Pusa Basmati 1718": 114,
}

# Water lost downward through the soil, mm/day, for a puddled paddy.
# shortcut: typical textbook values, not measured for Punjab fields; replace with field data when available.
SOILS = {
    "Sandy loam": 8.0,
    "Loam": 4.0,
    "Clay loam": 2.0,
}

# FAO-56 Table 12, rice.
KC_INI, KC_MID, KC_END = 1.05, 1.20, 0.75  # KC_END is the middle of FAO's 0.90-0.60 range
# FAO-56 Table 11 rice stages are 30/30/60/30 of 150 days; scaled to each variety's duration.
STAGE_FRACTIONS = (0.2, 0.2, 0.4, 0.2)

FLOOD_DAYS = 14          # PAU: continuous standing water for 2 weeks after transplanting
DRY_DAYS_BEFORE_IRRIGATION = 2  # PAU: irrigate 2 days after ponded water has infiltrated
STOP_BEFORE_MATURITY = 14       # PAU: stop irrigation about a fortnight before maturity
MAX_DEPTH_MM = 100.0     # PAU: standing water should not exceed 10 cm
FLOOD_MIN_DEPTH_MM = 50.0  # top up during the flood period before the field runs low


@dataclass
class Day:
    date: date
    rain_mm: float           # rain counted for this day in this scenario
    et0_mm: float
    rain_probability: float  # 0-100, from the forecast; None for past days
    kc: float
    loss_mm: float           # crop water use + percolation
    irrigation_mm: float     # water to add at the start of this day
    depth_mm: float          # standing water at the end of the day
    stage: str


def kc_for_day(days_after_transplanting: int, duration: int) -> float:
    """FAO-56 crop coefficient curve, stretched to the variety's season length."""
    ini, dev, mid, _ = (f * duration for f in STAGE_FRACTIONS)
    d = days_after_transplanting
    if d <= ini:
        return KC_INI
    if d <= ini + dev:
        return KC_INI + (KC_MID - KC_INI) * (d - ini) / dev
    if d <= ini + dev + mid:
        return KC_MID
    late_start = ini + dev + mid
    return max(KC_END, KC_MID + (KC_END - KC_MID) * (d - late_start) / (duration - late_start))


def stage_for_day(dat: int, duration: int) -> str:
    if dat < 0:
        return "not transplanted"
    if dat >= duration:
        return "mature"
    if dat >= duration - STOP_BEFORE_MATURITY:
        return "pre-harvest (no irrigation)"
    if dat < FLOOD_DAYS:
        return "establishment (keep flooded)"
    return "wet-dry cycles"


def simulate(weather, transplant_date, variety, soil, last_irrigation, today, dry_forecast=False):
    """Run the water balance from the last irrigation through the forecast.

    weather: list of dicts with keys date, rain_mm, et0_mm, rain_probability (one per day).
    The field is assumed filled to MAX_DEPTH_MM on the morning of last_irrigation,
    with no irrigation since then; from today on, irrigation follows the PAU rules.
    Days before `today` use rain as reported. From today on, rain is weighted by its
    probability (expected case), or ignored entirely when dry_forecast=True.
    Returns the list of Day from last_irrigation to the end of the weather.
    """
    duration = VARIETIES[variety]
    percolation = SOILS[soil]
    start = max(last_irrigation, transplant_date)
    depth = MAX_DEPTH_MM  # just irrigated, or just transplanted into a flooded field
    days_dry = 0
    out = []
    for w in weather:
        d = w["date"]
        if d < start:
            continue
        dat = (d - transplant_date).days
        stage = stage_for_day(dat, duration)

        irrigation = 0.0
        # Past days: the farmer told us the last irrigation date, so no irrigation since.
        due_now = d >= today and d > start
        if due_now and stage == "establishment (keep flooded)" and depth < FLOOD_MIN_DEPTH_MM:
            irrigation = MAX_DEPTH_MM - depth
        elif due_now and stage == "wet-dry cycles" and days_dry >= DRY_DAYS_BEFORE_IRRIGATION:
            irrigation = MAX_DEPTH_MM - depth
        depth += irrigation

        if d < today:
            rain = w["rain_mm"]
        elif dry_forecast:
            rain = 0.0
        else:
            rain = w["rain_mm"] * (w["rain_probability"] or 0) / 100

        if stage in ("not transplanted", "mature"):
            kc, loss = 0.0, 0.0
        else:
            kc = kc_for_day(dat, duration)
            loss = w["et0_mm"] * kc + percolation
        # Bunds overflow above 10 cm, and the field cannot hold "negative" standing water.
        depth = min(MAX_DEPTH_MM, max(0.0, depth + rain - loss))
        days_dry = days_dry + 1 if depth == 0 else 0

        out.append(Day(d, round(rain, 1), w["et0_mm"], w["rain_probability"], round(kc, 2),
                       round(loss, 1), round(irrigation, 1), round(depth, 1), stage))
    return out


def advice(expected, dry, today):
    """One-line recommendation for today from the expected and dry scenarios."""
    e = next((d for d in expected if d.date == today), None)
    y = next((d for d in dry if d.date == today), None)
    if e is None or y is None:
        return "No data for today."
    if e.stage in ("not transplanted", "mature"):
        return f"No irrigation needed: crop is {e.stage}."
    if e.stage == "pre-harvest (no irrigation)":
        return "Stop irrigating: the crop is within two weeks of maturity (PAU)."
    if e.irrigation_mm > 0:
        return f"Irrigate today: about {e.irrigation_mm / 10:.0f} cm of water."
    if y.irrigation_mm > 0:
        return (f"Skip irrigation if the forecast rain arrives; "
                f"otherwise irrigate about {y.irrigation_mm / 10:.0f} cm.")
    nxt = next((d for d in expected if d.date > today and d.irrigation_mm > 0), None)
    when = (f" Next irrigation expected {nxt.date:%a %d %b}." if nxt
            else f" None needed through {expected[-1].date:%d %b}.")
    return f"No irrigation today: {e.depth_mm / 10:.1f} cm of water expected in the field.{when}"


def fetch_weather(lat, lon, past_days, forecast_days=16):
    """Daily rain, rain probability and FAO-56 ET0 from Open-Meteo (free, no API key)."""
    r = requests.get(
        "https://api.open-meteo.com/v1/forecast",
        params={
            "latitude": lat,
            "longitude": lon,
            "daily": "precipitation_sum,precipitation_probability_max,et0_fao_evapotranspiration",
            "past_days": min(past_days, 92),  # Open-Meteo allows up to 92 past days
            "forecast_days": forecast_days,
            "timezone": "auto",
        },
        timeout=15,
    )
    r.raise_for_status()
    daily = r.json()["daily"]
    rows = []
    for i, day in enumerate(daily["time"]):
        et0 = daily["et0_fao_evapotranspiration"][i]
        if et0 is None:  # the far end of the forecast sometimes has gaps
            continue
        rows.append({
            "date": date.fromisoformat(day),
            "rain_mm": daily["precipitation_sum"][i] or 0.0,
            "rain_probability": daily["precipitation_probability_max"][i],
            "et0_mm": et0,
        })
    return rows


def past_days_needed(last_irrigation: date, today: date) -> int:
    return max(0, (today - last_irrigation).days) + 1
