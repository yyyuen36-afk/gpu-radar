import os
import re
import json
import time
from datetime import datetime, timezone, timedelta
import requests

# 你想重點追蹤嘅熱門顯卡與 CPU 型號清單（可隨時自行加減！）
TARGET_MODELS = [
    # NVIDIA GPUs (注意長字尾排前面，防止將 5070 Ti 誤認做 5070)
    ("RTX 5090", "GPU", r"\b5090\b"),
    ("RTX 5080", "GPU", r"\b5080\b"),
    ("RTX 5070 Ti", "GPU", r"\b5070\s*ti\b"),
    ("RTX 5070", "GPU", r"\b5070\b(?!\s*ti)"),
    ("RTX 4070 Ti Super", "GPU", r"\b4070\s*ti\s*super\b"),
    ("RTX 4070 Super", "GPU", r"\b4070\s*super\b"),
    ("RTX 4060 Ti", "GPU", r"\b4060\s*ti\b"),
    # AMD GPUs
    ("RX 9070 XT", "GPU", r"\b9070\s*xt\b"),
    ("RX 9070", "GPU", r"\b9070\b(?!\s*xt)"),
    ("RX 7900 XTX", "GPU", r"\b7900\s*xtx\b"),
    ("RX 7800 XT", "GPU", r"\b7800\s*xt\b"),
    # AMD & Intel CPUs
    ("Ryzen 7 9800X3D", "CPU", r"\b9800x3d\b"),
    ("Ryzen 7 7800X3D", "CPU", r"\b7800x3d\b"),
    ("Ryzen 5 9600X", "CPU", r"\b9600x\b"),
    ("Ryzen 5 7600X", "CPU", r"\b7600x\b"),
    ("Core Ultra 7 265K", "CPU", r"\b265k\b"),
]

USD_TO_HKD = 7.85
SHIPPING_HKD = {"GPU": 150, "CPU": 50}
HISTORY_FILE = "data/price_history.json"

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
}


def detect_model(title: str):
    """精準識別產品屬於邊款晶片型號（嚴格區分 Ti / Super / XT / X3D）"""
    lower_title = title.lower()
    # 排除整機砌機組合，只睇單件零件
    if any(skip in lower_title for skip in ["prebuilt", "desktop pc", "laptop", "notebook", "整機", "組合"]):
        return None, None
    for model_name, category, pattern in TARGET_MODELS:
        if re.search(pattern, lower_title):
            return model_name, category
    return None, None


def load_history():
    if os.path.exists(HISTORY_FILE):
        try:
            with open(HISTORY_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                if "hk_baseline" in data:
                    return data
        except Exception:
            pass
    return {"initialized": False, "hk_baseline": {}, "alerted_deals": {}}


def save_history(history):
    os.makedirs("data", exist_ok=True)
    with open(HISTORY_FILE, "w", encoding="utf-8") as f:
        json.dump(history, f, ensure_ascii=False, indent=2)


def fetch_hk_faroll_prices():
    """抓取香港腦場指標店（法奧 Faroll）公開商品價格作港行基準"""
    hk_lowest = {}
    # 搜索關鍵字涵蓋主流顯卡同 CPU
    queries = ["RTX 50", "RTX 40", "RX 9070", "RX 7800", "9800X3D", "7800X3D"]
    for q in queries:
        try:
            url = f"https://www.faroll.com/search?q={requests.utils.quote(q)}"
            resp = requests.get(url, headers=HEADERS, timeout=15)
            if resp.status_code != 200:
                continue
            # 擷取頁面上產品標題與 HK$ 標價配對
            matches = re.findall(
                r'href="(/product/\d+[^"]*)"[^>]*>([^<]{8,120})</a>.*?HK\$\s*([\d,]+)',
                resp.text,
                re.DOTALL,
            )
            for link, raw_title, raw_price in matches:
                title = raw_title.strip()
                price = int(raw_price.replace(",", ""))
                if price < 800:  # 過濾風扇/支架配件
                    continue
                model_name, category = detect_model(title)
                if not model_name:
                    continue
                if model_name not in hk_lowest or price < hk_lowest[model_name]["price"]:
                    hk_lowest[model_name] = {
                        "title": title,
                        "category": category,
                        "price": price,
                        "url": f"https://www.faroll.com{link}",
                        "store": "法奧 Faroll (港行)",
                    }
            time.sleep(1)
        except Exception as e:
            print(f"⚠️ 港行搜尋 '{q}' 略過: {e}")
    return hk_lowest


def fetch_overseas_deals():
    """抓取 Reddit r/buildapcsales 最新海外美亞/Newegg 特價 GPU & CPU"""
    deals = []
    try:
        url = "https://www.reddit.com/r/buildapcsales/new.json?limit=40"
        reddit_headers = {"User-Agent": "python:gpu-radar-hk:v1.0 (by /u/gpu_hunter)"}
        resp = requests.get(url, headers=reddit_headers, timeout=15)
        if resp.status_code != 200:
            print(f"⚠️ Reddit API 狀態碼: {resp.status_code}")
            return deals

        posts = resp.json().get("data", {}).get("children", [])
        for post in posts:
            pdata = post.get("data", {})
            title = pdata.get("title", "")
            flair = (pdata.get("link_flair_text") or "").upper()
            if not any(tag in flair or f"[{tag}]" in title.upper() for tag in ["GPU", "CPU"]):
                continue

            model_name, category = detect_model(title)
            if not model_name:
                continue

            # 擷取標題中嘅美金特價（例如 $549.99）
            price_match = re.search(r"\$\s*(\d{2,4}(?:\.\d{1,2})?)", title.replace(",", ""))
            if not price_match:
                continue

            usd_price = float(price_match.group(1))
            if usd_price < 90:
                continue

            shipping = SHIPPING_HKD.get(category, 100)
            landed_hkd = round(usd_price * USD_TO_HKD + shipping)

            deals.append({
                "id": pdata.get("id"),
                "title": title[:110],
                "model": model_name,
                "category": category,
                "usd": usd_price,
                "landed_hkd": landed_hkd,
                "shipping": shipping,
                "url": pdata.get("url") or f"https://www.reddit.com{pdata.get('permalink', '')}",
            })
    except Exception as e:
        print(f"⚠️ 海外特價抓取錯誤: {e}")
    return deals


def send_discord_embeds(webhook_url, embeds, content_msg=""):
    for i in range(0, len(embeds), 10):
        batch = embeds[i : i + 10]
        payload = {"username": "執平貨雷達 Bot", "embeds": batch}
        if content_msg and i == 0:
            payload["content"] = content_msg
        resp = requests.post(webhook_url, json=payload, timeout=15)
        resp.raise_for_status()
        time.sleep(1.5)


def main():
    webhook_url = os.environ.get("DISCORD_WEBHOOK_URL")
    if not webhook_url:
        raise ValueError("❌ 搵唔到 DISCORD_WEBHOOK_URL Secret！")

    hk_tz = timezone(timedelta(hours=8))
    now_str = datetime.now(hk_tz).strftime("%Y-%m-%d %H:%M")

    history = load_history()
    hk_prices = fetch_hk_faroll_prices()
    overseas_deals = fetch_overseas_deals()

    embeds_to_send = []

    # 1. 檢查香港腦場行貨有冇跌價 >= 5%
    for model, info in hk_prices.items():
        old_price = history["hk_baseline"].get(model, {}).get("price")
        curr_price = info["price"]

        if old_price and curr_price <= old_price * 0.95:
            drop_hkd = old_price - curr_price
            drop_pct = round((drop_hkd / old_price) * 100, 1)
            deal_key = f"HK_{model}_{curr_price}"
            if deal_key not in history["alerted_deals"]:
                embeds_to_send.append({
                    "title": f"🇭🇰 [港行跌價] {info['title']}",
                    "url": info["url"],
                    "color": 3066993,  # 綠色：香港行貨減價
                    "fields": [
                        {"name": "💰 最新港行價", "value": f"**HK${curr_price:,}**", "inline": True},
                        {"name": "📉 較上次紀錄平咗", "value": f"**HK${drop_hkd:,} (-{drop_pct}%)**", "inline": True},
                        {"name": "🏪 商戶及保養", "value": f"{info['store']}（包香港代理保養）", "inline": False},
                    ],
                    "footer": {"text": f"型號：{model} ｜ 更新時間：{now_str}"},
                })
                history["alerted_deals"][deal_key] = now_str

        # 更新港行基準價
        history["hk_baseline"][model] = info

    # 2. 檢查海外水貨落地價係咪比港行平 >= 15% 或 >= HK$400
    for deal in overseas_deals:
        model = deal["model"]
        deal_key = f"US_{deal['id']}_{deal['landed_hkd']}"
        if deal_key in history["alerted_deals"]:
            continue

        hk_ref = history["hk_baseline"].get(model)
        if hk_ref:
            hk_min = hk_ref["price"]
            diff = hk_min - deal["landed_hkd"]
            diff_pct = round((diff / hk_min) * 100, 1)
            if diff >= 400 or diff_pct >= 15.0:
                embeds_to_send.append({
                    "title": f"✈️ [海外超值筍盤] {deal['title']}",
                    "url": deal["url"],
                    "color": 10181046,  # 紫色：海外大差價
                    "fields": [
                        {
                            "name": "💰 海外到港落地價",
                            "value": f"**HK${deal['landed_hkd']:,}**\n(US${deal['usd']}×7.85 + ${deal['shipping']}運費)",
                            "inline": True,
                        },
                        {"name": "🇭🇰 港行最低參考", "value": f"HK${hk_min:,}", "inline": True},
                        {"name": "🔥 比港行慳咗", "value": f"**HK${diff:,} (-{diff_pct}%)**", "inline": True},
                        {"name": "⚠️ 保養提示", "value": "海外水貨（無香港本地保養，購買前請確認直郵或集運）", "inline": False},
                    ],
                    "footer": {"text": f"配對晶片：{model} ｜ 更新時間：{now_str}"},
                })
                history["alerted_deals"][deal_key] = now_str

    # 首次執行時發送一張「系統正式啟動報告」，畀你知道抓到幾多款港行基準價
    if not history.get("initialized"):
        summary_lines = [
            f"• **{m}**：港行最平 HK${v['price']:,}"
            for m, v in list(history["hk_baseline"].items())[:8]
        ] or ["• 暫時建立緊基準資料庫，下個鐘自動比價"]
        startup_embed = [{
            "title": "✅ 執平貨雷達（正式版）已啟動並建立基準價！",
            "color": 3447003,
            "description": "系統之後會**每隔 1 小時**自動巡邏港行與美亞特價，只有真減價先會響你手機：\n\n**📊 目前鎖定港行最低基準價（部分）：**\n"
            + "\n".join(summary_lines),
            "footer": {"text": f"啟動時間（香港）：{now_str}"},
        }]
        send_discord_embeds(webhook_url, startup_embed)
        history["initialized"] = True

    if embeds_to_send:
        send_discord_embeds(webhook_url, embeds_to_send, content_msg=f"🚨 **發現 {len(embeds_to_send)} 個最新顯卡/CPU 筍盤！**")
        print(f"✅ 已推送 {len(embeds_to_send)} 個筍盤通知！")
    else:
        print("ℹ️ 今個鐘未有跌破門檻嘅新筍盤，保持安靜唔騷擾你。")

    save_history(history)


if __name__ == "__main__":
    main()
