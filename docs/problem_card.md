# Problem Card - NutriMove

**User:** An adult who wants to keep their eating and activity in balance but finds tracking tedious
(food apps and activity trackers are separate, so patterns across the two are invisible).

**Problem:** Nutrition and movement shape daily lifestyle, but they are logged in different places.
People cannot easily see whether what they eat matches how active they are.

**Our solution:** One system that recognizes meals (camera) and activities (wearable accelerometer),
estimates calories in vs. out, and uses an AI agent to flag patterns and give timely, explained suggestions.

**Virtual sensors (open datasets):**
| Sensor in a real system | Dataset used here |
|---|---|
| Wearable (e.g. Fitbit) accelerometer | WISDM, via the WHAR loader |
| Camera that sees meals | Food-101 images |
| Nutrition database | USDA FoodData Central (API) |

**Success looks like:**
- Activity classifier and food classifier have honest, held-out accuracy numbers.
- Replay -> event -> agent -> action runs live over MQTT.
- The agent acts when it should AND stays silent when it should not.
- The user can verify or correct every food the camera logs.

**Out of scope:** medical advice, real wearable/camera hardware, portion-size estimation from images
(serving size is confirmed by the user).
