import httpx
import asyncio
import logging
from typing import Optional

logger = logging.getLogger(__name__)

GRAPH_API_BASE = "https://graph.facebook.com/v19.0"


class InstagramClient:
    def __init__(self, access_token: str):
        self.access_token = access_token

    def _headers(self):
        return {"Content-Type": "application/json"}

    async def _request(self, method: str, endpoint: str, retries: int = 3, **kwargs) -> dict:
        url = f"{GRAPH_API_BASE}/{endpoint.lstrip('/')}"
        params = kwargs.pop("params", {})
        params["access_token"] = self.access_token

        for attempt in range(retries):
            try:
                async with httpx.AsyncClient(timeout=30.0) as client:
                    response = await client.request(
                        method, url, params=params, headers=self._headers(), **kwargs
                    )
                    data = response.json()
                    logger.info(f"[Instagram API] {method} {endpoint} → {response.status_code} | {data}")

                    if response.status_code == 429:
                        wait = 2 ** attempt * 5
                        logger.warning(f"Rate limited. Retrying in {wait}s...")
                        await asyncio.sleep(wait)
                        continue

                    if "error" in data:
                        err = data["error"]
                        logger.error(f"Instagram API error: {err}")
                        if err.get("code") == 4:  # rate limit
                            wait = 2 ** attempt * 5
                            await asyncio.sleep(wait)
                            continue
                        return {"success": False, "error": err}

                    return {"success": True, "data": data}

            except httpx.RequestError as e:
                logger.error(f"Request error (attempt {attempt+1}): {e}")
                if attempt < retries - 1:
                    await asyncio.sleep(2 ** attempt)

        return {"success": False, "error": {"message": "Max retries exceeded"}}

    async def reply_to_comment(self, comment_id: str, message: str) -> dict:
        """Post a public reply to a comment."""
        logger.info(f"Replying to comment {comment_id}")
        return await self._request(
            "POST",
            f"{comment_id}/replies",
            json={"message": message}
        )

    async def send_dm(self, instagram_user_id: str, message: str) -> dict:
        """Send a private DM to an Instagram user."""
        logger.info(f"Sending DM to user {instagram_user_id}")
        payload = {
            "recipient": {"id": instagram_user_id},
            "message": {"text": message}
        }
        # DMs use the page messaging endpoint
        return await self._request(
            "POST",
            "me/messages",
            json=payload
        )

    async def get_post_details(self, post_id: str) -> dict:
        """Fetch post thumbnail URL and caption."""
        logger.info(f"Fetching post details for {post_id}")
        return await self._request(
            "GET",
            post_id,
            params={"fields": "id,caption,media_url,thumbnail_url,permalink,media_type"}
        )

    async def get_comment_user(self, comment_id: str) -> Optional[str]:
        """Get the Instagram user ID from a comment."""
        result = await self._request(
            "GET",
            comment_id,
            params={"fields": "id,text,from,username"}
        )
        if result["success"]:
            return result["data"].get("from", {}).get("id")
        return None
