import hashlib
import hmac
import logging
import os

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_db
from instagram import InstagramClient
from models import Campaign, Config, ProcessedComment

logger = logging.getLogger(__name__)
router = APIRouter()

VERIFY_TOKEN = os.getenv("WEBHOOK_VERIFY_TOKEN", "")
APP_SECRET = os.getenv("FACEBOOK_APP_SECRET", "")


def verify_signature(payload: bytes, signature_header: str) -> bool:
    if not APP_SECRET:
        logger.warning("No APP_SECRET set — skipping signature verification")
        return True
    if not signature_header or not signature_header.startswith("sha256="):
        return False
    expected = hmac.new(APP_SECRET.encode(), payload, hashlib.sha256).hexdigest()
    return hmac.compare_digest(f"sha256={expected}", signature_header)


@router.get("/webhook/instagram")
async def verify_webhook(
    hub_mode: str = Query(None, alias="hub.mode"),
    hub_token: str = Query(None, alias="hub.verify_token"),
    hub_challenge: str = Query(None, alias="hub.challenge"),
):
    if hub_mode == "subscribe" and hub_token == VERIFY_TOKEN:
        logger.info("Webhook verified successfully")
        return int(hub_challenge)
    raise HTTPException(status_code=403, detail="Verification failed")


@router.post("/webhook/instagram")
async def receive_webhook(request: Request, db: AsyncSession = Depends(get_db)):
    payload = await request.body()
    signature = request.headers.get("X-Hub-Signature-256", "")

    if not verify_signature(payload, signature):
        logger.warning("Invalid webhook signature")
        raise HTTPException(status_code=403, detail="Invalid signature")

    data = await request.json()
    logger.info(f"Webhook received: {data}")

    # Process comment events
    for entry in data.get("entry", []):
        for change in entry.get("changes", []):
            if change.get("field") == "comments":
                value = change.get("value", {})
                await process_comment_event(value, db)

    return {"status": "ok"}


async def process_comment_event(value: dict, db: AsyncSession):
    comment_id = value.get("id")
    post_id = value.get("media", {}).get("id") or value.get("post_id")
    comment_text = value.get("text", "")
    commenter_id = value.get("from", {}).get("id")

    if not comment_id or not post_id:
        logger.warning(f"Missing comment_id or post_id in event: {value}")
        return

    # Dedup check
    existing = await db.execute(
        select(ProcessedComment).where(ProcessedComment.comment_id == comment_id)
    )
    if existing.scalar_one_or_none():
        logger.info(f"Comment {comment_id} already processed — skipping")
        return

    # Find matching active campaigns for this post
    campaigns_result = await db.execute(
        select(Campaign).where(
            Campaign.post_id == post_id,
            Campaign.is_active == True  # noqa
        )
    )
    campaigns = campaigns_result.scalars().all()

    if not campaigns:
        logger.info(f"No active campaigns for post {post_id}")
        return

    # Get config for access token
    config_result = await db.execute(select(Config).limit(1))
    config = config_result.scalar_one_or_none()
    if not config or not config.access_token:
        logger.error("No Instagram credentials configured")
        return

    client = InstagramClient(config.access_token)

    for campaign in campaigns:
        keywords = [k.strip().lower() for k in campaign.keywords.split(",") if k.strip()]
        comment_lower = comment_text.lower()
        matched = any(kw in comment_lower for kw in keywords)

        if not matched:
            continue

        logger.info(f"Keyword match! Campaign={campaign.id}, comment='{comment_text}'")

        # Reply to comment
        reply_result = await client.reply_to_comment(comment_id, campaign.comment_reply)
        if not reply_result["success"]:
            logger.error(f"Failed to reply to comment: {reply_result}")

        # Send DM
        if commenter_id:
            dm_result = await client.send_dm(commenter_id, campaign.dm_message)
            if not dm_result["success"]:
                logger.error(f"Failed to send DM: {dm_result}")
        else:
            # Try to get commenter ID from the comment
            user_id = await client.get_comment_user(comment_id)
            if user_id:
                await client.send_dm(user_id, campaign.dm_message)

        # Mark as processed
        processed = ProcessedComment(comment_id=comment_id, campaign_id=campaign.id)
        db.add(processed)
        await db.commit()
        break  # Only process first matching campaign per comment
