"""
Deterministic 3D Shell Generator
=================================
Converts parsed SVG floorplans into 3D architectural shell meshes.

V0.0.3 - Proper architectural shell generation:
- Hollow outer walls
- Interior partitions
- Floor slab
- Proper mesh composition

"""
from pathlib import Path
import uuid
from typing import List, Optional

import numpy as np
import trimesh
from shapely.geometry import Polygon, MultiPolygon
from shapely.validation import make_valid

from app.core.config import settings
from app.ml.shell_generator.svg_parser import parse_floorplan_from_svg, ParsedFloorplan


def _safe_extrude_polygon(poly: Polygon, height: float) -> Optional[trimesh.Trimesh]:
    """
    Safely extrude a 2D Shapely Polygon into a 3D mesh.
    Handles validation and error cases.
    """
    if poly is None:
        return None
    
    if not isinstance(poly, Polygon):
        return None
    
    if not poly.is_valid:
        poly = make_valid(poly)
        if not isinstance(poly, Polygon):
            return None
    
    if poly.area <= 0:
        return None
    
    try:
        mesh = trimesh.creation.extrude_polygon(poly, height)
        if mesh is not None and len(mesh.vertices) > 0:
            return mesh
    except Exception as e:
        print(f"Warning: Failed to extrude polygon: {e}")
    
    return None


def _create_floor_slab(footprint: Polygon, thickness: float = 0.1) -> Optional[trimesh.Trimesh]:
    """
    Create a thin floor slab mesh from a footprint polygon.
    The slab sits at Z=0 with the given thickness.
    """
    if footprint is None:
        return None
    
    mesh = _safe_extrude_polygon(footprint, thickness)
    if mesh is not None:
        # Floor slab stays at Z=0 (bottom of the building)
        pass
    return mesh


def _create_wall_mesh(wall_poly: Polygon, height: float) -> Optional[trimesh.Trimesh]:
    """
    Create a wall mesh from a wall polygon.
    Walls are extruded from Z=0 to the specified height.
    """
    return _safe_extrude_polygon(wall_poly, height)


def _apply_material_color(mesh: trimesh.Trimesh, color: List[int]) -> trimesh.Trimesh:
    """
    Apply a uniform color to a mesh for visualization.
    """
    if mesh is not None:
        mesh.visual.face_colors = color
    return mesh


def _flip_polygon_y(poly: Polygon, max_y: float) -> Polygon:
    """
    Flip a polygon's Y coordinates to convert from SVG (Y-down) to 3D (Y-up).
    """
    if poly is None:
        return None
    
    exterior_coords = [(x, max_y - y) for x, y in poly.exterior.coords]
    
    # Handle holes (interior rings)
    holes = []
    for interior in poly.interiors:
        hole_coords = [(x, max_y - y) for x, y in interior.coords]
        holes.append(hole_coords)
    
    return Polygon(exterior_coords, holes)


def _flip_floorplan_y(floorplan: ParsedFloorplan) -> ParsedFloorplan:
    """
    Flip all geometry Y coordinates to convert from SVG to 3D coordinate system.
    """
    if floorplan.raw_footprint is None:
        return floorplan
    
    # Get the max Y from the footprint bounds
    bounds = floorplan.raw_footprint.bounds  # (minx, miny, maxx, maxy)
    max_y = bounds[3]
    
    # Flip each component
    flipped_outer_wall = None
    if floorplan.outer_wall_ring:
        flipped_outer_wall = _flip_polygon_y(floorplan.outer_wall_ring, max_y)
    
    flipped_interior = []
    for wall in floorplan.interior_walls:
        flipped = _flip_polygon_y(wall, max_y)
        if flipped:
            flipped_interior.append(flipped)
    
    flipped_floor = None
    if floorplan.floor_slab:
        flipped_floor = _flip_polygon_y(floorplan.floor_slab, max_y)
    
    flipped_footprint = None
    if floorplan.raw_footprint:
        flipped_footprint = _flip_polygon_y(floorplan.raw_footprint, max_y)
    
    return ParsedFloorplan(
        outer_wall_ring=flipped_outer_wall,
        interior_walls=flipped_interior,
        floor_slab=flipped_floor,
        raw_footprint=flipped_footprint
    )


def _estimate_svg_scale(floorplan: ParsedFloorplan) -> float:
    """
    Estimate a reasonable wall height based on the SVG footprint size.
    
    Assumes typical architectural proportions:
    - Residential ceiling height ~2.7-3.0m
    - Room width typically 3-6m
    
    Returns wall height in SVG units.
    """
    if floorplan.raw_footprint is None:
        return 100.0  # Default fallback
    
    bounds = floorplan.raw_footprint.bounds  # (minx, miny, maxx, maxy)
    width = bounds[2] - bounds[0]
    height = bounds[3] - bounds[1]
    
    # Use the smaller dimension as reference
    smaller_dim = min(width, height)
    
    # Typical room is ~4m wide, walls ~2.7m high
    # So wall height should be roughly 0.6-0.7x the room width
    # This gives reasonable proportions for most floorplans
    estimated_wall_height = smaller_dim * 0.15  # 15% of smaller dimension
    
    # Clamp to reasonable range (not too short, not too tall)
    min_height = smaller_dim * 0.08
    max_height = smaller_dim * 0.25
    
    return max(min_height, min(estimated_wall_height, max_height))


def generate_3d_shell_from_svg(svg_path: Path, output_dir: Path) -> Path:
    """
    Generate a 3D architectural shell from an SVG floorplan.
    
    Pipeline:
    1. Parse SVG into architectural elements (walls, floor)
    2. Estimate appropriate wall height based on floor size
    3. Create 3D meshes for each element
    4. Compose into a scene
    5. Export as GLB
    
    Args:
        svg_path: Path to the input SVG file
        output_dir: Directory to save the output GLB file
    
    Returns:
        Path to the generated GLB file
    """
    output_dir.mkdir(parents=True, exist_ok=True)
    
    # 1) Parse the SVG into architectural elements
    floorplan: ParsedFloorplan = parse_floorplan_from_svg(
        svg_path=svg_path,
        wall_thickness=settings.DEFAULT_WALL_THICKNESS,
    )
    
    # 2) Flip Y coordinates (SVG Y-down → 3D Y-up)
    floorplan = _flip_floorplan_y(floorplan)
    
    meshes: List[trimesh.Trimesh] = []
    
    # Check if we got valid geometry
    has_geometry = (
        floorplan.outer_wall_ring is not None or
        len(floorplan.interior_walls) > 0 or
        floorplan.floor_slab is not None
    )
    
    if not has_geometry:
        # Fallback: create a simple reference cube
        print("Warning: No valid geometry found in SVG, creating fallback cube")
        fallback_mesh = trimesh.creation.box(extents=(1.0, 1.0, 1.0))
        _apply_material_color(fallback_mesh, [200, 200, 200, 255])
        meshes.append(fallback_mesh)
    else:
        # 2) Estimate wall height based on SVG scale
        wall_height = _estimate_svg_scale(floorplan)
        floor_thickness = wall_height * 0.05  # Floor is 5% of wall height
        
        print(f"  Auto-scaled wall height: {wall_height:.1f} SVG units")
        
        # 3) Create floor slab
        if floorplan.floor_slab is not None:
            floor_mesh = _create_floor_slab(floorplan.floor_slab, floor_thickness)
            if floor_mesh is not None:
                # Translate floor slightly down so walls sit on top
                floor_mesh.apply_translation([0, 0, -floor_thickness])
                _apply_material_color(floor_mesh, [180, 180, 180, 255])  # Gray floor
                meshes.append(floor_mesh)
        
        # 4) Create outer walls
        if floorplan.outer_wall_ring is not None:
            wall_mesh = _create_wall_mesh(
                floorplan.outer_wall_ring,
                height=wall_height
            )
            if wall_mesh is not None:
                _apply_material_color(wall_mesh, [240, 235, 220, 255])  # Off-white walls
                meshes.append(wall_mesh)
        
        # 5) Create interior walls
        for interior_wall in floorplan.interior_walls:
            wall_mesh = _create_wall_mesh(
                interior_wall,
                height=wall_height
            )
            if wall_mesh is not None:
                _apply_material_color(wall_mesh, [230, 225, 210, 255])  # Slightly different color
                meshes.append(wall_mesh)
    
    # 5) Compose scene
    if not meshes:
        # Ultimate fallback
        fallback_mesh = trimesh.creation.box(extents=(1.0, 1.0, 1.0))
        meshes.append(fallback_mesh)
    
    scene = trimesh.Scene(meshes)
    
    # 6) Export to GLB
    model_id = uuid.uuid4().hex
    output_path = output_dir / f"{model_id}.glb"
    
    try:
        scene.export(output_path, file_type="glb")
    except Exception as e:
        print(f"Error exporting GLB: {e}")
        # Try exporting just the first mesh as fallback
        if meshes:
            meshes[0].export(output_path, file_type="glb")
    
    return output_path


def generate_3d_shell_advanced(
    svg_path: Path,
    output_dir: Path,
    wall_height: Optional[float] = None,
    wall_thickness: Optional[float] = None,
    include_floor: bool = True,
    include_ceiling: bool = False,
    scale_factor: float = 1.0,
    auto_scale_height: bool = True,
) -> Path:
    """
    Advanced 3D shell generation with customization options.
    
    Args:
        svg_path: Path to the input SVG file
        output_dir: Directory to save the output GLB file
        wall_height: Custom wall height in SVG units. If None and auto_scale_height=True,
                     will be estimated from footprint size.
        wall_thickness: Custom wall thickness (SVG units). Default from settings.
        include_floor: Whether to generate a floor slab
        include_ceiling: Whether to generate a ceiling slab
        scale_factor: Scale factor to apply to the geometry
        auto_scale_height: If True and wall_height is None, estimate height from footprint
    
    Returns:
        Path to the generated GLB file
    """
    output_dir.mkdir(parents=True, exist_ok=True)
    
    # Use defaults from settings if not specified
    _wall_thickness = wall_thickness or settings.DEFAULT_WALL_THICKNESS
    
    # Parse SVG
    floorplan = parse_floorplan_from_svg(svg_path, _wall_thickness)
    
    # Flip Y coordinates (SVG Y-down → 3D Y-up)
    floorplan = _flip_floorplan_y(floorplan)
    
    meshes: List[trimesh.Trimesh] = []
    
    has_geometry = (
        floorplan.outer_wall_ring is not None or
        len(floorplan.interior_walls) > 0 or
        floorplan.floor_slab is not None
    )
    
    if not has_geometry:
        fallback_mesh = trimesh.creation.box(extents=(1.0, 1.0, 1.0))
        meshes.append(fallback_mesh)
    else:
        # Determine wall height
        if wall_height is not None:
            _wall_height = wall_height
        elif auto_scale_height:
            _wall_height = _estimate_svg_scale(floorplan)
        else:
            _wall_height = settings.DEFAULT_WALL_HEIGHT
        
        floor_thickness = _wall_height * 0.05  # 5% of wall height
        
        # Floor slab
        if include_floor and floorplan.floor_slab is not None:
            floor_mesh = _create_floor_slab(floorplan.floor_slab, floor_thickness)
            if floor_mesh is not None:
                floor_mesh.apply_translation([0, 0, -floor_thickness])
                _apply_material_color(floor_mesh, [180, 180, 180, 255])
                meshes.append(floor_mesh)
        
        # Ceiling slab
        if include_ceiling and floorplan.floor_slab is not None:
            ceiling_mesh = _create_floor_slab(floorplan.floor_slab, floor_thickness)
            if ceiling_mesh is not None:
                ceiling_mesh.apply_translation([0, 0, _wall_height])
                _apply_material_color(ceiling_mesh, [200, 200, 200, 255])
                meshes.append(ceiling_mesh)
        
        # Outer walls
        if floorplan.outer_wall_ring is not None:
            wall_mesh = _create_wall_mesh(floorplan.outer_wall_ring, _wall_height)
            if wall_mesh is not None:
                _apply_material_color(wall_mesh, [240, 235, 220, 255])
                meshes.append(wall_mesh)
        
        # Interior walls
        for interior_wall in floorplan.interior_walls:
            wall_mesh = _create_wall_mesh(interior_wall, _wall_height)
            if wall_mesh is not None:
                _apply_material_color(wall_mesh, [230, 225, 210, 255])
                meshes.append(wall_mesh)
    
    # Apply scale factor if needed
    if scale_factor != 1.0:
        for mesh in meshes:
            mesh.apply_scale(scale_factor)
    
    # Compose and export
    scene = trimesh.Scene(meshes)
    model_id = uuid.uuid4().hex
    output_path = output_dir / f"{model_id}.glb"
    scene.export(output_path, file_type="glb")
    
    return output_path