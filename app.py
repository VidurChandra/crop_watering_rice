from datetime import date, timedelta

import altair as alt
import pandas as pd
import requests
import streamlit as st

from model import (SOILS, VARIETIES, advice, fetch_weather, past_days_needed, simulate,
                   stage_for_day)

st.set_page_config(page_title="Rain Crop: rice irrigation advice", page_icon="🌾", layout="wide")

today = date.today()
MAX_PAST_DAYS = 90

if "last_irrigation" not in st.session_state:
    st.session_state.last_irrigation = today - timedelta(3)


@st.cache_data(ttl=3600, show_spinner="Fetching the weather forecast…")
def weather_for(lat, lon, past_days):
    return fetch_weather(lat, lon, past_days)


with st.sidebar:
    st.header("Your field")
    lat = st.number_input("Latitude", value=31.33, min_value=-90.0, max_value=90.0, format="%.4f")
    lon = st.number_input("Longitude", value=75.58, min_value=-180.0, max_value=180.0, format="%.4f")
    st.caption("Default: Jalandhar, Punjab")
    transplant = st.date_input("Transplanting date", value=today - timedelta(40),
                               max_value=today + timedelta(30))
    variety = st.selectbox("Variety", list(VARIETIES), index=list(VARIETIES).index("PR 131"),
                           format_func=lambda v: f"{v} ({VARIETIES[v]} days)")
    soil = st.selectbox("Soil", list(SOILS), index=1)
    st.date_input("Last irrigation", key="last_irrigation",
                  min_value=today - timedelta(MAX_PAST_DAYS), max_value=today)
    st.button("💧 I irrigated today", width="stretch",
              on_click=lambda: st.session_state.update(last_irrigation=today))

st.title("🌾 Rain Crop")
st.caption("Daily irrigation advice for transplanted rice in Punjab, from the weather forecast.")

if not 5 <= today.month <= 10:
    st.info("It's outside the kharif rice season, so the forecast is winter weather. "
            "The advice still shows how the model works.")

last = st.session_state.last_irrigation
try:
    weather = weather_for(round(lat, 2), round(lon, 2), past_days_needed(min(last, transplant), today))
except requests.RequestException as e:
    st.error(f"Couldn't reach the weather service (Open-Meteo): {e}")
    st.stop()

expected = simulate(weather, transplant, variety, soil, last, today)
dry = simulate(weather, transplant, variety, soil, last, today, dry_forecast=True)
if not expected:
    st.warning("No weather data for these dates. Check the transplanting and irrigation dates.")
    st.stop()

dat = (today - transplant).days
t = next((d for d in expected if d.date == today), expected[0])

st.subheader(advice(expected, dry, today))
st.caption(f"Crop stage: **{stage_for_day(dat, VARIETIES[variety])}**")
c1, c3, c4 = st.columns(3)
c1.metric("Days since transplanting", max(dat, 0), help=f"{variety} matures in about {VARIETIES[variety]} days")
c3.metric("Water in field tonight", f"{t.depth_mm / 10:.1f} cm", help="After today's advice is followed")
rain_3d = sum(d.rain_mm for d in expected if today <= d.date < today + timedelta(3))
c4.metric("Expected rain, next 3 days", f"{rain_3d:.0f} mm")

# Chart: standing water for both scenarios, with irrigation days marked.
rows = []
for label, days in (("Expected rain", expected), ("No rain", dry)):
    for d in days:
        rows.append({"Date": pd.Timestamp(d.date), "Water depth (cm)": d.depth_mm / 10,
                     "Scenario": label, "Irrigation (cm)": d.irrigation_mm / 10})
df = pd.DataFrame(rows)
end = today + timedelta(14)
df = df[df["Date"] <= pd.Timestamp(end)]

colors = alt.Scale(domain=["Expected rain", "No rain"], range=["#2b7bb9", "#d08c2f"])
lines = alt.Chart(df).mark_line(interpolate="step-after").encode(
    x="Date:T", y=alt.Y("Water depth (cm):Q", scale=alt.Scale(domain=[0, 10])),
    color=alt.Color("Scenario:N", scale=colors))
points = alt.Chart(df[df["Irrigation (cm)"] > 0]).mark_point(size=90, filled=True, shape="triangle-up").encode(
    x="Date:T", y="Water depth (cm):Q", color=alt.Color("Scenario:N", scale=colors),
    tooltip=["Date:T", "Scenario:N", alt.Tooltip("Irrigation (cm):Q", format=".1f")])
today_rule = alt.Chart(pd.DataFrame({"Date": [pd.Timestamp(today)]})).mark_rule(strokeDash=[4, 4]).encode(x="Date:T")
st.markdown("**Standing water, next 14 days** (▲ = irrigation day; dashed line = today)")
st.altair_chart(lines + points + today_rule, width="stretch")

st.caption(
    f"Why: today the crop uses ET0 {t.et0_mm:.1f} mm × Kc {t.kc:.2f} plus {SOILS[soil]:.0f} mm/day "
    f"draining into {soil.lower()} soil = {t.loss_mm:.1f} mm/day. "
    "'Expected rain' counts forecast rain × its probability; 'No rain' assumes none falls."
)

with st.expander("Day-by-day numbers"):
    table = pd.DataFrame([{
        "Date": d.date, "Stage": d.stage, "Rain (mm)": d.rain_mm,
        "Rain chance (%)": d.rain_probability, "ET0 (mm)": d.et0_mm, "Kc": d.kc,
        "Water used (mm)": d.loss_mm, "Irrigate (mm)": d.irrigation_mm, "Depth (mm)": d.depth_mm,
    } for d in expected])
    st.dataframe(table, hide_index=True, width="stretch")

with st.expander("How the advice is worked out"):
    st.markdown("""
- **Weather:** [Open-Meteo](https://open-meteo.com) forecast: daily rain, chance of rain, and FAO-56 reference evapotranspiration (ET0).
- **Crop water use:** ET0 × rice crop coefficient (Kc) from FAO-56 Table 12 (1.05 → 1.20 → 0.75), with stage lengths scaled to the variety's duration.
- **Drainage:** a fixed daily percolation loss by soil type (rough typical values).
- **When to irrigate** (PAU Package of Practices, Kharif 2026): keep water standing for 2 weeks after transplanting; then irrigate 2 days after the ponded water has soaked in; never more than 10 cm deep; stop about 2 weeks before maturity.
- **Assumption:** the field was filled to 10 cm on the last irrigation date with no irrigation since, and future irrigations follow this advice.
""")
