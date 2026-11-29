# Rain Crop

Daily irrigation advice for transplanted rice in Punjab, India. Tell it where the field is, when you transplanted, the variety, the soil and when you last irrigated. It reads the weather forecast and tells you whether to irrigate today, how much, and when the next irrigation is likely.

## How it works

- **Weather:** [Open-Meteo](https://open-meteo.com) (free, no API key): daily rain, chance of rain, and FAO-56 reference evapotranspiration (ET0) for the past days and the next 16 days.
- **Crop water use:** ET0 × rice crop coefficient (Kc) from [FAO-56](https://www.fao.org/4/x0490e/x0490e0b.htm) Table 12 (1.05 → 1.20 → 0.75). The FAO stage lengths (Table 11) are scaled to each variety's duration.
- **Drainage:** a fixed daily percolation loss by soil type (rough typical values; see `SOILS` in `model.py`).
- **When to irrigate:** the [PAU Package of Practices, Kharif 2026](https://www.pau.edu/content/ccil/pf/pp_kharif.pdf) rules:
  - keep water standing for 2 weeks after transplanting,
  - then irrigate 2 days after the ponded water has soaked in,
  - never more than 10 cm of standing water,
  - stop about 2 weeks before maturity.
- **Uncertainty:** two scenarios. *Expected* counts forecast rain × its probability; *No rain* assumes none falls. When they disagree, the advice says "skip if the rain arrives, otherwise irrigate".

Varieties and durations (days after transplanting, PAU 2026): PR 126 (93), PR 130 (105), PR 131 (110), PR 132 (111), PR 133 (111), Pusa Basmati 1509 (95), Pusa Basmati 1121 (107), Pusa Basmati 1718 (114).

## Run it

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt pytest
.venv/bin/streamlit run app.py
.venv/bin/python -m pytest
```

## Limits

- Rice only. Other crops need a soil-moisture model instead of a ponded-water one.
- Percolation values are typical, not measured; Kc is not adjusted for local wind and humidity.
- The tool doesn't remember fields: enter the last irrigation date each time.

## Roadmap

1. Daily advice sent by Telegram, then WhatsApp, with "done" replies to record irrigations.
2. Saved fields.
3. More crops.
