import asyncio
import httpx
import os
from dotenv import load_dotenv

# Load user's actual environment variables from bot_ferm/.env
load_dotenv()

async def test_call():
    url = "https://openrouter.ai/api/v1/chat/completions"
    api_key = os.getenv("OPENROUTER_API_KEY")
    proxy_url = os.getenv("PROXY_URL")

    print(f"URL: {url}")
    print(f"API Key: {api_key[:10]}...{api_key[-10:] if api_key else 'None'}")
    print(f"Proxy URL: {proxy_url}")

    headers = {
        "Authorization": f"Bearer {api_key}",
        "HTTP-Referer": "https://github.com/user/bot_ferm",
        "X-Title": "Telegram AI Content Farm",
        "Content-Type": "application/json"
    }

    model_name = os.getenv("OPENROUTER_MODEL", "google/gemini-2.5-flash")
    print(f"Model: {model_name}")
    payload = {
        "model": model_name,
        "messages": [
            {"role": "user", "content": "Hello, write one word response: Test"}
        ]
    }

    async with httpx.AsyncClient(proxy=proxy_url, timeout=30.0) if proxy_url else httpx.AsyncClient(timeout=30.0) as client:
        try:
            print("Sending request...")
            response = await client.post(url, headers=headers, json=payload)
            print(f"Response Status: {response.status_code}")
            print("Response Headers:")
            for k, v in response.headers.items():
                print(f"  {k}: {v}")
            print("\nResponse Body:")
            print(response.text)
        except Exception as e:
            print(f"Request failed with exception: {e}")

if __name__ == "__main__":
    asyncio.run(test_call())
