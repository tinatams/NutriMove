# 3-Minute Demo Video Script

Record the screen with the dashboard and a terminal side by side. Say it in your own words.

| Time | Show | Say |
|---|---|---|
| 0:00 | Title / problem card | Who it's for and the problem: food and activity are tracked separately, so you can't see if they match. |
| 0:20 | Architecture diagram (README) | Open datasets are the sensors: Food-101 = camera, WISDM = wearable. Everything flows over MQTT to the agent. |
| 0:40 | Terminals: broker, agent running. Start `replay run balanced_day --reset` | Replay publishes events live; the agent prints each event it handles. |
| 1:00 | Dashboard, Verify tab | The camera guessed the food; the user confirms or corrects it and sets the serving. Human approval before anything counts. |
| 1:25 | Today tab | Calories eaten vs. estimated energy use (resting + activity). The dashboard says whether the eating matches the activity level. Mention the lifestyle goal selector. |
| 1:50 | Run `sedentary_no_meals` | Now the agent acts: meal reminder, movement break. Show the Agent tab with the reason for each decision. |
| 2:15 | Back to `balanced_day` log | Equally important: when nothing is wrong the agent does nothing (no_action), and still writes the daily summary. |
| 2:30 | `results/` and decision log | Results: held-out accuracy for both models (use your real numbers), false alarms, mistakes reported honestly. |
| 2:50 | Next steps | Real camera + wearable, portion-size estimation, more users. |

Tips: run the scenarios once beforehand so you know the numbers; keep `--delay` small so the replay finishes within the clip.
