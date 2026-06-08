import logging
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_db
from instagram import InstagramClient
from models import Campaign, Config, ProcessedComment

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api")


# ── Schemas ────────────────────────────────────────────────────────────────────

class ConfigUpdate(BaseModel):
    access_token: str
    page_id: str
    instagram_account_id: str


class CampaignCreate(BaseModel):
    name: Optional[str] = ""
    post_id: str
    keywords: str
    comment_reply: str
    dm_message: str
    is_active: bool = True


class CampaignUpdate(BaseModel):
    name: Optional[str] = None
    post_id: Optional[str] = None
    keywords: Optional[str] = None
    comment_reply: Optional[str] = None
    dm_message: Optional[str] = None
    is_active: Optional[bool] = None


# ── Config ─────────────────────────────────────────────────────────────────────

@router.get("/config")
async def get_config(db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Config).limit(1))
    config = result.scalar_one_or_none()
    if not config:
        return {"access_token": "", "page_id": "", "instagram_account_id": ""}
    return {
        "access_token": config.access_token or "",
        "page_id": config.page_id or "",
        "instagram_account_id": config.instagram_account_id or "",
    }


@router.post("/config")
async def save_config(data: ConfigUpdate, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Config).limit(1))
    config = result.scalar_one_or_none()
    if not config:
        config = Config()
        db.add(config)
    config.access_token = data.access_token
    config.page_id = data.page_id
    config.instagram_account_id = data.instagram_account_id
    await db.commit()
    return {"success": True}


# ── Post Preview ───────────────────────────────────────────────────────────────

@router.get("/post-preview/{post_id}")
async def post_preview(post_id: str, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Config).limit(1))
    config = result.scalar_one_or_none()
    if not config or not config.access_token:
        raise HTTPException(status_code=400, detail="Instagram credentials not configured")

    client = InstagramClient(config.access_token)
    result = await client.get_post_details(post_id)
    if not result["success"]:
        raise HTTPException(status_code=400, detail=result.get("error", {}).get("message", "Failed to fetch post"))

    d = result["data"]
    return {
        "id": d.get("id"),
        "caption": d.get("caption", ""),
        "media_url": d.get("media_url") or d.get("thumbnail_url", ""),
        "permalink": d.get("permalink", ""),
        "media_type": d.get("media_type", ""),
    }


# ── Campaigns ──────────────────────────────────────────────────────────────────

@router.get("/campaigns")
async def list_campaigns(db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Campaign).order_by(Campaign.created_at.desc()))
    campaigns = result.scalars().all()
    return [
        {
            "id": c.id,
            "name": c.name,
            "post_id": c.post_id,
            "post_thumbnail_url": c.post_thumbnail_url,
            "post_caption": c.post_caption,
            "keywords": c.keywords,
            "comment_reply": c.comment_reply,
            "dm_message": c.dm_message,
            "is_active": c.is_active,
            "created_at": c.created_at.isoformat() if c.created_at else None,
        }
        for c in campaigns
    ]


@router.post("/campaigns")
async def create_campaign(data: CampaignCreate, db: AsyncSession = Depends(get_db)):
    campaign = Campaign(
        name=data.name or f"Campaign for {data.post_id}",
        post_id=data.post_id,
        keywords=data.keywords,
        comment_reply=data.comment_reply,
        dm_message=data.dm_message,
        is_active=data.is_active,
    )
    # Try to fetch post details
    result = await db.execute(select(Config).limit(1))
    config = result.scalar_one_or_none()
    if config and config.access_token:
        client = InstagramClient(config.access_token)
        post_result = await client.get_post_details(data.post_id)
        if post_result["success"]:
            d = post_result["data"]
            campaign.post_thumbnail_url = d.get("media_url") or d.get("thumbnail_url")
            campaign.post_caption = d.get("caption", "")[:500]

    db.add(campaign)
    await db.commit()
    await db.refresh(campaign)
    return {"success": True, "id": campaign.id}


@router.put("/campaigns/{campaign_id}")
async def update_campaign(campaign_id: int, data: CampaignUpdate, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Campaign).where(Campaign.id == campaign_id))
    campaign = result.scalar_one_or_none()
    if not campaign:
        raise HTTPException(status_code=404, detail="Campaign not found")

    if data.name is not None:
        campaign.name = data.name
    if data.post_id is not None:
        campaign.post_id = data.post_id
    if data.keywords is not None:
        campaign.keywords = data.keywords
    if data.comment_reply is not None:
        campaign.comment_reply = data.comment_reply
    if data.dm_message is not None:
        campaign.dm_message = data.dm_message
    if data.is_active is not None:
        campaign.is_active = data.is_active

    await db.commit()
    return {"success": True}


@router.delete("/campaigns/{campaign_id}")
async def delete_campaign(campaign_id: int, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Campaign).where(Campaign.id == campaign_id))
    campaign = result.scalar_one_or_none()
    if not campaign:
        raise HTTPException(status_code=404, detail="Campaign not found")
    await db.delete(campaign)
    await db.commit()
    return {"success": True}


@router.patch("/campaigns/{campaign_id}/toggle")
async def toggle_campaign(campaign_id: int, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Campaign).where(Campaign.id == campaign_id))
    campaign = result.scalar_one_or_none()
    if not campaign:
        raise HTTPException(status_code=404, detail="Campaign not found")
    campaign.is_active = not campaign.is_active
    await db.commit()
    return {"success": True, "is_active": campaign.is_active}


# ── Stats ──────────────────────────────────────────────────────────────────────

@router.get("/stats")
async def get_stats(db: AsyncSession = Depends(get_db)):
    from sqlalchemy import func
    campaigns_count = await db.execute(select(func.count(Campaign.id)))
    active_count = await db.execute(select(func.count(Campaign.id)).where(Campaign.is_active == True))  # noqa
    processed_count = await db.execute(select(func.count(ProcessedComment.id)))
    return {
        "total_campaigns": campaigns_count.scalar(),
        "active_campaigns": active_count.scalar(),
        "processed_comments": processed_count.scalar(),
    }
