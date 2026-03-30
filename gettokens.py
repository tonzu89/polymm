import requests
import json
import sys

def get_tokens_from_slug(slug):
    print(f"🔍 Ищем токены для слага: '{slug}'...\n")
    url = f"https://gamma-api.polymarket.com/events?slug={slug}"
    
    try:
        # Добавляем заголовки (Headers), чтобы Polymarket думал, что мы реальный браузер, а не бот
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "Accept": "application/json"
        }
        
        response = requests.get(url, headers=headers)
        
        # Если страница вообще не найдена или заблокирована
        if response.status_code != 200:
            print(f"❌ Ошибка сервера Polymarket. Код: {response.status_code}")
            print(f"Ответ сервера: {response.text}")
            return

        data = response.json()
        
        # Защита: если API вернул ошибку в виде словаря (например, {"message": "Forbidden"})
        if isinstance(data, dict):
            print(f"❌ API вернул ошибку:\n{data}")
            return
            
        # Защита: если вернулся пустой список
        if not data or len(data) == 0:
            print("❌ Событие не найдено. Проверьте правильность слага.")
            return

        # Теперь мы точно знаем, что data - это правильный список
        event = data[0]
        print(f"🏆 СОБЫТИЕ: {event.get('title')}\n")
        
        markets = event.get('markets', [])
        active_markets_found = False
        
        for market in markets:
            # Пропускаем закрытые рынки и пустые заглушки
            if not market.get('active') or market.get('closed'):
                continue
                
            active_markets_found = True
            print(f"Вопрос: {market.get('question')}")
            
            clob_tokens_str = market.get('clobTokenIds')
            outcomes_str = market.get('outcomes')
            
            if clob_tokens_str and outcomes_str:
                try:
                    tokens = json.loads(clob_tokens_str)
                    outcomes = json.loads(outcomes_str)
                    
                    for outcome, token in zip(outcomes, tokens):
                        print(f"  👉 Токен для '{outcome}': {token}")
                        
                except json.JSONDecodeError:
                    print("  [!] Ошибка расшифровки данных токенов.")
            else:
                print("  [!] Для этого рынка токены не найдены.")
                
            print("-" * 40)
            
        if not active_markets_found:
            print("⚠️ В этом событии нет активных рынков для торговли.")

    except Exception as e:
        print(f"❌ Системная ошибка Python: {e}")

if __name__ == "__main__":
    # Если вы запускаете скрипт командой "python get_tokens.py ваш-слаг"
    if len(sys.argv) > 1:
        target_slug = sys.argv[1]
    # Если просто "python get_tokens.py", используем слаг по умолчанию
    else:
        target_slug = "which-party-will-win-the-senate-in-2026"
        
    get_tokens_from_slug(target_slug)