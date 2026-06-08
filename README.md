# InstaFlow — Instagram Comment-to-DM Automation

A ManyChat-style tool that watches Instagram posts for keyword comments and automatically replies publicly **and** sends a private DM. Built with FastAPI + SQLite, deployable in one click.

---

## How It Works

1. Someone comments on your Instagram post with a keyword (e.g. "link", "info")
2. InstaFlow receives the webhook event from Facebook
3. It checks if the post + keyword matches an active campaign
4. It replies to the comment publicly AND sends the commenter a DM
5. The comment is logged to prevent duplicate processing

---

## Quick Start (Local)

```bash
git clone <repo>
cd instagram-automation

cp .env.example .env
# Fill in your credentials in .env

pip install -r requirements.txt
uvicorn main:app --reload --port 8000
```

Open `http://localhost:8000` → you'll see the dashboard.

---

## Environment Variables

Copy `.env.example` to `.env` and fill in:

| Variable | Description |
|---|---|
| `INSTAGRAM_ACCESS_TOKEN` | Long-lived User Access Token from Graph API Explorer |
| `INSTAGRAM_BUSINESS_ACCOUNT_ID` | Your Instagram Business Account ID |
| `FACEBOOK_APP_SECRET` | From your Facebook Developer App → Settings → Basic |
| `WEBHOOK_VERIFY_TOKEN` | Any random string you choose (used to verify webhook) |
| `DATABASE_URL` | SQLite path (default: `sqlite+aiosqlite:///./app.db`) |

---

## Instagram & Facebook Setup (Step-by-Step)

### Step 1 — Convert Instagram Account

Your Instagram account must be a **Business** or **Creator** account:

1. Open the Instagram app → Profile → Menu (☰) → Settings
2. Tap **Account** → **Switch to Professional Account**
3. Choose **Business** (recommended for API access)
4. Link it to a Facebook Page (create one if needed)

---

### Step 2 — Create a Facebook Developer App

1. Go to [developers.facebook.com](https://developers.facebook.com)
2. Click **My Apps** → **Create App**
3. Choose **Business** as the app type
4. Fill in app name and contact email
5. Once created, go to **Settings → Basic** and note your **App Secret**

---

### Step 3 — Add Instagram Graph API

1. In your Developer App, click **Add Products** (left sidebar)
2. Find **Instagram Graph API** → click **Set Up**
3. In the left sidebar you'll now see Instagram

---

### Step 4 — Request Required Permissions

Navigate to **App Review → Permissions and Features** and request:

- `instagram_manage_comments` — to read comments and post replies
- `instagram_manage_messages` — to send DMs *(requires app review — see DM note below)*
- `instagram_basic` — basic account access
- `pages_read_engagement` — read page data

> **For development/testing:** You can use these permissions without app review as long as you're testing with accounts that are listed as App Testers (Settings → Roles → Testers).

---

### Step 5 — Generate a Long-Lived User Access Token

1. Go to [Graph API Explorer](https://developers.facebook.com/tools/explorer/)
2. Select your app from the top-right dropdown
3. Click **Generate Access Token**
4. Add these permissions: `instagram_manage_comments`, `instagram_manage_messages`, `instagram_basic`, `pages_read_engagement`
5. Authorize and copy the short-lived token

**Convert to long-lived token (valid 60 days):**

```bash
curl "https://graph.facebook.com/v19.0/oauth/access_token?grant_type=fb_exchange_token&client_id=YOUR_APP_ID&client_secret=YOUR_APP_SECRET&fb_exchange_token=SHORT_LIVED_TOKEN"
```

You'll get a token valid for **60 days**. Save it in your `.env` as `INSTAGRAM_ACCESS_TOKEN`.

**How to refresh before expiry:**

Run the same exchange endpoint with your current long-lived token as the `fb_exchange_token`. Automate this with a cron job every 50 days.

---

### Step 6 — Get Your IDs

**Facebook Page ID:**
```
GET https://graph.facebook.com/v19.0/me/accounts?access_token=YOUR_TOKEN
```
Find your page in the response and copy the `id` field.

**Instagram Business Account ID:**
```
GET https://graph.facebook.com/v19.0/YOUR_PAGE_ID?fields=instagram_business_account&access_token=YOUR_TOKEN
```
Copy `instagram_business_account.id`.

Enter both in the InstaFlow dashboard Settings page.

---

### Step 7 — Get a Post ID

In Graph API Explorer:
```
GET /{instagram-business-account-id}/media?fields=id,caption,permalink
```

This lists all your posts. Copy the `id` of the post you want to track.

Alternatively, the post URL on Instagram contains the shortcode; you can convert it via:
```
GET https://graph.facebook.com/v19.0/ig/oembed?url=https://www.instagram.com/p/SHORTCODE/&access_token=TOKEN
```

---

### Step 8 — Configure the Webhook

1. In your Facebook Developer App → **Products → Webhooks**
2. Click **Add Subscription** → choose **Instagram**
3. **Callback URL:** `https://your-deployed-url.com/webhook/instagram`
4. **Verify Token:** the value you set as `WEBHOOK_VERIFY_TOKEN` in `.env`
5. Click **Verify and Save**
6. Subscribe to the `comments` field

> For local development, use [ngrok](https://ngrok.com) to expose your local server:
> ```bash
> ngrok http 8000
> # Use the https URL as your callback URL
> ```

---

## Deploying to Railway

1. Push your code to a GitHub repo
2. Go to [railway.app](https://railway.app) → New Project → Deploy from GitHub
3. Select your repo
4. Add environment variables in Railway's Variables tab
5. Railway will auto-detect the `railway.toml` and deploy

Your webhook URL will be: `https://your-app.railway.app/webhook/instagram`

---

## Deploying to Render

1. Push to GitHub
2. Go to [render.com](https://render.com) → New Web Service
3. Connect your repo — Render will detect `render.yaml`
4. Fill in environment variable values in the Render dashboard
5. Deploy

---

## API Endpoints

| Method | Path | Description |
|---|---|---|
| GET | `/health` | Health check → `{"status":"ok"}` |
| GET | `/webhook/instagram` | Webhook verification challenge |
| POST | `/webhook/instagram` | Receive Instagram events |
| GET | `/api/config` | Get saved credentials |
| POST | `/api/config` | Save credentials |
| GET | `/api/campaigns` | List all campaigns |
| POST | `/api/campaigns` | Create a campaign |
| PUT | `/api/campaigns/{id}` | Update a campaign |
| DELETE | `/api/campaigns/{id}` | Delete a campaign |
| PATCH | `/api/campaigns/{id}/toggle` | Toggle active/paused |
| GET | `/api/post-preview/{post_id}` | Fetch post thumbnail + caption |
| GET | `/api/stats` | Dashboard stats |

---

## ⚠️ Instagram DM Limitation

Instagram's Graph API has strict requirements for DMs:

**Your business can only send a DM to a user if:**
- The user has **previously sent a message** to your business account, OR
- Your app has been **approved** for the `instagram_manage_messages` permission via Facebook's formal app review process

**To apply for permission:**
1. Facebook Developer App → App Review → Permissions and Features
2. Find `instagram_manage_messages`
3. Click **Request Advanced Access**
4. Fill in the use case explanation (explain you're sending requested content to users who commented)
5. Submit for review (can take 1–5 business days)

Until approved, DMs will fail with a permissions error — comment replies will still work fine.

---

## Security Notes

- Webhook payloads are verified using `X-Hub-Signature-256` (HMAC-SHA256 of your App Secret)
- Credentials are stored server-side only — the frontend never receives the raw token after saving
- Use HTTPS in production (Railway and Render provide this automatically)
- Never commit `.env` to git — it's in `.gitignore`

---

## Architecture

```
/
├── main.py              # FastAPI app, startup, routing
├── instagram.py         # Graph API client with retry/backoff
├── models.py            # SQLAlchemy ORM models
├── database.py          # Async DB session setup
├── routes/
│   ├── webhook.py       # POST /webhook/instagram (event processing)
│   ├── dashboard.py     # Redirect / → /static/index.html
│   └── api.py           # REST API for campaigns + config
├── static/
│   └── index.html       # Single-page dashboard (vanilla JS)
├── .env.example
├── Dockerfile
├── railway.toml
├── render.yaml
└── requirements.txt
```

---

## Token Refresh Reminder

Long-lived tokens expire after **60 days**. Set a calendar reminder or cron job:

```bash
# Every 50 days, run:
curl "https://graph.facebook.com/v19.0/oauth/access_token?grant_type=fb_exchange_token&client_id=APP_ID&client_secret=APP_SECRET&fb_exchange_token=CURRENT_TOKEN"
# Then update INSTAGRAM_ACCESS_TOKEN in your deployment env vars
```
