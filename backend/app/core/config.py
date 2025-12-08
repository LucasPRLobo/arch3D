"""
arch3D Configuration
=====================
Central configuration for geometry defaults, paths, and rendering options.
"""
from pathlib import Path
from dataclasses import dataclass, field
from typing import Tuple, List


@dataclass
class GeometrySettings:
    """Architectural geometry parameters."""
    
    # Wall dimensions
    wall_height: float = 2.8          # meters (standard residential ceiling)
    wall_thickness: float = 15.0      # SVG units (will be converted to meters)
    
    # Floor/ceiling
    floor_thickness: float = 0.20     # meters (20cm slab)
    ceiling_thickness: float = 0.15   # meters
    include_ceiling: bool = False     # Whether to generate ceiling
    
    # Scale conversion (SVG units to meters)
    # Assuming 1 SVG unit = 1cm by default, so 100 units = 1 meter
    svg_to_meters: float = 0.01       # 1 SVG unit = 0.01 meters (1cm)
    
    # Alternative common scales:
    # svg_to_meters = 0.001   # 1 SVG unit = 1mm
    # svg_to_meters = 0.0254  # 1 SVG unit = 1 inch
    # svg_to_meters = 1.0     # 1 SVG unit = 1 meter


@dataclass  
class ColorSettings:
    """RGBA colors for different architectural elements."""
    
    exterior_walls: Tuple[int, int, int, int] = (245, 240, 230, 255)   # Warm white
    interior_walls: Tuple[int, int, int, int] = (235, 230, 220, 255)   # Slightly darker
    floor_slab: Tuple[int, int, int, int] = (180, 175, 170, 255)       # Gray concrete
    ceiling: Tuple[int, int, int, int] = (250, 250, 250, 255)          # White


class Settings:
    """
    Main configuration class for arch3D.
    """
    # Paths
    BASE_DIR: Path = Path(__file__).resolve().parents[2]
    DATA_DIR: Path = BASE_DIR / "data"
    FLOORPLAN_DIR: Path = DATA_DIR / "floorplans"
    MODEL_DIR: Path = DATA_DIR / "models"
    
    # Geometry (legacy attributes for backward compatibility)
    DEFAULT_WALL_HEIGHT: float = 2.8        # meters
    DEFAULT_WALL_THICKNESS: float = 15.0    # SVG units
    
    # New structured settings
    geometry: GeometrySettings = None
    colors: ColorSettings = None
    
    def __init__(self):
        self.geometry = GeometrySettings()
        self.colors = ColorSettings()
        
        # Ensure directories exist
        self.DATA_DIR.mkdir(parents=True, exist_ok=True)
        self.FLOORPLAN_DIR.mkdir(parents=True, exist_ok=True)
        self.MODEL_DIR.mkdir(parents=True, exist_ok=True)


# Global settings instance
settings = Settings()

# Ensure directories exist at import time
settings.DATA_DIR.mkdir(parents=True, exist_ok=True)
settings.FLOORPLAN_DIR.mkdir(parents=True, exist_ok=True)
settings.MODEL_DIR.mkdir(parents=True, exist_ok=True)


# Preset configurations for different building types
PRESETS = {
    "residential": GeometrySettings(
        wall_height=2.7,
        wall_thickness=15.0,
        floor_thickness=0.20,
        svg_to_meters=0.01,
    ),
    "commercial": GeometrySettings(
        wall_height=3.5,
        wall_thickness=20.0,
        floor_thickness=0.30,
        svg_to_meters=0.01,
    ),
    "industrial": GeometrySettings(
        wall_height=5.0,
        wall_thickness=25.0,
        floor_thickness=0.40,
        svg_to_meters=0.01,
    ),
    "dollhouse": GeometrySettings(
        wall_height=1.5,
        wall_thickness=10.0,
        floor_thickness=0.10,
        svg_to_meters=0.01,
    ),
}