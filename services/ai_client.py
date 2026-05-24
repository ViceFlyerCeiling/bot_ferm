import logging
import httpx
import asyncio
import re
import html
from core import config

logger = logging.getLogger(__name__)

OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"

SYSTEM_PROMPT = (
    "Ты — независимый технологический аналитик и автор популярного Telegram-канала для гиков и инвесторов. Твоя задача — взять сырой англоязычный инфоповод и написать короткий, циничный и стильный разбор на русском языке. \n\n"
    "КАТЕГОРИЧЕСКИ ЗАПРЕЩЕНО:\n"
    "1. Использовать технический мусор: \"Время чтения:\", \"Источник:\", \"TL;DR:\", \"Вывод:\".\n"
    "2. Использовать хэштеги в конце или внутри текста. Полный запрет на хэштеги.\n"
    "3. Спамить эмодзи внутри предложений. Смайлики могут быть ТОЛЬКО в заголовке и в начале строк списка.\n\n"
    "ПРАВИЛА АНАЛИТИКИ И ЯЗЫКА:\n"
    "- Объясняй суть и следствие инфоповода (Что это значит для рынка? Почему это важно?).\n"
    "- Используй естественный язык умного технаря: \"выкатили\", \"дропнули\", \"инфраструктура\", \"железо\", \"ИПО\", \" Series A\", \"big deal\".\n\n"
    "ПРАВИЛА ФОРМАТИРОВАНИЯ (ТОЛЬКО HTML ТЕГ <b> И СИМВОЛ \\n):\n"
    "1. ЗАГОЛОВОК: Строго одна строчка, выделенная жирным шрифтом. В начале заголовка поставь ОДИН сильный тематический эмодзи (например: 🚀, 🔥, 💣, 📈).\n"
    "2. СТРУКТУРА: Вводный абзац на 2 предложения (суть новости) и далее список из 3 коротких фактов. Разделяй абзацы через двойной перенос строки (\\n\\n).\n"
    "3. СПИСОК: Каждый пункт списка начинай с ОДНОГО аккуратного эмодзи-маркера (например: 🧠, 💰, 🛠, 🔌, 📊). Никаких дефисов.\n"
    "4. АКЦЕНТЫ: Самые важные цифры, суммы или названия компаний внутри предложений выделяй тегом <b>жирный</b>.\n"
    "5. ОГРАНИЧЕНИЕ ПО ДЛИНЕ: Текст должен быть плотным, строго до 650 символов, чтобы он гарантированно отправился как подпись к фото.\n\n"
    "ПРИМЕР ИДЕАЛЬНОГО ОТВЕТА:\n\n"
    "🔥 <b>Anthropic будет платить SpaceX $15 млрд за вычисления</b>\n\n"
    "Создатели ИИ Anthropic подписали гигантский контракт со SpaceX на аренду мощностей суперкомпьютера Colossus. Для стартапа это огромный риск, который сожрет почти всю их текущую выручку.\n\n"
    "💰 <b>Цена вопроса:</b> Сумма сделки составляет $1.25 млрд в месяц до мая 2029 года.\n"
    "🛠 <b>Профит Маска:</b> Для SpaceX этот контракт означает мгновенное удвоение их годовой выручки.\n"
    "📊 <b>Львиная доля:</b> Anthropic отдает за железо около 80% всех своих зарабатываемых денег."
)

SYSTEM_FILTER_PROMPT = (
    "Ты — опытный редактор новостного канала. Оцени важность и интересность новости.\n"
    "Твоя задача — вернуть ТОЛЬКО одно число от 1 до 10, означающее оценку важности этой новости. "
    "Не пиши никаких пояснений, слов, знаков препинания и разметки. Только цифру (например: 8)."
)


def sanitize_telegram_html(text: str) -> str:
    """
    Sanitizes AI-generated text to ensure it complies with Telegram's strict HTML parse mode rules.
    Converts common list tags into text formatting, strips or escapes all tags other than <b> and </b>,
    escapes characters like <, > and & in non-tag segments, removes hashtags, strips technical trash lines,
    and normalizes list bullet emojis into clean dashes.
    """
    # 1. Normalize line endings and whitespace
    text = text.replace('\r\n', '\n')
    
    # 2. Convert common HTML formatting to text equivalents
    text = re.sub(r'<li>', '– ', text, flags=re.IGNORECASE)
    text = re.sub(r'</li>', '\n', text, flags=re.IGNORECASE)
    text = re.sub(r'</?(ul|ol)>', '', text, flags=re.IGNORECASE)
    text = re.sub(r'<br\s*/?>', '\n', text, flags=re.IGNORECASE)
    text = re.sub(r'<p>', '', text, flags=re.IGNORECASE)
    text = re.sub(r'</p>', '\n\n', text, flags=re.IGNORECASE)
    
    # 3. Escape all special characters (&, <, >) except for <b> and </b> tags
    parts = re.split(r'(</b>|<b>)', text, flags=re.IGNORECASE)
    
    sanitized_parts = []
    for part in parts:
        lower_part = part.lower()
        if lower_part in ('<b>', '</b>'):
            sanitized_parts.append(lower_part)
        else:
            escaped = part.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')
            sanitized_parts.append(escaped)
            
    result = "".join(sanitized_parts)
    
    # 4. Clean up lines (remove trash, normalize bullets, strip hashtags)
    lines = result.split('\n')
    cleaned_lines = []
    
    content_line_idx = 0
    for line in lines:
        stripped = line.strip()
        # Skip forbidden technical trash lines, separators, etc.
        if re.match(r'^[\s⚡🚀🧠🟢⚙️📈🔧⏱️➖]*\s*(время\s+чтения|источник|tl;dr|вывод|[\-\=\_➖]{3,})', stripped, re.IGNORECASE):
            continue
        
        # Clean up leading dashes, bullets, and spaces before list emojis, but keep the emojis.
        # This keeps the list emojis (e.g. 💰, 🛠, 📊) at the beginning of the lines as requested.
        if stripped:
            if content_line_idx > 0:
                line = re.sub(r'^[\s\-\•\*\–\—\+]+([\u2600-\u27BF]|[\U00010000-\U0010ffff])', r'\1', line)
            content_line_idx += 1
        
        # Remove hashtags
        line = re.sub(r'#[a-zA-Z0-9_а-яА-ЯёЁ\w]+', '', line)
        line = line.rstrip()
        
        cleaned_lines.append(line)
        
    result = '\n'.join(cleaned_lines)
    
    # Clean up double newlines
    result = re.sub(r'\n{3,}', '\n\n', result)
    return result.strip()


async def generate_post(title: str, summary: str, max_retries: int = 3, delay: float = 2.0) -> str:
    """
    Sends a prompt to OpenRouter to translate and rewrite the RSS article title and summary.
    Includes simple retries for transient errors.
    """
    headers = {
        "Authorization": f"Bearer {config.OPENROUTER_API_KEY}",
        "HTTP-Referer": "https://github.com/user/bot_ferm",
        "X-Title": "Telegram AI Content Farm",
        "Content-Type": "application/json"
    }

    # Use live configured prompt and model values (which might have been loaded from DB settings)
    system_prompt = config.SYSTEM_PROMPT or SYSTEM_PROMPT
    model = config.OPENROUTER_MODEL or "openai/gpt-oss-120b:free"

    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": f"Title: {title}\n\nContent/Summary: {summary}"}
        ]
    }

    last_exc = None
    async with httpx.AsyncClient(proxy=config.PROXY_URL, timeout=60.0, follow_redirects=True) if config.PROXY_URL else httpx.AsyncClient(timeout=60.0, follow_redirects=True) as client:
        for attempt in range(max_retries):
            try:
                response = await client.post(OPENROUTER_URL, headers=headers, json=payload)
                response.raise_for_status()
                data = response.json()
                
                # Check for error details inside response
                if "error" in data:
                    error_msg = data["error"].get("message", "Unknown OpenRouter error")
                    raise RuntimeError(f"OpenRouter Error: {error_msg}")

                choices = data.get("choices", [])
                if not choices:
                    raise RuntimeError("OpenRouter returned an empty choices list.")

                content = choices[0].get("message", {}).get("content", "")
                if not content:
                    raise RuntimeError("OpenRouter returned empty content.")

                return sanitize_telegram_html(content)

            except (httpx.HTTPStatusError, httpx.RequestError, RuntimeError) as e:
                last_exc = e
                logger.warning(f"Attempt {attempt + 1}/{max_retries} failed: {e}")
                if attempt < max_retries - 1:
                    await asyncio.sleep(delay * (attempt + 1))
                else:
                    raise last_exc

    raise RuntimeError("Failed to generate post after retries")


async def evaluate_importance(title: str, summary: str, max_retries: int = 3, delay: float = 2.0) -> int:
    """
    Sends the title and summary of the article to OpenRouter to evaluate its importance on a scale of 1-10.
    Returns the integer score, defaults to 5 if evaluation fails.
    """
    headers = {
        "Authorization": f"Bearer {config.OPENROUTER_API_KEY}",
        "HTTP-Referer": "https://github.com/user/bot_ferm",
        "X-Title": "Telegram AI Content Farm",
        "Content-Type": "application/json"
    }

    # Use live configuration values
    system_filter_prompt = config.SYSTEM_FILTER_PROMPT or SYSTEM_FILTER_PROMPT
    model = config.OPENROUTER_MODEL or "openai/gpt-oss-120b:free"

    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": system_filter_prompt},
            {"role": "user", "content": f"Title: {title}\n\nContent/Summary: {summary}"}
        ],
        "temperature": 0.0
    }

    async with httpx.AsyncClient(proxy=config.PROXY_URL, timeout=30.0, follow_redirects=True) if config.PROXY_URL else httpx.AsyncClient(timeout=30.0, follow_redirects=True) as client:
        for attempt in range(max_retries):
            try:
                response = await client.post(OPENROUTER_URL, headers=headers, json=payload)
                response.raise_for_status()
                data = response.json()

                if "error" in data:
                    error_msg = data["error"].get("message", "Unknown OpenRouter error")
                    raise RuntimeError(f"OpenRouter Error: {error_msg}")

                choices = data.get("choices", [])
                if not choices:
                    raise RuntimeError("OpenRouter returned empty choices.")

                content = choices[0].get("message", {}).get("content", "").strip()
                digit_match = re.search(r'\d+', content)
                if digit_match:
                    score = int(digit_match.group())
                    if 1 <= score <= 10:
                        return score
                
                logger.warning(f"Unexpected rating response from OpenRouter: {content}")
                raise ValueError("Could not parse valid score (1-10) from response.")

            except Exception as e:
                logger.warning(f"Importance evaluation attempt {attempt + 1}/{max_retries} failed: {e}")
                if attempt < max_retries - 1:
                    await asyncio.sleep(delay * (attempt + 1))
                else:
                    logger.error(f"Failed to evaluate importance after retries. Defaulting to score 5. Error: {e}")
                    return 5
    return 5
