import sys
import asyncio
import logging
import urllib.parse
import hmac
import hashlib
import json
import os
from contextlib import asynccontextmanager
from typing import List, Optional

from fastapi import FastAPI, Request, HTTPException, Depends
from fastapi.responses import HTMLResponse, FileResponse
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from pydantic import BaseModel

# Reconfigure stream encodings for Windows compatibility
if sys.platform.startswith('win'):
    try:
        sys.stdout.reconfigure(encoding='utf-8')
        sys.stderr.reconfigure(encoding='utf-8')
    except AttributeError:
        pass

from core import config, database
from services.telegram_bot import bot, dp, publish_post, send_broadcast
from services.parser import parser_loop

# Logger setup
logger = logging.getLogger(__name__)

# Authentication verification helper
def verify_telegram_init_data(init_data: str, bot_token: str) -> dict | None:
    try:
        parsed = urllib.parse.parse_qsl(init_data, keep_blank_values=True)
        params = dict(parsed)
        if "hash" not in params:
            return None
        
        received_hash = params.pop("hash")
        
        # Sort and join all parameters except hash
        sorted_params = sorted(params.items())
        data_check_string = "\n".join([f"{k}={v}" for k, v in sorted_params])
        
        # Derive secret key: HMAC_SHA256("WebAppData", bot_token)
        secret_key = hmac.new(b"WebAppData", bot_token.encode(), hashlib.sha256).digest()
        
        # Calculate signature: HMAC_SHA256(data_check_string, secret_key)
        calculated_hash = hmac.new(secret_key, data_check_string.encode(), hashlib.sha256).hexdigest()
        
        if calculated_hash != received_hash:
            return None
            
        # Parse user field
        if "user" in params:
            return json.loads(params["user"])
        return {}
    except Exception as e:
        logger.error(f"Error validating initData: {e}")
        return None

security = HTTPBearer()

async def verify_admin(credentials: Optional[HTTPAuthorizationCredentials] = Depends(security)) -> dict:
    if not credentials:
        raise HTTPException(status_code=401, detail="Missing authorization credentials")
    
    init_data = credentials.credentials
    user_info = verify_telegram_init_data(init_data, config.BOT_TOKEN)
    if not user_info:
        raise HTTPException(status_code=401, detail="Invalid Telegram WebApp signature")
    
    user_id = user_info.get("id")
    if user_id != config.ADMIN_ID:
        raise HTTPException(status_code=403, detail="Access denied: Not the administrator")
    
    return user_info


# Lifespan manager
@asynccontextmanager
async def app_lifespan(app: FastAPI):
    print("🚀 Initializing Database...")
    await database.init_db()
    
    print("🤖 Starting Telegram Bot polling...")
    print("📰 Starting RSS feed parser task...")
    
    # Create background tasks for Telegram bot polling and RSS parsing
    bot_task = asyncio.create_task(dp.start_polling(bot))
    parser_task = asyncio.create_task(parser_loop(bot))
    
    yield
    
    print("🛑 Shutting down background tasks...")
    # Cancel tasks
    bot_task.cancel()
    parser_task.cancel()
    
    # Wait for cancellation to complete
    await asyncio.gather(bot_task, parser_task, return_exceptions=True)
    
    # Close bot session
    if bot.session:
        try:
            await bot.session.close()
        except Exception:
            pass
    print("👋 All services stopped.")


app = FastAPI(lifespan=app_lifespan)

# Pydantic models for API bodies
class ContentUpdate(BaseModel):
    rewritten_text: str

class StatusUpdate(BaseModel):
    status: str

class BroadcastRequest(BaseModel):
    text: str
    image_url: Optional[str] = None

class SettingsUpdate(BaseModel):
    importance_threshold: int
    openrouter_model: str
    rss_feeds: List[str]
    system_prompt: str
    system_filter_prompt: str


# REST API endpoints
@app.get("/api/stats")
async def get_stats(user: dict = Depends(verify_admin)):
    stats = await database.get_dashboard_stats()
    return stats

@app.get("/api/posts")
async def get_posts(status: Optional[str] = None, search: Optional[str] = None, user: dict = Depends(verify_admin)):
    posts = await database.get_posts_by_status(status, search)
    return posts

@app.post("/api/posts/{postId}/content")
async def update_post_content(postId: int, body: ContentUpdate, user: dict = Depends(verify_admin)):
    await database.update_post_content(postId, body.rewritten_text)
    return {"success": True}

@app.post("/api/posts/{postId}/status")
async def update_post_status(postId: int, body: StatusUpdate, user: dict = Depends(verify_admin)):
    await database.update_post_status(postId, body.status)
    return {"success": True}

@app.post("/api/posts/{postId}/publish")
async def publish_post_endpoint(postId: int, user: dict = Depends(verify_admin)):
    success = await publish_post(bot, postId)
    if not success:
        raise HTTPException(status_code=500, detail="Failed to publish post")
    return {"success": True}

@app.post("/api/broadcast")
async def send_broadcast_endpoint(body: BroadcastRequest, user: dict = Depends(verify_admin)):
    try:
        await send_broadcast(bot, body.text, body.image_url)
        return {"success": True}
    except Exception as e:
        logger.error(f"Failed to send broadcast: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/settings")
async def get_settings(user: dict = Depends(verify_admin)):
    return {
        "importance_threshold": config.IMPORTANCE_THRESHOLD,
        "openrouter_model": config.OPENROUTER_MODEL,
        "rss_feeds": config.RSS_FEEDS,
        "system_prompt": config.SYSTEM_PROMPT,
        "system_filter_prompt": config.SYSTEM_FILTER_PROMPT
    }

@app.post("/api/settings")
async def save_settings(body: SettingsUpdate, user: dict = Depends(verify_admin)):
    try:
        await database.update_config_setting("importance_threshold", str(body.importance_threshold))
        await database.update_config_setting("openrouter_model", body.openrouter_model)
        await database.update_config_setting("rss_feeds", json.dumps(body.rss_feeds))
        await database.update_config_setting("system_prompt", body.system_prompt)
        await database.update_config_setting("system_filter_prompt", body.system_filter_prompt)
        return {"success": True}
    except Exception as e:
        logger.error(f"Failed to save settings: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))

# Static frontend serving
@app.get("/", response_class=HTMLResponse)
async def read_index():
    index_path = os.path.join("admin", "index.html")
    if not os.path.exists(index_path):
        raise HTTPException(status_code=404, detail="index.html not found")
    return FileResponse(index_path)

if __name__ == "__main__":
    import uvicorn
    # Use 127.0.0.1 port 8080 as configured in the project layout
    uvicorn.run("main:app", host="127.0.0.1", port=8080, log_level="info")
