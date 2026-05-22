from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.models.entities import Artifact
from app.schemas.common import ArtifactOut

router = APIRouter()


@router.get("/paper/{paper_id}", response_model=list[ArtifactOut])
async def list_by_paper(paper_id: int, db: AsyncSession = Depends(get_db)):
    r = await db.execute(
        select(Artifact).where(Artifact.paper_id == paper_id).order_by(Artifact.created_at.desc())
    )
    return list(r.scalars().all())


@router.get("/{artifact_id}", response_model=ArtifactOut)
async def get_artifact(artifact_id: int, db: AsyncSession = Depends(get_db)):
    a = await db.get(Artifact, artifact_id)
    if not a:
        raise HTTPException(404)
    return a


@router.get("/download/pptx/{paper_id}")
async def download_pptx(paper_id: int):
    from app.core.config import get_settings

    path = get_settings().export_dir / f"paper_{paper_id}_presentation.pptx"
    if not path.exists():
        raise HTTPException(404, "PPT 尚未生成，请先运行讲解生成流水线")
    return FileResponse(path, filename=path.name)
