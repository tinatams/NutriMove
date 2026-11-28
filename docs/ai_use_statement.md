# AI-Use Statement

Fill this in yourself and keep it honest; it is graded for honesty, not for avoiding AI.

**Tools used:** Claude (code, planning, documentation) - add any others (Copilot, ChatGPT...).

**The 5 most important prompts** (copy your real ones from your chat history):
1. ...
2. ...
3. ...
4. ...
5. ...

**One thing the AI got wrong and how I caught it:**
Pick something that really happened to you. Examples from this build, if they match your experience:
- The setup instructions assumed `pip` and Docker were installed; on my Mac I got `command not found`, so I switched to `pip3`/a venv and Homebrew Mosquitto.
- A scenario's first tuning made the balanced day trigger an inactivity alert; I caught it because a test for "the agent should not act" failed.
Describe what you saw, how you verified the fix, and what you changed.

**What I wrote or checked myself:** (e.g. read and can explain `rules.py`, `energy.py`, chose the thresholds from my own results)

**Data note:** only open datasets and synthetic data were used with GenAI tools.
