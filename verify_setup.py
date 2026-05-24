import os
# Inject mock environment variables so config does not raise validation errors
os.environ["BOT_TOKEN"] = "123456:ABC-DEF1234ghIkl-zyx"
os.environ["ADMIN_ID"] = "123456789"
os.environ["CHANNEL_ID"] = "-100123456789"
os.environ["OPENROUTER_API_KEY"] = "sk-or-v1-mock-key"

import asyncio
import feedparser
from core import database
from core import config

MOCK_RSS_XML = """<?xml version="1.0" encoding="utf-8"?>
<rss version="2.0">
  <channel>
    <title>Mock Tech Feed</title>
    <link>http://example.com</link>
    <description>A test feed</description>
    <item>
      <title>Test Article: Gemini 2.5 Flash released</title>
      <link>http://example.com/gemini-2-5-flash</link>
      <description>Google has released the new Gemini 2.5 Flash model with high speed and low latency.</description>
    </item>
  </channel>
</rss>
"""

async def test_database() -> None:
    print("Testing database module...")
    
    # Save original DB path
    orig_db_path = config.DB_PATH
    config.DB_PATH = "data/test_database.db"

    # Clean old test DB if it exists
    if os.path.exists(config.DB_PATH):
        try:
            os.remove(config.DB_PATH)
        except Exception:
            pass

    try:
        await database.init_db()
        print("Database initialized.")

        # Test link checking on empty DB
        link = "http://example.com/gemini-2-5-flash"
        processed = await database.is_link_processed(link)
        assert not processed, "Link should not be processed yet"
        print("Unprocessed link status verified.")

        # Test inserting post with image_url
        post_id = await database.add_post(
            link=link,
            title="Test Article: Gemini 2.5 Flash released",
            rewritten_text="<b>Рерайт:</b> Google выпустила Gemini 2.5 Flash!",
            status="new",
            image_url="http://example.com/image.jpg"
        )
        print(f"Post successfully added with ID: {post_id}")
        assert post_id > 0, "Post ID should be greater than 0"

        # Test link checking on populated DB
        processed = await database.is_link_processed(link)
        assert processed, "Link should now show as processed"
        print("Processed link status verified.")

        # Test updating post status
        await database.update_post_status(post_id, "published")
        post = await database.get_post_by_id(post_id)
        assert post is not None, "Post should be retrievable"
        assert post["status"] == "published", f"Expected status 'published', got: {post['status']}"
        assert post["rewritten_text"] == "<b>Рерайт:</b> Google выпустила Gemini 2.5 Flash!", "Rewritten text mismatch"
        assert post["image_url"] == "http://example.com/image.jpg", f"Expected image_url 'http://example.com/image.jpg', got: {post['image_url']}"
        print("Post status, contents, and image URL verified.")
        print("Post status updates and contents verified.")

    finally:
        # Clean up test database file
        if os.path.exists(config.DB_PATH):
            try:
                os.remove(config.DB_PATH)
            except Exception:
                pass
        # Restore original path
        config.DB_PATH = orig_db_path

def test_feedparser() -> None:
    print("Testing feedparser on string XML data...")
    feed = feedparser.parse(MOCK_RSS_XML)
    assert len(feed.entries) == 1, f"Expected 1 entry, got {len(feed.entries)}"
    entry = feed.entries[0]
    assert entry.title == "Test Article: Gemini 2.5 Flash released", f"Expected title mismatch, got: {entry.title}"
    assert entry.link == "http://example.com/gemini-2-5-flash", f"Expected link mismatch, got: {entry.link}"
    print("Feedparser verified successfully.")

async def main() -> None:
    try:
        test_feedparser()
        await test_database()
        print("\n[SUCCESS] ALL TESTS PASSED SUCCESSFULLY!")
    except AssertionError as e:
        print(f"\n[FAIL] Assertion failed: {e}")
    except Exception as e:
        print(f"\n[ERROR] Verification encountered an error: {e}")

if __name__ == "__main__":
    asyncio.run(main())
