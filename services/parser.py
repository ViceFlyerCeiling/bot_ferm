import logging
import asyncio
import httpx
import feedparser
import re
import html
from urllib.parse import urljoin
from core import config, database
from services import ai_client
from aiogram import Bot
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton

logger = logging.getLogger(__name__)

async def extract_image_url(entry, client: httpx.AsyncClient) -> str | None:
    """
    Tries to extract an image URL from the feed entry, or scrapes it from the article link.
    """
    article_link = entry.get("link")
    
    # 1. Try media_content list (standard RSS field)
    media_content = entry.get("media_content")
    if media_content and isinstance(media_content, list):
        for media in media_content:
            url = media.get("url")
            if url:
                return urljoin(article_link, url) if article_link else url

    # 2. Try links with image type or rel=enclosure
    links = entry.get("links", [])
    for link_dict in links:
        rel = link_dict.get("rel")
        typ = link_dict.get("type", "")
        if rel == "enclosure" or "image" in typ:
            href = link_dict.get("href")
            if href:
                return urljoin(article_link, href) if article_link else href

    # 3. Try to search in description/summary for an <img> tag
    summary = entry.get("summary", "")
    description = entry.get("description", "")
    for text in (summary, description):
        if text:
            match = re.search(r'<img[^>]+src=["\']([^"\']+)["\']', text, re.IGNORECASE)
            if match:
                img_url = match.group(1)
                return urljoin(article_link, img_url) if article_link else img_url

    # 4. Fallback: Scrape the article page for og:image or twitter:image
    if article_link:
        try:
            logger.info(f"Scraping article page for image: {article_link}")
            response = await client.get(article_link, timeout=10.0)
            if response.status_code == 200:
                html_text = response.text
                # Try property="og:image" content="..."
                match = re.search(r'<meta\s+[^>]*property=["\']og:image["\']\s+[^>]*content=["\']([^"\']+)["\']', html_text, re.IGNORECASE)
                if match:
                    return urljoin(article_link, match.group(1))
                # Try content="..." property="og:image"
                match = re.search(r'<meta\s+[^>]*content=["\']([^"\']+)["\']\s+[^>]*property=["\']og:image["\']', html_text, re.IGNORECASE)
                if match:
                    return urljoin(article_link, match.group(1))
                # Try name="twitter:image" content="..."
                match = re.search(r'<meta\s+[^>]*name=["\']twitter:image["\']\s+[^>]*content=["\']([^"\']+)["\']', html_text, re.IGNORECASE)
                if match:
                    return urljoin(article_link, match.group(1))
        except Exception as e:
            logger.warning(f"Failed to scrape article page {article_link} for image: {e}")

    return None

async def check_feeds(bot: Bot) -> None:
    """
    Fetches XML content of all configured RSS feeds asynchronously,
    parses them, evaluates relevance, extracts images, and forwards new entries to the pipeline.
    """
    async with httpx.AsyncClient(proxy=config.PROXY_URL, timeout=30.0, follow_redirects=True) if config.PROXY_URL else httpx.AsyncClient(timeout=30.0, follow_redirects=True) as client:
        # Load RSS feeds from configuration (loaded dynamically from database/env)
        feeds_to_check = config.RSS_FEEDS
        
        for feed_url in feeds_to_check:
            try:
                logger.info(f"Fetching RSS feed: {feed_url}")
                response = await client.get(feed_url)
                response.raise_for_status()
                
                feed = feedparser.parse(response.text)
                
                if not feed.entries:
                    logger.info(f"No entries found in feed: {feed_url}")
                    continue
 
                for entry in feed.entries:
                    link = entry.get("link")
                    if not link:
                        continue
 
                    # Skip already processed posts
                    if await database.is_link_processed(link):
                        continue
 
                    title = entry.get("title", "No Title")
                    summary = entry.get("summary", entry.get("description", ""))
                    
                    logger.info(f"Found new entry: {title} ({link})")
                    
                    # 1. AI Importance Evaluation
                    try:
                        score = await ai_client.evaluate_importance(title, summary)
                        logger.info(f"Importance rating for '{title}': {score}/10")
                        if score < config.IMPORTANCE_THRESHOLD:
                            logger.info(f"Skipping entry (score {score}/10 below threshold {config.IMPORTANCE_THRESHOLD}): {title}")
                            # Mark as skipped to avoid re-evaluating it
                            await database.add_post(link, title, "", "skipped")
                            continue
                    except Exception as eval_err:
                        logger.error(f"Error checking importance for '{title}': {eval_err}. Proceeding anyway.")

                    # 2. Extract image (if available)
                    image_url = await extract_image_url(entry, client)
                    if image_url:
                        logger.info(f"Extracted image URL: {image_url}")
                    
                    # 3. Generate Rewritten Post
                    try:
                        rewritten_text = await ai_client.generate_post(title, summary)
                        
                        # Save in DB as 'new' status
                        post_id = await database.add_post(link, title, rewritten_text, "new", image_url)
                        
                        # Build moderation Inline keyboard
                        keyboard = InlineKeyboardMarkup(inline_keyboard=[
                            [
                                InlineKeyboardButton(text="🟢 Опубликовать", callback_data=f"approve:{post_id}"),
                                InlineKeyboardButton(text="🔴 Удалить", callback_data=f"reject:{post_id}")
                            ]
                        ])
                        
                        # Prepare Telegram post structure
                        escaped_title = html.escape(title)
                        escaped_link = html.escape(link)
                        draft_message = (
                            f"<b>Draft Post (ID: {post_id}):</b>\n\n"
                            f"{rewritten_text}\n\n"
                            f"<i>Source: <a href='{escaped_link}'>{escaped_title}</a></i>"
                        )
                        
                        # Send draft to Administrator
                        if image_url:
                            if len(draft_message) <= 1024:
                                try:
                                    await bot.send_photo(
                                        chat_id=config.ADMIN_ID,
                                        photo=image_url,
                                        caption=draft_message,
                                        reply_markup=keyboard,
                                        parse_mode="HTML"
                                    )
                                    logger.info(f"Sent draft {post_id} with photo to admin.")
                                except Exception as photo_err:
                                    logger.error(f"Failed to send photo for draft {post_id} (falling back to text with preview): {photo_err}")
                                    text_with_preview = f'<a href="{image_url}">&#8203;</a>{draft_message}'
                                    await bot.send_message(
                                        chat_id=config.ADMIN_ID,
                                        text=text_with_preview,
                                        reply_markup=keyboard,
                                        parse_mode="HTML"
                                    )
                                    logger.info(f"Sent draft {post_id} as text fallback with preview to admin.")
                            else:
                                logger.info(f"Draft {post_id} message is too long ({len(draft_message)} chars) for photo caption. Sending as text with preview.")
                                text_with_preview = f'<a href="{image_url}">&#8203;</a>{draft_message}'
                                await bot.send_message(
                                    chat_id=config.ADMIN_ID,
                                    text=text_with_preview,
                                    reply_markup=keyboard,
                                    parse_mode="HTML"
                                )
                                logger.info(f"Sent draft {post_id} as text with preview to admin.")
                        else:
                            await bot.send_message(
                                chat_id=config.ADMIN_ID,
                                text=draft_message,
                                reply_markup=keyboard,
                                parse_mode="HTML"
                            )
                            logger.info(f"Sent draft {post_id} as text to admin.")
 
                    except Exception as e:
                        logger.error(f"Error processing RSS entry '{title}' from {feed_url}: {e}", exc_info=True)
 
            except Exception as e:
                logger.error(f"Failed to fetch or parse feed {feed_url}: {e}", exc_info=True)
 
async def parser_loop(bot: Bot) -> None:
    """
    Background loop that runs periodically to fetch and process RSS feeds.
    """
    logger.info("Starting background RSS parser loop.")
    while True:
        try:
            await check_feeds(bot)
        except Exception as e:
            logger.error(f"Unexpected error in parser loop iteration: {e}", exc_info=True)
        
        interval_seconds = config.PARSE_INTERVAL_MINUTES * 60
        logger.info(f"RSS parser sleeping for {config.PARSE_INTERVAL_MINUTES} minutes.")
        await asyncio.sleep(interval_seconds)
