import os
import joblib
from threading import Lock

_LOCK = Lock()
_DEMAND_MODEL = None
_LOADED = False

BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DEMAND_MODEL_PATH = os.path.join(BASE_DIR, "app", "ml", "saved_models", "demand_model.joblib")


def get_demand_model():
    """Lazily loads and caches the trained demand forecasting RandomForest model."""
    global _DEMAND_MODEL, _LOADED
    if _LOADED:
        return _DEMAND_MODEL

    with _LOCK:
        if _LOADED:
            return _DEMAND_MODEL
        if os.path.exists(DEMAND_MODEL_PATH):
            try:
                _DEMAND_MODEL = joblib.load(DEMAND_MODEL_PATH)
                print(f"Loaded Demand Model from {DEMAND_MODEL_PATH}")
            except Exception as e:
                print(f"Warning: Unable to load Demand Model: {e}")
                _DEMAND_MODEL = None
        else:
            print(f"Warning: Demand Model not found at {DEMAND_MODEL_PATH}")
        _LOADED = True

    return _DEMAND_MODEL
