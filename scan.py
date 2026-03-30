import requests
import json

def find_mm_targets(
    min_liq=500, max_liq=150_000,
    max_vol24=30_000,
    min_spread=0.03,   # минимальный спред 3%
    pages=5
):
    all_markets = []

    for page in range(pages):
        offset = page * 200
        print(f"Страница {page+1} (offset={offset})...")
        try:
            r = requests.get(
                "https://gamma-api.polymarket.com/markets",
                params={
                    "closed":    "false",
                    "limit":     200,
                    "offset":    offset,
                    "order":     "liquidity",
                    "ascending": "false"
                },
                timeout=10
            )
        except Exception as e:
            print(f"Ошибка: {e}")
            break

        batch = r.json()
        if isinstance(batch, dict):
            batch = batch.get("data") or []
        if not batch:
            print("Пустая страница")
            break

        liq_vals = [float(m.get("liquidity") or 0) for m in batch]
        print(f"  Ликвидность: min={min(liq_vals):.0f}, max={max(liq_vals):.0f}")
        all_markets.extend(batch)

        if min(liq_vals) < min_liq:
            print("  Достигли нижней границы диапазона")
            break

    print(f"\nВсего собрано: {len(all_markets)} рынков\n")

    results = []
    for m in all_markets:
        try:
            liq     = float(m.get("liquidity")  or 0)
            vol24   = float(m.get("volume24hr") or 0)
            bid     = float(m.get("bestBid")    or 0)
            ask     = float(m.get("bestAsk")    or 0)
            spread  = float(m.get("spread")     or 0)
        except:
            continue

        # Фильтры
        if liq == 0: continue
        if not (min_liq <= liq <= max_liq): continue
        if vol24 > max_vol24: continue
        if not m.get("acceptingOrders"): continue
        if not m.get("enableOrderBook"): continue
        if spread < min_spread: continue
        #if m.get("rebate", 0) == 0 and vol24 == 0: continue  # пустые рынки без rebate
        if vol24 == 0 and liq < 8_000: continue #убираем только совсем пустые рынки

        # Комиссии
        maker_fee = m.get("makerBaseFee", 0) / 1_000_000  # basis points → %
        taker_fee = m.get("takerBaseFee", 0) / 1_000_000
        fee_schedule = m.get("feeSchedule") or {}
        rebate_rate  = fee_schedule.get("rebateRate", 0)

        # Чистый спред после комиссий
        net_spread = round(spread - taker_fee * 2, 4)

        # token_ids
        raw_tokens = m.get("clobTokenIds", "[]")
        try:
            token_ids = json.loads(raw_tokens) if isinstance(raw_tokens, str) else raw_tokens
        except:
            token_ids = []

        results.append({
            "question":    m.get("question", "")[:75],
            "liquidity":   liq,
            "vol24h":      vol24,
            "bid":         bid,
            "ask":         ask,
            "spread":      round(spread, 4),
            "net_spread":  net_spread,
            "maker_fee":   maker_fee,
            "taker_fee":   taker_fee,
            "rebate":      rebate_rate,
            "end_date":    (m.get("endDate") or "")[:10],
            "category":    m.get("category", ""),
            "yes_token":   token_ids[0] if token_ids else None,
            "no_token":    token_ids[1] if len(token_ids) > 1 else None,
            "condition_id": m.get("conditionId"),
            "neg_risk":    m.get("negRisk", False),
        })

    # Сортируем по чистому спреду
    results.sort(key=lambda x: x["net_spread"], reverse=True)
    print(f"Прошло фильтр: {len(results)} рынков\n")
    return results


targets = find_mm_targets(
    min_liq=5_000,
    max_liq=150_000,
    max_vol24=30_000,
    min_spread=0.03 #min 3% spread
)

if targets:
    print("=" * 70)
    print("ТОП рынки для маркет-мейкинга:")
    print("=" * 70)
    for i, t in enumerate(targets[:20], 1):
        net = t['net_spread']
        net_str = f"+{net:.1%}" if net > 0 else f"{net:.1%}"
        print(f"\n#{i} {t['question']}")
        print(f"   Лик: ${t['liquidity']:>8,.0f} | Объём 24h: ${t['vol24h']:>8,.0f}")
        print(f"   Bid: {t['bid']:.3f} | Ask: {t['ask']:.3f} | Спред: {t['spread']:.1%} | Чистый: {net_str}")
        print(f"   Maker fee: {t['maker_fee']:.2%} | Rebate: {t['rebate']:.0%} | negRisk: {t['neg_risk']}")
        print(f"   До: {t['end_date']} | YES token: {t['yes_token']}")
else:
    print("Рынков не найдено — попробуй снизить min_spread:")
    print("  find_mm_targets(min_spread=0.01)")