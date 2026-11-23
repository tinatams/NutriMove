"""Central settings. Everything tweakable lives here."""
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
