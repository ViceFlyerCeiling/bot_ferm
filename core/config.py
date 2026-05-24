import os
from dotenv import load_dotenv

# Load variables from .env file
load_dotenv()

# Required Telegram configuration
BOT_TOKEN = os.getenv("BOT_TOKEN")
if not BOT_TOKEN:
    raise ValueError("BOT_TOKEN is not set in environment variables.")

ADMIN_ID_RAW = os.getenv("ADMIN_ID")
if not ADMIN_ID_RAW:
    raise ValueError("ADMIN_ID is not set in environment variables.")
try:
    ADMIN_ID = int(ADMIN_ID_RAW)
except ValueError:
    raise ValueError(f"ADMIN_ID must be an integer, got: {ADMIN_ID_RAW}")

CHANNEL_ID_RAW = os.getenv("CHANNEL_ID")
if not CHANNEL_ID_RAW:
    raise ValueError("CHANNEL_ID is not set in environment variables.")

# Channel ID can be an integer (e.g., -100123456789) or string username (e.g., @mychannel)
try:
    if CHANNEL_ID_RAW.startswith("-") or CHANNEL_ID_RAW.isdigit():
        CHANNEL_ID = int(CHANNEL_ID_RAW)
    else:
        CHANNEL_ID = CHANNEL_ID_RAW
except ValueError:
    CHANNEL_ID = CHANNEL_ID_RAW

# Required OpenRouter Configuration
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY")
if not OPENROUTER_API_KEY:
    raise ValueError("OPENROUTER_API_KEY is not set in environment variables.")

# Admin Panel credentials & configurations (defaults to admin/admin)
ADMIN_USERNAME = os.getenv("ADMIN_USERNAME", "admin")
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "admin")

# Database configuration
DB_PATH = os.getenv("DB_PATH", "data/database.db")

# Optional Proxy configuration (e.g., socks5://username:password@ip:port)
PROXY_URL = os.getenv("PROXY_URL")

# Telegram Mini App URL (HTTPS required by Telegram)
WEBAPP_URL = os.getenv("WEBAPP_URL")

# Dynamic settings defaults (fallbacks during DB seeding)
DEFAULT_IMPORTANCE_THRESHOLD = int(os.getenv("IMPORTANCE_THRESHOLD", "1"))
DEFAULT_OPENROUTER_MODEL = os.getenv("OPENROUTER_MODEL", "openai/gpt-oss-120b:free")
PARSE_INTERVAL_MINUTES = int(os.getenv("PARSE_INTERVAL_MINUTES", "3"))

DEFAULT_RSS_FEEDS = [
    "https://techcrunch.com/feed/",
    "https://www.theverge.com/rss/index.xml",
    "http://feeds.bbci.co.uk/news/world/rss.xml",
    "https://www.wired.com/feed/rss",
    "https://rss.nytimes.com/services/xml/rss/nyt/Technology.xml",
    "https://rss.nytimes.com/services/xml/rss/nyt/Business.xml"
]

# Set up raw RSS feeds from env or use defaults
RSS_FEEDS_RAW = os.getenv("RSS_FEEDS")
if RSS_FEEDS_RAW:
    config_rss_feeds = [feed.strip() for feed in RSS_FEEDS_RAW.split(",") if feed.strip()]
else:
    config_rss_feeds = DEFAULT_RSS_FEEDS

# Live dynamic configurations (loaded and synced from SQLite on startup)
RSS_FEEDS = config_rss_feeds
IMPORTANCE_THRESHOLD = DEFAULT_IMPORTANCE_THRESHOLD
OPENROUTER_MODEL = DEFAULT_OPENROUTER_MODEL
SYSTEM_PROMPT = ""
SYSTEM_FILTER_PROMPT = ""
