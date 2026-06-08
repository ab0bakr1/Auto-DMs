import logging
import os

from dotenv import load_dotenv
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles

from database import init_db
from routes import api, dashboard, webhook
from routes.setup import router as setup_router, is_setup_complete

load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)

app = FastAPI(
    title="InstaFlow",
    description="Instagram Comment → DM Automation",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
async def startup():
    await init_db()
    if is_setup_complete():
        logger.info("✅ Setup complete — starting normally")
    else:
        logger.info("⚙️  First run detected — redirecting to setup wizard")


# ── مسارات الصفحات الرئيسية مع منطق الكشف ──────────────────────────────────

@app.get("/")
async def root():
    if not is_setup_complete():
        return RedirectResponse(url="/setup")
    return RedirectResponse(url="/dashboard")


@app.get("/setup")
async def setup_page():
    return RedirectResponse(url="/static/setup.html")


@app.get("/dashboard")
async def dashboard_page():
    # إذا لم يكتمل الإعداد، أعد توجيهه لصفحة الإعداد
    if not is_setup_complete():
        return RedirectResponse(url="/setup")
    return RedirectResponse(url="/static/index.html")


# ── تسجيل الراوترات ──────────────────────────────────────────────────────────

app.include_router(setup_router)
app.include_router(webhook.router)
app.include_router(api.router)

app.mount("/static", StaticFiles(directory="static"), name="static")


@app.get("/health")
async def health():
    return {
        "status": "ok",
        "configured": is_setup_complete(),
    }
