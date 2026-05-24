#!/bin/bash
# deploy.sh — Скрипт для развёртывания/обновления бот-фермы
# Использование: bash deploy.sh

set -e

echo "============================================"
echo "  🚀 Деплой бот-фермы"
echo "============================================"

# 1. Остановить всё
echo ""
echo "📦 Останавливаю контейнеры..."
docker compose down 2>/dev/null || true

# 2. Пересобрать образ с нуля (без кеша!)
echo ""
echo "🔨 Собираю Docker-образ БЕЗ кеша..."
docker compose build --no-cache

# 3. Запустить контейнеры
echo ""
echo "🚀 Запускаю контейнеры..."
docker compose up -d

# 4. Подождать пока cloudflared получит URL
echo ""
echo "⏳ Жду 15 секунд пока cloudflared создаст туннель..."
sleep 15

# 5. Показать URL туннеля
echo ""
echo "============================================"
echo "  🌐 URL туннеля:"
echo "============================================"
TUNNEL_URL=$(docker compose logs cloudflare_tunnel 2>/dev/null | grep -oP 'https://[a-z0-9-]+\.trycloudflare\.com' | head -1)

if [ -z "$TUNNEL_URL" ]; then
    echo "❌ Не удалось получить URL. Проверьте логи:"
    echo "   docker compose logs cloudflare_tunnel"
else
    echo "  $TUNNEL_URL"
    echo ""
    
    # 6. Проверить текущий WEBAPP_URL в .env
    CURRENT_URL=$(grep -E '^WEBAPP_URL=' .env 2>/dev/null | cut -d'=' -f2-)
    
    if [ "$CURRENT_URL" = "$TUNNEL_URL" ]; then
        echo "✅ WEBAPP_URL уже совпадает — перезапуск не нужен."
    else
        echo "📝 Обновляю WEBAPP_URL в .env..."
        # Заменить или добавить WEBAPP_URL
        if grep -q '^WEBAPP_URL=' .env 2>/dev/null; then
            sed -i "s|^WEBAPP_URL=.*|WEBAPP_URL=$TUNNEL_URL|" .env
        else
            echo "WEBAPP_URL=$TUNNEL_URL" >> .env
        fi
        
        echo "🔄 Пересоздаю app-контейнер с новым WEBAPP_URL..."
        docker compose up -d
        
        echo "✅ WEBAPP_URL обновлён: $TUNNEL_URL"
    fi
fi

# 7. Показать статус
echo ""
echo "============================================"
echo "  📊 Статус контейнеров:"
echo "============================================"
docker compose ps

# 8. Показать логи приложения (последние строки)
echo ""
echo "============================================"
echo "  📋 Логи приложения (последние 25 строк):"
echo "============================================"
sleep 3
docker compose logs app --tail 25

echo ""
echo "============================================"
echo "  ✅ Деплой завершён!"
echo "  📱 Напишите /admin боту в Telegram"
echo "============================================"
