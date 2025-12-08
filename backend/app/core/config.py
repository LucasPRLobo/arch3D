from pathlib import Path


class Settings:
    """
    Basic config for paths and general settings.
    Extend this later with env vars (DB, etc).
    """
    BASE_DIR: Path = Path(__file__).resolve().parents[2]

    DATA_DIR: Path = BASE_DIR / "data"
    FLOORPLAN_DIR: Path = DATA_DIR / "floorplans"
    MODEL_DIR: Path = DATA_DIR / "models"

    # Default wall height for future versions (not used yet)
    DEFAULT_WALL_HEIGHT: float = 3.0


settings = Settings()

# Ensure directories exist at import time
settings.DATA_DIR.mkdir(parents=True, exist_ok=True)
settings.FLOORPLAN_DIR.mkdir(parents=True, exist_ok=True)
settings.MODEL_DIR.mkdir(parents=True, exist_ok=True)
