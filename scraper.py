import os
import json
from datetime import datetime, timezone, timedelta
import requests

def main():
    webhook_url = os.environ.get("DISCORD_WEBHOOK_URL")
    if not webhook_url:
        raise ValueError("❌ 搵唔到 DISCORD_WEBHOOK_URL！請檢查 GitHub Secrets 名稱有冇打錯。")

    # 設定香港時間 (UTC+8)
    hk_tz = timezone(timedelta(hours=8))
    now_hk = datetime.now(hk_tz).strftime("%Y-%m-%d %H:%M:%S")

    # 模擬一張「美亞水貨 vs 香港腦場行貨」筍盤 Embed 報價卡
    payload = {
        "username": "執平貨雷達 Bot",
        "content": "🔔 **測試成功！你嘅手機 Discord 已經成功駁通 GitHub Actions！**",
        "embeds": [
            {
                "title": "🔥 [測試筍盤] ASUS TUF Gaming RTX 5070 Ti 16GB",
                "url": "https://www.amazon.com/",
                "color": 10181046,  # 紫色代表海外水貨大差價
                "fields": [
                    {"name": "💰 海外到港落地價", "value": "**HK$5,645**\n(US$700 × 7.85 + $150 集運)", "inline": True},
                    {"name": "🇭🇰 港行腦場最低價", "value": "HK$6,499 (法奧)", "inline": True},
                    {"name": "📉 預計慳咗", "value": "**HK$854 (-13.1%)**", "inline": True},
                    {"name": "📦 貨源與保養", "value": "Amazon US 水貨（無香港本地保養）", "inline": False}
                ],
                "footer": {"text": f"最後更新時間（香港）：{now_hk}"}
            }
        ]
    }

    resp = requests.post(webhook_url, json=payload, timeout=15)
    resp.raise_for_status()
    print("✅ Discord 報價卡發送成功！")

    # 自動產生 data 紀錄檔，配合 GitHub Actions 自動 Commit 步驟
    os.makedirs("data", exist_ok=True)
    with open("data/price_history.json", "w", encoding="utf-8") as f:
        json.dump({"last_test_hk_time": now_hk, "status": "ok"}, f, ensure_ascii=False, indent=2)

if __name__ == "__main__":
    main()
