from pathlib import Path
import uuid

import numpy as np
import trimesh


def generate_3d_shell_from_svg(svg_path: Path, output_dir: Path) -> Path:
    """
    V0.0.1 stub:
    - Ignores the SVG content.
    - Generates a simple box mesh as a placeholder "building shell".
    - Saves it as a GLB in output_dir and returns the path.
    """

    output_dir.mkdir(parents=True, exist_ok=True)

    # Create a simple box (1 x 1 x 1) as a placeholder.
    # Later this will be replaced by: parse SVG -> walls -> extrusion.
    box_size = (1.0, 1.0, 1.0)
    box_transform = np.eye(4)
    mesh = trimesh.creation.box(extents=box_size, transform=box_transform)

    # Wrap in a scene (nice for future multi-mesh models)
    scene = trimesh.Scene(mesh)

    model_id = uuid.uuid4().hex
    output_path = output_dir / f"{model_id}.glb"

    # Export scene to GLB
    scene.export(output_path, file_type="glb")

    return output_path
