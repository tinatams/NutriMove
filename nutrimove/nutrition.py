"""
Nutrition per 100 g for a Food-101 label.
Order: local cache -> USDA FoodData Central API (needs USDA_API_KEY) -> built-in approximate fallback.

  python -m nutrimove.nutrition fetch      # query USDA for all demo foods and cache the results
  python -m nutrimove.nutrition show pizza
"""
import json
import os
import sys

import requests

from .config import DATA_DIR, DEMO_FOODS

CACHE_PATH = DATA_DIR / "nutrition_cache.json"
USDA_URL = "https://api.nal.usda.gov/fdc/v1/foods/search"

# Food-101 label -> better USDA search phrase (default: label with spaces)
QUERY = {
    "french_fries": "french fries fast food", "hamburger": "hamburger sandwich fast food", "sushi": "sushi",
    "ramen": "ramen noodle soup", "caesar_salad": "caesar salad", "spaghetti_bolognese": "spaghetti with meat sauce",
    "omelette": "omelet", "chicken_wings": "chicken wings fried", "steak": "beef steak cooked",
    "tacos": "taco", "donuts": "doughnut", "dumplings": "dumpling", "grilled_salmon": "salmon cooked",
    "bibimbap": "bibimbap", "pizza": "pizza cheese", "fried_rice": "fried rice",
}

# kcal, protein g, carbs g, fat g per 100 g. APPROXIMATE values so the demo runs offline.
# Run `python -m nutrimove.nutrition fetch` to replace them with real USDA numbers.
FALLBACK = {
    "pizza": (266, 11, 33, 10), "hamburger": (254, 13, 24, 11), "french_fries": (312, 3.4, 41, 15),
    "fried_rice": (163, 4, 24, 6), "sushi": (150, 6, 28, 1), "ramen": (95, 4, 12, 3.5),
    "caesar_salad": (120, 5, 6, 9), "spaghetti_bolognese": (135, 7, 16, 4.5), "pancakes": (227, 6, 28, 10),
    "omelette": (154, 11, 0.6, 12), "ice_cream": (207, 3.5, 24, 11), "apple_pie": (237, 1.9, 34, 11),
    "chicken_wings": (290, 25, 2, 20), "steak": (245, 27, 0, 15), "tacos": (226, 9, 20, 12),
    "donuts": (420, 5, 49, 22), "bibimbap": (120, 5, 17, 3.5), "dumplings": (200, 8, 25, 7),
    "waffles": (291, 8, 33, 14), "grilled_salmon": (206, 22, 0, 12),
}
_NUTRIENT_IDS = {"kcal": (1008, 2047, 2048), "protein_g": (1003,), "fat_g": (1004,), "carbs_g": (1005,)}


def _load_cache() -> dict:
    return json.loads(CACHE_PATH.read_text()) if CACHE_PATH.exists() else {}


def parse_usda(food: dict) -> dict | None:
    """One USDA search hit -> {'kcal','protein_g','carbs_g','fat_g'} per 100 g, or None if energy is missing."""
    by_id = {n.get("nutrientId"): n.get("value") for n in food.get("foodNutrients", [])}
    out = {}
    for key, ids in _NUTRIENT_IDS.items():
        out[key] = next((float(by_id[i]) for i in ids if by_id.get(i) is not None), None)
    if out["kcal"] is None:
        return None
    return {k: (v if v is not None else 0.0) for k, v in out.items()}


def search_usda(label: str, api_key: str) -> dict | None:
    query = QUERY.get(label, label.replace("_", " "))
    r = requests.get(USDA_URL, timeout=15, params={
        "query": query, "pageSize": 10, "api_key": api_key,
        "dataType": "Survey (FNDDS),SR Legacy,Foundation"})
    r.raise_for_status()
    for food in r.json().get("foods", []):
        parsed = parse_usda(food)
        if parsed:
            return {**parsed, "source": "USDA FoodData Central", "description": food.get("description", "")}
    return None


def lookup(label: str) -> dict:
    """Nutrition per 100 g for a food label."""
    cache = _load_cache()
    if label in cache:
        return cache[label]
    key = os.environ.get("USDA_API_KEY")
    if key:
        try:
            result = search_usda(label, key)
            if result:
                cache[label] = result
                CACHE_PATH.parent.mkdir(exist_ok=True)
                CACHE_PATH.write_text(json.dumps(cache, indent=2))
                return result
        except requests.RequestException as e:
            print(f"USDA lookup failed for {label} ({e}); using fallback")
    k, p, c, f = FALLBACK.get(label, (200, 8, 25, 8))
    return {"kcal": k, "protein_g": p, "carbs_g": c, "fat_g": f,
            "source": "approximate fallback" if label in FALLBACK else "generic fallback", "description": label}


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "fetch":
        if not os.environ.get("USDA_API_KEY"):
            sys.exit("Set your key first:  export USDA_API_KEY=your_key_here")
        for food in DEMO_FOODS:
            n = lookup(food)
            print(f"{food:22s} {n['kcal']:6.0f} kcal  P{n['protein_g']:.0f} C{n['carbs_g']:.0f} F{n['fat_g']:.0f}  [{n['source']}] {n['description'][:45]}")
    elif cmd == "show" and len(sys.argv) > 2:
        print(lookup(sys.argv[2]))
    else:
        print(__doc__)
