from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.models.entities import Digest
from app.schemas.common import DigestOut

router = APIRouter()


@router.get("", response_model=list[DigestOut])
async def list_digests(db: AsyncSession = Depends(get_db)):
    r = await db.execute(select(Digest).order_by(Digest.created_at.desc()).limit(50))
    return list(r.scalars().all())


@router.get("/{digest_id}", response_model=DigestOut)
async def get_digest(digest_id: int, db: AsyncSession = Depends(get_db)):
    return await db.get(Digest, digest_id)
