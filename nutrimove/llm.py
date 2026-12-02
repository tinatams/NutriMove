"""
LLM explanations. Only aggregated facts are sent (no photos, no real personal data).
Uses the Anthropic API if ANTHROPIC_API_KEY is set; otherwise (or on any error) a template is used,
so the demo never breaks. To use another provider, change only explain().
"""
import json
import os

from . import config as C

SYSTEM = (
    "You are NutriMove, a supportive lifestyle assistant in a university IoT demo. Use ONLY the facts given. "
    "Calories are rough estimates from open datasets. Give no medical advice and never suggest extreme dieting "
    "or skipping meals. Write 3-4 plain sentences: what the pattern shows, one likely reason, one small suggestion."
)


def _daily_template(f: dict) -> str:
    s = (f"On {f['day']} you logged about {f['intake']} kcal across {f['n_meals']} meal(s). "
         f"Your estimated energy use was {f['expenditure']} kcal and your {f['goal']} target was {f['target']} kcal "
         f"({f['ratio']:.0%} of target). ")
    if f.get("unverified_meals"):
        s += f"{f['unverified_meals']} meal(s) are still waiting for you to verify and are not counted yet. "
    s += {"on_track": "Your eating matched your activity level well. ",
          "over": "You ate more than your activity level suggests. A walk after meals or a lighter portion could balance it. ",
          "under": "You ate less than your activity level suggests. Check that all meals were logged, and make sure you are eating enough. "}[f["status"]]
    if f["irregular"]:
        s += "Things to watch: " + "; ".join(f["irregular"]) + "."
    return s.strip()


def _weekly_template(f: dict) -> str:
    s = (f"Week ending {f['week_ending']}: {f['days_on_track']} of {f['days_with_data']} days were on track "
         f"({f['days_over']} above, {f['days_under']} below target). Average intake {f['avg_intake']} kcal, "
         f"average {f['avg_active_min']} active min/day. ")
    s += ("These habits look sustainable." if f["looks_sustainable"]
          else "Patterns to look at: " + "; ".join(f["pattern_notes"] or ["not enough on-track days yet"]) + ".")
    return s


def fallback_text(kind: str, facts: dict) -> str:
    return _daily_template(facts) if kind == "daily" else _weekly_template(facts)


def explain(kind: str, facts: dict) -> tuple[str, bool]:
    """kind: 'daily' | 'weekly'. Returns (text, used_llm)."""
    if os.environ.get("ANTHROPIC_API_KEY"):
        try:
            import anthropic
            resp = anthropic.Anthropic().messages.create(
                model=C.LLM_MODEL, max_tokens=300, system=SYSTEM,
                messages=[{"role": "user", "content": f"Write the {kind} summary for this data:\n{json.dumps(facts, indent=2)}"}])
            return resp.content[0].text.strip(), True
        except Exception as e:  # never let the LLM break the agent
            print(f"LLM unavailable, using template ({e})")
    return fallback_text(kind, facts), False
