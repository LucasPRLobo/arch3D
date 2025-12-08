from pathlib import Path
import uuid

from fastapi import FastAPI, UploadFile, File, HTTPException
from fastapi.responses import FileResponse

from app.core.config import settings
from app.ml.shell_generator.deterministic import generate_3d_shell_from_svg


app = FastAPI(
    title="arch3D Backend",
    version="0.0.1",
    description="V0.0.1 – SVG upload + dummy 3D shell generator.",
)


@app.post("/api/floorplan")
async def upload_floorplan(file: UploadFile = File(...)):
    """
    Accepts an SVG floorplan upload, saves it, calls the stub generator,
    and returns a model_id corresponding to the generated GLB.
    """

    if not file.filename.lower().endswith(".svg"):
        raise HTTPException(
            status_code=400,
            detail="Only SVG floorplan files are supported in v0.0.1.",
        )

    # Generate an ID for this floorplan/model pair
    floorplan_id = uuid.uuid4().hex
    svg_path = settings.FLOORPLAN_DIR / f"{floorplan_id}.svg"

    # Save SVG to disk
    contents = await file.read()
    svg_path.write_bytes(contents)

    # Call stubbed shell generator (ignores SVG for now)
    model_path = generate_3d_shell_from_svg(svg_path, settings.MODEL_DIR)

    # Extract model_id from filename (without extension)
    model_id = model_path.stem

    return {
        "floorplan_id": floorplan_id,
        "model_id": model_id,
    }


@app.get("/api/model/{model_id}")
async def get_model(model_id: str):
    """
    Returns the generated GLB model file corresponding to the given model_id.
    """

    model_path: Path = settings.MODEL_DIR / f"{model_id}.glb"

    if not model_path.exists():
        raise HTTPException(
            status_code=404,
            detail=f"Model with id {model_id} not found.",
        )

    # FastAPI's FileResponse will stream the GLB back to the client
    return FileResponse(
        model_path,
        media_type="model/gltf-binary",
        filename=f"{model_id}.glb",
    )


@app.get("/health")
async def health_check():
    return {"status": "ok", "version": "0.0.1"}
