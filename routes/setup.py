import os
import secrets
import logging
from pathlib import Path

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from pydantic import BaseModel

logger = logging.getLogger(__name__)
router = APIRouter()

ENV_PATH = Path(".env")


class SetupPayload(BaseModel):
    access_token: str
    app_secret: str
    page_id: str
    instagram_account_id: str
    verify_token: str


def is_setup_complete() -> bool:
    """
    التحقق من اكتمال الإعداد:
    - ملف .env موجود
    - يحتوي على القيم الأساسية غير الفارغة
    """
    if not ENV_PATH.exists():
        return False

    required_keys = [
        "INSTAGRAM_ACCESS_TOKEN",
        "INSTAGRAM_BUSINESS_ACCOUNT_ID",
        "FACEBOOK_APP_SECRET",
        "WEBHOOK_VERIFY_TOKEN",
    ]

    env_vars = {}
    with open(ENV_PATH) as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, _, val = line.partition("=")
                env_vars[key.strip()] = val.strip()

    for key in required_keys:
        val = env_vars.get(key, "")
        if not val or val.startswith("your_") or val == "":
            return False

    return True


def write_env_file(payload: SetupPayload):
    """كتابة ملف .env بالقيم الجديدة"""

    db_url = os.getenv("DATABASE_URL", "sqlite+aiosqlite:///./app.db")

    content = f"""# InstaFlow — ملف الإعداد
# تم الإنشاء تلقائياً عبر صفحة الإعداد

INSTAGRAM_ACCESS_TOKEN={payload.access_token}
INSTAGRAM_BUSINESS_ACCOUNT_ID={payload.instagram_account_id}
FACEBOOK_APP_SECRET={payload.app_secret}
WEBHOOK_VERIFY_TOKEN={payload.verify_token}
PAGE_ID={payload.page_id}
DATABASE_URL={db_url}
"""

    with open(ENV_PATH, "w", encoding="utf-8") as f:
        f.write(content)

    logger.info(f"✅ .env saved to {ENV_PATH.absolute()}")


def reload_env():
    """إعادة تحميل متغيرات البيئة من الملف المحفوظ"""
    from dotenv import load_dotenv
    load_dotenv(override=True)


@router.post("/api/setup")
async def save_setup(payload: SetupPayload):
    """حفظ إعدادات .env وتحديث متغيرات البيئة"""
    try:
        # التحقق الأساسي
        if len(payload.access_token) < 20:
            return JSONResponse(status_code=400, content={"detail": "Access Token غير صالح"})
        if len(payload.app_secret) < 16:
            return JSONResponse(status_code=400, content={"detail": "App Secret غير صالح"})
        if not payload.page_id.isdigit():
            return JSONResponse(status_code=400, content={"detail": "Page ID يجب أن يكون أرقاماً"})
        if not payload.instagram_account_id.isdigit():
            return JSONResponse(status_code=400, content={"detail": "Instagram Account ID يجب أن يكون أرقاماً"})
        if len(payload.verify_token) < 8:
            return JSONResponse(status_code=400, content={"detail": "Verify Token قصير جداً (8 أحرف على الأقل)"})

        # كتابة الملف
        write_env_file(payload)

        # إعادة تحميل المتغيرات في نفس العملية
        reload_env()

        # تحديث الـ Config في قاعدة البيانات أيضاً
        try:
            from database import AsyncSessionLocal
            from models import Config
            from sqlalchemy import select

            async with AsyncSessionLocal() as db:
                result = await db.execute(select(Config).limit(1))
                config = result.scalar_one_or_none()
                if not config:
                    config = Config()
                    db.add(config)
                config.access_token = payload.access_token
                config.page_id = payload.page_id
                config.instagram_account_id = payload.instagram_account_id
                await db.commit()
        except Exception as db_err:
            logger.warning(f"DB config update skipped: {db_err}")

        return {"success": True, "message": "تم الحفظ بنجاح"}

    except Exception as e:
        logger.error(f"Setup save error: {e}")
        return JSONResponse(status_code=500, content={"detail": str(e)})


@router.get("/api/setup/status")
async def setup_status():
    """هل الإعداد مكتمل؟"""
    return {"configured": is_setup_complete()}
