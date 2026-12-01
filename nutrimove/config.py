"""Central settings. Everything tweakable lives here."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
RESULTS_DIR = ROOT / "results"
MODELS_DIR = ROOT / "models"

# --- MQTT broker (see docker-compose.yml) ---
MQTT_HOST = "localhost"
MQTT_PORT = 1883
TOPIC_FOOD = "nutrimove/food"          # camera events
TOPIC_ACTIVITY = "nutrimove/activity"  # wearable events
TOPIC_ACTIONS = "nutrimove/actions"    # agent output (week 4)

# --- Food recognition ---
# ViT fine-tuned on the Food-101 train split. We only EVALUATE on the held-out test split.
FOOD_MODEL_ID = "nateraw/food"
FOOD_DEMO_DIR = DATA_DIR / "food_demo"
FOOD_IMAGES_PER_CLASS = 10
# 20-food demo set (all are Food-101 class names)
DEMO_FOODS = [
    "pizza", "hamburger", "french_fries", "fried_rice", "sushi",
    "ramen", "caesar_salad", "spaghetti_bolognese", "pancakes", "omelette",
    "ice_cream", "apple_pie", "chicken_wings", "steak", "tacos",
    "donuts", "bibimbap", "dumplings", "waffles", "grilled_salmon",
]

# --- Activity recognition (WISDM via WHAR loader) ---
WHAR_DIR = DATA_DIR / "whar"
WINDOW_SECONDS = 2.0
WINDOW_OVERLAP = 0.5
ACTIVITY_MODEL_PATH = MODELS_DIR / "activity_rf.joblib"

# MET values (Compendium of Physical Activities, rounded) - used in week 3
MET = {
    "walking": 3.5,
    "jogging": 7.0,
    "upstairs": 8.0,
    "downstairs": 3.5,
    "sitting": 1.3,
    "standing": 1.8,
}

# --- Synthetic user (no real personal/health data goes into any GenAI tool) ---
USER = {"name": "Demo User", "age": 25, "sex": "F", "weight_kg": 60.0, "height_cm": 165.0}
# These are only DEFAULTS: the dashboard Settings tab saves your real numbers in the database and overrides them.
# (Optional, older way: put them in data/user.json, e.g. {"age": 20, "sex": "F", "weight_kg": 55, "height_cm": 160}.
# Heart-rate calories depend on them.) Real body data then lives in your local database (the LLM only gets daily
# totals, never these numbers directly), so update docs/ai_use_statement.md if you switch from the synthetic user.
_USER_FILE = DATA_DIR / "user.json"
if _USER_FILE.exists():
    USER = {**USER, **json.loads(_USER_FILE.read_text())}

# ===================== Weeks 3-5 =====================
DB_PATH = DATA_DIR / "nutrimove.db"
UPLOADS_DIR = DATA_DIR / "uploads"
REPLAY_WINDOWS_PATH = DATA_DIR / "replay_windows.npz"
TOPIC_CONTROL = "nutrimove/control"      # end_of_day / end_of_week / reset

# One activity event = one classified WISDM window standing in for this many minutes (time-compressed replay)
ACTIVITY_EVENT_MIN = 5

ACTIVE = {"walking", "jogging", "upstairs", "downstairs"}
SEDENTARY = {"sitting"}

# --- Lifestyle goals (stretch): shift the daily calorie target by a fixed amount ---
GOALS = {"maintain": 0, "gradual loss": -250, "gradual gain": 250}
DEFAULT_GOAL = "maintain"
MIN_TARGET_KCAL = 1200       # the target is never set below this
BALANCE_BAND = 0.20          # intake within +/-20% of target = "on track"

# --- Agent rule thresholds ---
FOOD_LOW_CONF = 0.60         # below this the agent asks the user to check the food (tune from results/food_metrics.json)
INACTIVE_MIN = 60            # consecutive sitting minutes before a movement-break reminder
INACTIVE_COOLDOWN_MIN = 120
WAKING_START, WAKING_END = 7, 22
FIRST_MEAL_BY_HOUR = 11      # no meal logged by this hour -> reminder
MEAL_GAP_H = 6               # no new meal for this long -> reminder
LAST_MEAL_REMINDER_HOUR = 21
MEAL_COOLDOWN_MIN = 180
REVIEW_MEAL_GAP_H = 7        # end-of-day review flags gaps longer than this
ACTIVE_MIN_TARGET = 20       # active minutes/day considered a healthy minimum

# --- LLM (explanations + summaries). Needs ANTHROPIC_API_KEY; falls back to templates without it. ---
LLM_MODEL = "claude-sonnet-5-5"

# Typical serving sizes in grams (starting values; the user confirms/edits on the dashboard)
DEFAULT_SERVING_G = {
    "pizza": 120, "hamburger": 200, "french_fries": 117, "fried_rice": 200, "sushi": 150,
    "ramen": 400, "caesar_salad": 200, "spaghetti_bolognese": 250, "pancakes": 150, "omelette": 120,
    "ice_cream": 100, "apple_pie": 125, "chicken_wings": 150, "steak": 200, "tacos": 100,
    "donuts": 60, "bibimbap": 350, "dumplings": 120, "waffles": 100, "grilled_salmon": 150,
}

# ===================== Live phone (Sensor Logger) + heart rate =====================
PHONE_PORT = 8000                # Sensor Logger pushes here: http://<laptop-ip>:8000/data
LIVE_EVENT_SECONDS = 30          # one activity event per this many seconds of phone data
LIVE_SAMPLE_HZ = 20              # WISDM rate: phone data is resampled to this before the classifier sees it

# How calorie burn is estimated for each activity event:
#   "motion"    - MET of the classified activity (original behaviour; ignores heart rate)
#   "hybrid"    - heart rate when it is available and high enough to be reliable, otherwise MET   (recommended)
#   "heartrate" - heart rate only; below HR_MIN_RELIABLE or without HR the event counts as resting (extra = 0)
ENERGY_MODE = "hybrid"
HR_MIN_RELIABLE = 90             # bpm. The Keytel formula is only validated during exercise (roughly 90-150+ bpm)
HR_VALID_RANGE = (30, 220)       # readings outside this are sensor glitches and are dropped
