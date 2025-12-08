"""
SVG Parser for Architectural Floorplans
========================================
Extracts geometry from SVG files and converts them to architectural elements:
- Outer wall rings (hollow, with thickness)
- Interior wall partitions
- Floor slab footprint

V0.0.3 - Proper wall ring generation
"""
from __future__ import annotations

from pathlib import Path
import xml.etree.ElementTree as ET
from typing import List, Tuple, Optional
from dataclasses import dataclass

from shapely.geometry import box, Polygon, LineString, MultiPolygon
from shapely.ops import unary_union
from shapely.validation import make_valid


@dataclass
class ParsedFloorplan:
    """Container for all parsed architectural elements from an SVG."""
    outer_wall_ring: Optional[Polygon]  # Hollow ring polygon for outer walls
    interior_walls: List[Polygon]        # List of interior wall polygons
    floor_slab: Optional[Polygon]        # Solid floor footprint
    raw_footprint: Optional[Polygon]     # Original outer boundary (for reference)


def _strip_namespace(tag: str) -> str:
    """Remove XML namespace from tag, e.g. '{ns}rect' -> 'rect'."""
    if "}" in tag:
        return tag.split("}", 1)[1]
    return tag


def _get_style_property(elem, property_name: str) -> Optional[str]:
    """
    Extract a property from either direct attribute or style attribute.
    Example: stroke="black" or style="stroke:black;fill:none"
    """
    # First check direct attribute
    direct_value = elem.get(property_name)
    if direct_value:
        return direct_value
    
    # Then check style attribute
    style = elem.get("style", "")
    if style:
        for part in style.split(";"):
            if ":" in part:
                key, value = part.split(":", 1)
                if key.strip().lower() == property_name.lower():
                    return value.strip()
    return None


def _parse_rect_element(elem) -> Optional[Polygon]:
    """Parse a <rect> element into a Shapely Polygon."""
    try:
        x = float(elem.get("x", "0"))
        y = float(elem.get("y", "0"))
        w = float(elem.get("width", "0"))
        h = float(elem.get("height", "0"))
        
        if w <= 0 or h <= 0:
            return None
        
        return box(x, y, x + w, y + h)
    except (ValueError, TypeError):
        return None


def _parse_line_to_wall(elem, wall_thickness: float) -> Optional[Polygon]:
    """
    Convert a <line> element into a wall polygon by buffering.
    """
    try:
        x1 = float(elem.get("x1", "0"))
        y1 = float(elem.get("y1", "0"))
        x2 = float(elem.get("x2", "0"))
        y2 = float(elem.get("y2", "0"))
        
        line = LineString([(x1, y1), (x2, y2)])
        if line.length <= 0:
            return None
        
        # Buffer the line to create a wall with thickness
        wall_poly = line.buffer(wall_thickness / 2, cap_style=2)  # cap_style=2 is flat
        
        if isinstance(wall_poly, Polygon) and wall_poly.is_valid and wall_poly.area > 0:
            return wall_poly
        return None
    except (ValueError, TypeError):
        return None


def _parse_polyline_to_wall(elem, wall_thickness: float) -> Optional[Polygon]:
    """
    Convert a <polyline> element into a wall polygon by buffering.
    """
    try:
        points_str = elem.get("points", "")
        if not points_str:
            return None
        
        coords = []
        for point in points_str.strip().split():
            if "," in point:
                x, y = point.split(",")
                coords.append((float(x), float(y)))
        
        if len(coords) < 2:
            return None
        
        line = LineString(coords)
        if line.length <= 0:
            return None
        
        wall_poly = line.buffer(wall_thickness / 2, cap_style=2)
        
        if isinstance(wall_poly, Polygon) and wall_poly.is_valid and wall_poly.area > 0:
            return wall_poly
        return None
    except (ValueError, TypeError):
        return None


def _parse_path_element(elem, wall_thickness: float) -> List[Polygon]:
    """
    Basic parsing of <path> elements. Only handles simple M/L commands.
    Returns list of wall polygons.
    """
    walls = []
    try:
        d = elem.get("d", "")
        if not d:
            return walls
        
        # Very simple path parser - handles M, L, H, V commands
        commands = []
        current = ""
        for char in d:
            if char.isalpha():
                if current.strip():
                    commands.append(current.strip())
                current = char
            else:
                current += char
        if current.strip():
            commands.append(current.strip())
        
        coords = []
        current_pos = [0.0, 0.0]
        
        for cmd in commands:
            if not cmd:
                continue
            op = cmd[0].upper()
            is_relative = cmd[0].islower()
            values = cmd[1:].replace(",", " ").split()
            
            if op == "M":
                if len(values) >= 2:
                    x, y = float(values[0]), float(values[1])
                    if is_relative:
                        current_pos = [current_pos[0] + x, current_pos[1] + y]
                    else:
                        current_pos = [x, y]
                    coords.append(tuple(current_pos))
            elif op == "L":
                if len(values) >= 2:
                    x, y = float(values[0]), float(values[1])
                    if is_relative:
                        current_pos = [current_pos[0] + x, current_pos[1] + y]
                    else:
                        current_pos = [x, y]
                    coords.append(tuple(current_pos))
            elif op == "H":
                if len(values) >= 1:
                    x = float(values[0])
                    if is_relative:
                        current_pos[0] += x
                    else:
                        current_pos[0] = x
                    coords.append(tuple(current_pos))
            elif op == "V":
                if len(values) >= 1:
                    y = float(values[0])
                    if is_relative:
                        current_pos[1] += y
                    else:
                        current_pos[1] = y
                    coords.append(tuple(current_pos))
            elif op == "Z":
                if coords:
                    coords.append(coords[0])  # Close the path
        
        if len(coords) >= 2:
            line = LineString(coords)
            if line.length > 0:
                wall_poly = line.buffer(wall_thickness / 2, cap_style=2)
                if isinstance(wall_poly, Polygon) and wall_poly.is_valid:
                    walls.append(wall_poly)
    except (ValueError, TypeError):
        pass
    
    return walls


def _create_wall_ring(footprint: Polygon, wall_thickness: float) -> Optional[Polygon]:
    """
    Create a hollow wall ring from a solid footprint polygon.
    
    The wall ring is created by subtracting an inward-buffered version
    of the footprint from the original, leaving only the wall thickness.
    """
    if not footprint.is_valid:
        footprint = make_valid(footprint)
    
    if not isinstance(footprint, Polygon) or footprint.area <= 0:
        return None
    
    # Create inner boundary by buffering inward (negative buffer)
    inner = footprint.buffer(-wall_thickness)
    
    if inner.is_empty or not inner.is_valid:
        # Wall thickness is too large for this footprint
        # Fall back to a smaller thickness
        inner = footprint.buffer(-wall_thickness / 2)
        if inner.is_empty or not inner.is_valid:
            return None
    
    # Handle case where buffer creates MultiPolygon
    if isinstance(inner, MultiPolygon):
        inner = max(inner.geoms, key=lambda g: g.area)
    
    # Subtract inner from outer to create ring
    ring = footprint.difference(inner)
    
    if isinstance(ring, MultiPolygon):
        ring = unary_union(ring.geoms)
    
    if isinstance(ring, Polygon) and ring.is_valid and ring.area > 0:
        return ring
    
    return None


def _extend_wall_to_boundary(wall_rect: Polygon, outer_footprint: Polygon, wall_thickness: float) -> Polygon:
    """
    Extend an interior wall so it connects properly with the outer walls.
    
    If a wall edge is close to the outer boundary, extend it TO the boundary
    (not past it) so it touches the inner face of the outer wall ring.
    """
    if outer_footprint is None:
        return wall_rect
    
    wall_bounds = wall_rect.bounds  # (minx, miny, maxx, maxy)
    outer_bounds = outer_footprint.bounds
    
    wall_minx, wall_miny, wall_maxx, wall_maxy = wall_bounds
    outer_minx, outer_miny, outer_maxx, outer_maxy = outer_bounds
    
    # Tolerance for "close to boundary" (within 2x wall thickness)
    tolerance = wall_thickness * 2
    
    # Inner face of outer walls (where interior walls should connect)
    inner_left = outer_minx + wall_thickness
    inner_right = outer_maxx - wall_thickness
    inner_bottom = outer_miny + wall_thickness
    inner_top = outer_maxy - wall_thickness
    
    # Start with original bounds
    new_minx = wall_minx
    new_miny = wall_miny
    new_maxx = wall_maxx
    new_maxy = wall_maxy
    
    # Extend left edge to meet inner face of left outer wall
    if abs(wall_minx - outer_minx) < tolerance or wall_minx < inner_left:
        new_minx = outer_minx  # Extend to outer boundary (will overlap with wall ring)
    
    # Extend right edge to meet inner face of right outer wall
    if abs(wall_maxx - outer_maxx) < tolerance or wall_maxx > inner_right:
        new_maxx = outer_maxx
    
    # Extend bottom edge to meet inner face of bottom outer wall
    if abs(wall_miny - outer_miny) < tolerance or wall_miny < inner_bottom:
        new_miny = outer_miny
    
    # Extend top edge to meet inner face of top outer wall
    if abs(wall_maxy - outer_maxy) < tolerance or wall_maxy > inner_top:
        new_maxy = outer_maxy
    
    # Create extended rectangle
    extended = box(new_minx, new_miny, new_maxx, new_maxy)
    
    return extended


def parse_floorplan_from_svg(svg_path: Path, wall_thickness: float) -> ParsedFloorplan:
    """
    Parse an SVG floorplan and extract architectural elements.
    
    Returns a ParsedFloorplan containing:
    - outer_wall_ring: Hollow polygon representing exterior walls
    - interior_walls: List of interior partition wall polygons
    - floor_slab: Solid polygon for the floor
    - raw_footprint: Original outer boundary
    
    Args:
        svg_path: Path to the SVG file
        wall_thickness: Thickness for walls (in SVG units)
    """
    tree = ET.parse(svg_path)
    root = tree.getroot()
    
    all_rects: List[Polygon] = []
    all_lines: List[Polygon] = []  # Lines converted to wall polygons
    
    for elem in root.iter():
        tag = _strip_namespace(elem.tag)
        
        # Parse rectangles
        if tag == "rect":
            # Check if it has stroke (indicates wall, not background)
            stroke = _get_style_property(elem, "stroke")
            fill = _get_style_property(elem, "fill")
            
            # Skip pure background rectangles (no stroke, light/white fill)
            if not stroke or stroke.lower() == "none":
                # Skip if fill is white-ish or none
                if fill:
                    fill_lower = fill.lower()
                    # Skip common background colors
                    if fill_lower in ("white", "none", "#ffffff", "#fff", "#fafafa", "#f5f5f5", "#f8f8f8", "#f8f9fa", "#fefefe"):
                        continue
                    # Also skip any very light gray (starts with #f)
                    if fill_lower.startswith("#f") and len(fill_lower) >= 4:
                        continue
                else:
                    continue  # No fill and no stroke = skip
            
            poly = _parse_rect_element(elem)
            if poly:
                all_rects.append(poly)
        
        # Parse lines
        elif tag == "line":
            stroke = _get_style_property(elem, "stroke")
            if stroke and stroke.lower() != "none":
                wall = _parse_line_to_wall(elem, wall_thickness)
                if wall:
                    all_lines.append(wall)
        
        # Parse polylines
        elif tag == "polyline":
            stroke = _get_style_property(elem, "stroke")
            if stroke and stroke.lower() != "none":
                wall = _parse_polyline_to_wall(elem, wall_thickness)
                if wall:
                    all_lines.append(wall)
        
        # Parse paths (basic support)
        elif tag == "path":
            stroke = _get_style_property(elem, "stroke")
            if stroke and stroke.lower() != "none":
                walls = _parse_path_element(elem, wall_thickness)
                all_lines.extend(walls)
    
    # If no geometry found, return empty result
    if not all_rects and not all_lines:
        return ParsedFloorplan(
            outer_wall_ring=None,
            interior_walls=[],
            floor_slab=None,
            raw_footprint=None
        )
    
    # Identify the outer footprint (largest rectangle)
    outer_footprint = None
    interior_rects = []
    
    if all_rects:
        all_rects.sort(key=lambda p: p.area, reverse=True)
        outer_footprint = all_rects[0]
        interior_rects = all_rects[1:]  # Remaining are potential interior walls
    
    # Create the outer wall ring (hollow walls)
    outer_wall_ring = None
    if outer_footprint:
        outer_wall_ring = _create_wall_ring(outer_footprint, wall_thickness)
    
    # Process interior walls
    interior_walls: List[Polygon] = []
    
    # Add interior rectangles as walls
    for rect in interior_rects:
        if outer_footprint and rect.area > outer_footprint.area * 0.5:
            # This is probably not an interior wall, skip it
            continue
        
        # Get rectangle dimensions
        bounds = rect.bounds  # (minx, miny, maxx, maxy)
        rect_width = bounds[2] - bounds[0]
        rect_height = bounds[3] - bounds[1]
        min_dim = min(rect_width, rect_height)
        max_dim = max(rect_width, rect_height)
        
        # Check if this is a thin partition wall (aspect ratio > 3:1 or thin dimension)
        is_partition_wall = (
            min_dim < wall_thickness * 3 or  # Thinner than 3x wall thickness
            (max_dim / min_dim > 3 if min_dim > 0 else True)  # Elongated shape
        )
        
        if is_partition_wall:
            # Extend partition walls to connect with outer walls
            extended_rect = _extend_wall_to_boundary(rect, outer_footprint, wall_thickness)
            interior_walls.append(extended_rect)
        else:
            # For larger, square-ish rectangles, try to create a hollow ring (room outline)
            ring = _create_wall_ring(rect, wall_thickness)
            if ring:
                interior_walls.append(ring)
            else:
                # Fallback: keep as solid if hollowing fails
                interior_walls.append(rect)
    
    # Add line-based walls (also extended to boundary)
    for line_wall in all_lines:
        if outer_footprint:
            extended_line_wall = _extend_wall_to_boundary(line_wall, outer_footprint, wall_thickness)
            interior_walls.append(extended_line_wall)
        else:
            interior_walls.append(line_wall)
    
    # Create floor slab (solid footprint)
    floor_slab = outer_footprint
    
    return ParsedFloorplan(
        outer_wall_ring=outer_wall_ring,
        interior_walls=interior_walls,
        floor_slab=floor_slab,
        raw_footprint=outer_footprint
    )


# Backward compatibility function
def parse_walls_from_svg(svg_path: Path, default_wall_thickness: float) -> List[Polygon]:
    """
    Legacy function for backward compatibility.
    Returns list of wall polygons (now properly hollowed).
    """
    result = parse_floorplan_from_svg(svg_path, default_wall_thickness)
    
    polygons = []
    if result.outer_wall_ring:
        polygons.append(result.outer_wall_ring)
    polygons.extend(result.interior_walls)
    
    return polygons