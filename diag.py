import requests
import json

# Шаг 1 — смотрим реальную структуру рынка
r = requests.get(
    "https://gamma-api.polymarket.com/markets",
    params={"closed": "false", "limit": 3, "order": "liquidity", "ascending": "false"},
    timeout=10
)
markets = r.json()
m = markets[0]

print("=== ВСЕ КЛЮЧИ РЫНКА ===")
for k, v in m.items():
    val = str(v)[:80]
    print(f"  {k}: {val}")

print("\n=== ТОКЕНЫ ===")
tokens = m.get("tokens") or m.get("clobTokenIds") or []
print(json.dumps(tokens, indent=2))

# Шаг 2 — пробуем получить стакан по token_id
print("\n=== ТЕСТ СТАКАНА ===")
if tokens:
    for token in tokens if isinstance(tokens, list) else []:
        tid = token.get("token_id") or token if isinstance(token, str) else None
        if tid:
            rb = requests.get("https://clob.polymarket.com/book", params={"token_id": tid}, timeout=5)
            print(f"token_id={tid[:20]}... status={rb.status_code}")
            print(rb.text[:200])
            break
