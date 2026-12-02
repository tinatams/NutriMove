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

## Live food camera (overlay)

```bash
python -m nutrimove.live                 # laptop webcam -> http://localhost:8001 (only this laptop can reach it)
python -m nutrimove.live --lan           # phone camera: HTTPS on your Wi-Fi + secret token in the URL it prints
python -m nutrimove.live --fps 0.5       # lighter (default 1 frame per second); add --direct to skip the broker
```
The page sends a small frame to the food model every 1/fps seconds and shows the best guess in the corner (smoothed over
the last few frames). "Log this meal" sends it to the agent like any other camera event; confirm it in the Verify tab.
The model knows 101 foods only and labels the whole frame, so non-food shows as "looking...". On a phone the browser
warns about the self-made certificate once: choose Advanced / Show Details, then continue. Stop with Ctrl+C.

## Settings tab (your measurements)

The dashboard's **Settings** tab edits your name, age, sex, weight, height and the calorie-burn method; they are saved in the
database and used by every calorie formula (`config.USER` and `data/user.json` are only defaults). New activity events use
the new numbers immediately; press "Recalculate" there to update events that were already stored.

# FUTURE STEPS -- NOT FULLY IMPLEMENTED DUE TO PHYSICAL LIMITATIONS
## Live phone (Sensor Logger) and heart rate

The phone can replace the WISDM replay as the "wearable". It uses the same classifier, events and agent.

```bash
mosquitto -c mosquitto.conf                  # broker + agent + dashboard as in the demo above
python -m nutrimove.agent run
python -m nutrimove.phone serve              # 4th terminal: prints the URL to type into Sensor Logger
streamlit run nutrimove/dashboard.py
```
In Sensor Logger enable HTTP push to the printed URL (phone and laptop on the same Wi-Fi), turn on ONE accelerometer
that includes gravity (a still phone should read about 1 g), and heart rate if you have a source for it.
Open `http://<laptop-ip>:8000/` on the phone to check which sensors arrive. No phone handy? `python -m nutrimove.phone
simulate walking --hr 130` sends fake Sensor Logger data; add `--direct` to `serve` to skip the broker.

Phone camera: open the dashboard on the phone, tab "Try it live", use the uploader and choose "Take Photo".

Optional: `python -m nutrimove.agent listen` shows the notifications as they are published (the "phone").

**Calorie burn mode** (`ENERGY_MODE` in `config.py`): `motion` (MET of the detected activity), `hybrid` (heart rate when
>= 90 bpm, otherwise MET; default) or `heartrate` (heart rate only). The Today tab shows heart-rate vs motion-only burn side by side.
Put your own age, sex, weight, height in `data/user.json` (see `config.py`) so the heart-rate formula fits you.
