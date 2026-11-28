# One-Page Design - NutriMove

## Flow
```
Replay (Food-101 images / WISDM windows)
   -> classifier (food ViT / activity RandomForest)
   -> event published to MQTT broker  (nutrimove/food, nutrimove/activity)
   -> agent subscribes, stores event, runs Python rules
   -> action published (nutrimove/actions) + shown on dashboard
```

## Data
- **WISDM** accelerometer, 20 Hz, 6 activities (walking, jogging, upstairs, downstairs, sitting, standing). 2 s windows, 50% overlap.
- **Food-101** images; demo set of 20 foods, 10 held-out test images each.
- **USDA FoodData Central**: calories, protein, carbs, fat per 100 g (cached locally).
- **Synthetic user**: weight, height, age, sex (used for calorie burn).

## Events (JSON, see `nutrimove/events.py`)
`{id, type, ts, source, payload}`
- food payload: `label, confidence, top3, image, status (pending|confirmed|rejected)`
- activity payload: `activity, confidence, duration_s`

## Agent tools (functions the agent may call)
| Tool | Purpose |
|---|---|
| `lookup_nutrition(food)` | USDA calories/macros per serving |
| `estimate_burn(activity, minutes, user)` | MET x weight x hours |
| `get_day_summary(date)` | intake, burn, meal times, active minutes |
| `notify(user, message)` | low-risk action: reminder / movement break |
| `request_info(user, question)` | ask the user to verify a food or serving size |
| `no_action(reason)` | explicit decision to do nothing (logged) |

## Decision rules (Python decides WHETHER to act; LLM writes the WORDS)
| Trigger | Action |
|---|---|
| Food confidence below threshold | `request_info` (human verifies on dashboard) |
| No meal logged for N hours in waking period | `notify`: remind to log a meal |
| Inactive (sitting) for N minutes | `notify`: movement break |
| Daily intake far above/below estimated burn | summary + LLM explanation (no alarm) |
| Normal day, nothing unusual | `no_action` |

Safety: the agent never edits a meal log without user approval; every decision is logged with its reason.
Calorie values are estimates, not medical advice.

## Evaluation plan
- Activity: held-out SUBJECTS, accuracy + macro-F1 + confusion matrix (`results/`).
- Food: held-out Food-101 test images, top-1/top-3, plus accuracy vs. confidence threshold.
- Agent: decision log over 3 scenarios, including one where the agent should NOT act.

## Stretch (only if time): lifestyle goals
User picks a goal (maintain / gradual loss / gradual gain) that shifts the daily calorie target by a fixed amount.
Dashboard compares intake vs. burn against that target. Skipped without penalty if time runs out.

## Implementation map
| Design item | Code |
|---|---|
| `lookup_nutrition` | `nutrition.lookup` (cache -> USDA API -> fallback) |
| `estimate_burn` | `energy.kcal_burned`, `energy.kcal_above_rest` |
| `get_day_summary` | `review.summarize_day`, `review.summarize_week` |
| `notify`, `request_info`, `no_action`, generate summary | decisions logged by `agent.py`, published on `nutrimove/actions` |
| Decision rules | `rules.py` (thresholds in `config.py`) |
| Human approval | meals count only after the user confirms them on the dashboard; the agent never edits the meal log |
| LLM | `llm.explain` (daily/weekly text; template fallback) |
