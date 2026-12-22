"""What Miko has learned so far, in numbers a person can check."""
from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.session import get_db
from app.learning.service import summary

router = APIRouter(prefix="/learning", tags=["Learning"])


@router.get("")
async def learning(db: AsyncSession = Depends(get_db)) -> dict:
    return await summary(db)
