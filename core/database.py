import os
import aiosqlite
import json
import logging
from core import config

logger = logging.getLogger(__name__)

async def init_db() -> None:
    """
    Initializes the database: creates the data directory,
    creates the processed_posts and settings tables, and loads initial settings.
    """
    db_dir = os.path.dirname(config.DB_PATH)
    if db_dir:
        os.makedirs(db_dir, exist_ok=True)

    async with aiosqlite.connect(config.DB_PATH) as db:
        await db.execute("PRAGMA journal_mode=WAL;")
        
        # 1. Processed posts table (for tracking RSS posts and status)
        await db.execute("""
            CREATE TABLE IF NOT EXISTS processed_posts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                link TEXT UNIQUE,
                title TEXT,
                rewritten_text TEXT,
                status TEXT,
                image_url TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
        """)
        
        # 2. Settings table (for dynamic app parameters)
        await db.execute("""
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT
            );
        """)
        await db.commit()

    # Load and sync settings from database to config
    await sync_settings_to_config()


async def sync_settings_to_config() -> None:
    """
    Loads configuration settings from the database settings table.
    If database values do not exist, seeds them from initial config/env values.
    """
    # 1. Get or seed RSS feeds
    rss_feeds = await get_setting("rss_feeds")
    if rss_feeds is None:
        await set_setting("rss_feeds", json.dumps(config.DEFAULT_RSS_FEEDS))
        config.RSS_FEEDS = config.DEFAULT_RSS_FEEDS
    else:
        try:
            config.RSS_FEEDS = json.loads(rss_feeds)
        except Exception:
            config.RSS_FEEDS = config.DEFAULT_RSS_FEEDS

    # 2. Get or seed importance threshold
    importance_threshold = await get_setting("importance_threshold")
    if importance_threshold is None:
        await set_setting("importance_threshold", str(config.DEFAULT_IMPORTANCE_THRESHOLD))
        config.IMPORTANCE_THRESHOLD = config.DEFAULT_IMPORTANCE_THRESHOLD
    else:
        config.IMPORTANCE_THRESHOLD = int(importance_threshold)

    # 3. Get or seed OpenRouter model
    openrouter_model = await get_setting("openrouter_model")
    if openrouter_model is None:
        await set_setting("openrouter_model", config.DEFAULT_OPENROUTER_MODEL)
        config.OPENROUTER_MODEL = config.DEFAULT_OPENROUTER_MODEL
    else:
        config.OPENROUTER_MODEL = openrouter_model

    # 4. Get or seed System Prompt
    system_prompt = await get_setting("system_prompt")
    if system_prompt is None:
        from services.ai_client import SYSTEM_PROMPT as default_sp
        await set_setting("system_prompt", default_sp)
        config.SYSTEM_PROMPT = default_sp
    else:
        config.SYSTEM_PROMPT = system_prompt

    # 5. Get or seed System Filter Prompt
    system_filter_prompt = await get_setting("system_filter_prompt")
    if system_filter_prompt is None:
        from services.ai_client import SYSTEM_FILTER_PROMPT as default_sfp
        await set_setting("system_filter_prompt", default_sfp)
        config.SYSTEM_FILTER_PROMPT = default_sfp
    else:
        config.SYSTEM_FILTER_PROMPT = system_filter_prompt


async def get_setting(key: str) -> str | None:
    """
    Retrieves the value of a setting by its key.
    """
    async with aiosqlite.connect(config.DB_PATH) as db:
        async with db.execute("SELECT value FROM settings WHERE key = ?", (key,)) as cursor:
            row = await cursor.fetchone()
            return row[0] if row else None


async def set_setting(key: str, value: str) -> None:
    """
    Saves or updates a setting in the database settings table.
    """
    async with aiosqlite.connect(config.DB_PATH) as db:
        await db.execute(
            "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)",
            (key, value)
        )
        await db.commit()


async def update_config_setting(key: str, value: str) -> None:
    """
    Updates both the SQLite settings table and the config module's live attributes.
    """
    await set_setting(key, value)
    if key == "rss_feeds":
        config.RSS_FEEDS = json.loads(value)
    elif key == "importance_threshold":
        config.IMPORTANCE_THRESHOLD = int(value)
    elif key == "openrouter_model":
        config.OPENROUTER_MODEL = value
    elif key == "system_prompt":
        config.SYSTEM_PROMPT = value
    elif key == "system_filter_prompt":
        config.SYSTEM_FILTER_PROMPT = value


async def is_link_processed(link: str) -> bool:
    """
    Checks if a link has already been processed and saved in the database.
    """
    async with aiosqlite.connect(config.DB_PATH) as db:
        async with db.execute("SELECT 1 FROM processed_posts WHERE link = ?", (link,)) as cursor:
            row = await cursor.fetchone()
            return row is not None


async def add_post(link: str, title: str, rewritten_text: str, status: str = "new", image_url: str = None) -> int:
    """
    Adds a new post entry to the database and returns its auto-incremented ID.
    """
    async with aiosqlite.connect(config.DB_PATH) as db:
        async with db.execute(
            "INSERT OR REPLACE INTO processed_posts (link, title, rewritten_text, status, image_url) VALUES (?, ?, ?, ?, ?)",
            (link, title, rewritten_text, status, image_url)
        ) as cursor:
            post_id = cursor.lastrowid
            await db.commit()
            return post_id


async def update_post_status(post_id: int, status: str) -> None:
    """
    Updates the status of an existing post.
    """
    async with aiosqlite.connect(config.DB_PATH) as db:
        await db.execute(
            "UPDATE processed_posts SET status = ? WHERE id = ?",
            (status, post_id)
        )
        await db.commit()


async def update_post_content(post_id: int, rewritten_text: str) -> None:
    """
    Updates the rewritten text content of an existing post.
    """
    async with aiosqlite.connect(config.DB_PATH) as db:
        await db.execute(
            "UPDATE processed_posts SET rewritten_text = ? WHERE id = ?",
            (rewritten_text, post_id)
        )
        await db.commit()


async def get_post_by_id(post_id: int) -> dict | None:
    """
    Retrieves a post from the database by its ID. Returns a dictionary or None.
    """
    async with aiosqlite.connect(config.DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute("SELECT * FROM processed_posts WHERE id = ?", (post_id,)) as cursor:
            row = await cursor.fetchone()
            return dict(row) if row else None


async def get_posts_by_status(status: str = None, search: str = None) -> list[dict]:
    """
    Retrieves posts filtered by status and/or search term, ordered by ID descending.
    """
    query = "SELECT * FROM processed_posts"
    params = []
    conditions = []
    
    if status and status.lower() != "all":
        conditions.append("status = ?")
        params.append(status.lower())
        
    if search:
        conditions.append("(title LIKE ? OR rewritten_text LIKE ?)")
        search_param = f"%{search}%"
        params.extend([search_param, search_param])
        
    if conditions:
        query += " WHERE " + " AND ".join(conditions)
        
    query += " ORDER BY id DESC"
    
    async with aiosqlite.connect(config.DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute(query, params) as cursor:
            rows = await cursor.fetchall()
            return [dict(row) for row in rows]


async def get_dashboard_stats() -> dict:
    """
    Aggregates status counts for dashboard metrics.
    """
    async with aiosqlite.connect(config.DB_PATH) as db:
        async with db.execute("SELECT status, COUNT(*) FROM processed_posts GROUP BY status") as cursor:
            rows = await cursor.fetchall()
            counts = {row[0]: row[1] for row in rows}
            
            # Calculate total from all actual statuses before padding
            counts["total"] = sum(counts.values())
            
            # Pad with zeros for expected statuses (after total is calculated)
            for status in ("new", "published", "rejected", "skipped"):
                if status not in counts:
                    counts[status] = 0
            
            return counts
