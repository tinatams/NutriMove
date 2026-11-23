# NutriMove

AIoT food + activity monitoring. Open datasets act as virtual sensors:
Food-101 images = camera, WISDM accelerometer = wearable. An agent (Python rules + LLM) watches both
event streams over MQTT and helps the user keep eating and activity in balance.

> Status: Weeks 1-2 (setup, event format, both detectors). Agent + dashboard come in Weeks 3-5.

## Run it (Weeks 1-2)

```bash
pip install -r requirements.txt && playwright install chromium   # 1. install (chromium: WHAR dataset downloader)
docker compose up -d && python -m nutrimove.mq                   # 2. start broker + check it says BROKER OK
python -m nutrimove.activity train                               # 3. WISDM -> Random Forest -> held-out metrics
python -m nutrimove.food prepare && python -m nutrimove.food eval  # 4. Food-101 test images -> held-out metrics
```

Results land in `results/` (`activity_metrics.json`, `activity_confusion.png`, `food_metrics.json`).

## Layout

| Path | What |
|---|---|
| `nutrimove/config.py` | all settings (topics, demo foods, MET values, synthetic user) |
| `nutrimove/events.py` | the one event format used everywhere |
| `nutrimove/mq.py` | MQTT publish/subscribe helpers + broker smoke test |
| `nutrimove/activity.py` | WISDM windows -> features -> Random Forest |
| `nutrimove/food.py` | pretrained Food-101 classifier + held-out evaluation |
| `docs/` | problem card, one-page design, rubric checklist |

## Data and privacy

Only open datasets (WISDM, Food-101) and a synthetic user profile are used. No real personal or health data.
