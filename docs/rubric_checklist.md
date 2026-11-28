# Rubric Checklist (100 pts)

- [ ] **Working end-to-end loop (25)** Replay -> event -> agent -> action, live on the broker
- [ ] **Agent quality and safety (20)** tools listed, reasoning logged, human approval for food/serving size
- [ ] **Data and detection (15)** held-out metrics for both models; mistakes reported honestly
- [ ] **Demo, pitch, documentation (15)** README runs in <5 commands; 3-minute demo a non-engineer understands
- [ ] **Contract compliance (10)** works unchanged in the shared class home (week 7) - ask the instructor what is needed
- [ ] **Project presentation (10)** video covering each part
- [ ] **Understanding + AI use (5)** can explain any function; AI-use statement (tools, 5 key prompts, one thing AI got wrong)

Deliverables: repo + README, problem card (wk 1), one-page design, decision log (3 scenarios, one "no action"),
3-min demo video, 5 slides (user, problem, demo, results, next step), AI-use statement, contribution table.

## Where each item lives
| Rubric item | Evidence in this repo |
|---|---|
| End-to-end loop | `replay run ...` -> broker -> `agent run` -> `nutrimove/actions` (see `agent listen`) |
| Agent quality and safety | `rules.py`, `docs/design.md`, `docs/decision_log.md`, verify tab |
| Data and detection | `results/activity_metrics.json`, `results/food_metrics.json`, confusion matrix |
| Demo, pitch, docs | `README.md`, `docs/demo_script.md`, `docs/slides_outline.md` |
| Understanding + AI use | `docs/ai_use_statement.md`; be ready to explain `energy.py` and `rules.py` |
