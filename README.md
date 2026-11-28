# NutriMove

AIoT food + activity monitoring. Open datasets act as virtual sensors: Food-101 images = camera, WISDM accelerometer = wearable.
Events travel over MQTT to an AI agent (Python rules decide *whether* to act, an LLM writes the explanations),
and a Streamlit dashboard lets the user verify meals and see whether eating matches activity.

```
Replay (WISDM windows / Food-101 images) -> classifiers -> events -> MQTT broker -> agent (rules + LLM) -> actions
                                                                                         |-> SQLite -> dashboard
```

## One-time setup

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt && playwright install chromium
python -m nutrimove.activity train && python -m nutrimove.food prepare   # downloads data, trains, evaluates (results/)
```

Optional keys (the system works without them, using fallback values and template text):
```bash
export USDA_API_KEY=...        # real USDA nutrition (free: fdc.nal.usda.gov); then: python -m nutrimove.nutrition fetch
export ANTHROPIC_API_KEY=...   # LLM-written summaries
```

## Run the demo (4 commands, one terminal each; activate the venv in each)

```bash
mosquitto -c mosquitto.conf                         # 1. broker (or: docker compose up)
python -m nutrimove.agent run                       # 2. the agent
streamlit run nutrimove/dashboard.py                # 3. the dashboard
python -m nutrimove.replay run balanced_day --reset # 4. the "sensors": try balanced_day, sedentary_no_meals, low_confidence_meal, week
```
In the dashboard: verify the meals (Verify tab), watch the Today and Agent tabs update.
Optional: `python -m nutrimove.agent listen` shows the notifications as they are published (the "phone").

## Checks

```bash
python -m pytest -q                                  # offline tests (no models, no broker needed)
python -m nutrimove.replay decision-log              # runs all scenarios, writes docs/decision_log.md
python -m nutrimove.replay run week --direct --fake --auto-confirm   # whole pipeline without models or broker
```

## Layout

| Path | What |
|---|---|
| `nutrimove/activity.py`, `food.py` | the two detectors + held-out evaluation |
| `nutrimove/replay.py`, `scenarios.py` | datasets -> live events; the simulated days |
| `nutrimove/agent.py`, `rules.py`, `review.py`, `llm.py` | the agent: rules, daily/weekly reviews, LLM text |
| `nutrimove/energy.py`, `nutrition.py` | calorie maths, USDA lookup (cached, with offline fallback) |
| `nutrimove/db.py`, `mq.py`, `events.py`, `config.py` | storage, broker helpers, event format, settings |
| `nutrimove/dashboard.py` | Streamlit UI |
| `docs/` | problem card, design, decision log, demo script, slides outline, AI-use statement, contributions |

## Data and privacy
Only open datasets (WISDM, Food-101) and a synthetic user profile are used. Only aggregated, synthetic numbers are sent to the LLM; no photos, no real personal or health data.
Calories are rough estimates, not medical advice.
