# 5-Slide Outline (user, problem, demo, results, next step)

1. **User** - persona (adult tracking eating and activity), what they do today, why it's tedious.
2. **Problem** - food and activity are logged separately; goal: one system that checks if they match and nudges at the right time. Architecture diagram.
3. **Demo** - 3 screenshots: Verify tab, Today tab (intake vs. activity), Agent tab (a notification and a "no action"). One sentence on the agent: Python rules decide, LLM explains.
4. **Results** - activity: held-out accuracy + macro-F1 + confusion matrix; food: top-1/top-3 + accuracy by confidence threshold; agent: the 3+ scenarios from the decision log, including the one where it did not act. State the limits (small test set, estimates, simulated time).
5. **Next step** - real camera/wearable, portion estimation, per-user calibration, privacy and consent.

Fill every number from `results/` and `docs/decision_log.md`.
