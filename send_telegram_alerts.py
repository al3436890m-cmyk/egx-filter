import json
import os
import urllib.request
from pathlib import Path


def has_num(v):
    return v is not None and isinstance(v, (int, float))


def analyze_reasons(s):
    reasons = []
    close = float(s.get("close") or 0)
    chg = float(s.get("change_pct") or 0)
    rsi = float(s.get("rsi14") or 50)
    vr = float(s.get("vol_ratio") or 0)
    sma20 = s.get("sma20")
    sma50 = s.get("sma50")
    sma200 = s.get("sma200")

    # Technical reasons
    if has_num(sma20) and sma20 > 0:
        reasons.append(f"فوق SMA20 ({sma20:.2f})" if close > sma20 else f"تحت SMA20 ({sma20:.2f})")
    if has_num(sma50) and sma50 > 0:
        reasons.append("فوق SMA50" if close > sma50 else "تحت SMA50")
    if has_num(sma200) and sma200 > 0:
        reasons.append("فوق SMA200" if close > sma200 else "تحت SMA200")

    if rsi < 30:
        reasons.append(f"تشبع بيعي (RSI {rsi:.1f})")
    elif rsi > 70:
        reasons.append(f"تشبع شرائي (RSI {rsi:.1f})")
    else:
        reasons.append(f"RSI {rsi:.1f}")

    if vr >= 1.5 and rsi <= 48 and chg >= -1.5:
        reasons.append(f"🐋 تجميع محتمل (سيولة {vr:.1f}x)")
    elif vr >= 1.4 and rsi >= 68 and chg <= 0.5:
        reasons.append(f"⚠️ احتمال تصريف (سيولة {vr:.1f}x)")
    elif vr >= 1.5:
        reasons.append(f"🔥 فوليوم عالي ({vr:.1f}x)")

    fib = s.get("fib") or {}
    r618 = fib.get("r618")
    if has_num(r618) and r618 > 0 and close > 0 and abs(close - r618) / r618 <= 0.03:
        reasons.append(f"قرب فيبوناتشي 61.8% ({r618:.2f})")

    # Fundamental reasons
    fund = []
    pe = s.get("pe")
    eps = s.get("eps")
    roe = s.get("roe")
    debt_eq = s.get("debt_eq")
    if has_num(pe):
        fund.append(f"P/E {pe:.1f}")
    if has_num(eps):
        fund.append(f"EPS {eps:.2f}" + (" (ربحية موجبة)" if eps > 0 else " (خسارة)"))
    if has_num(roe):
        fund.append(f"ROE {roe:.1f}%")
    if has_num(debt_eq):
        fund.append(f"ديون {debt_eq:.2f}")

    return reasons, fund


def send_telegram(token, chat_id, text):
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    payload = json.dumps({
        "chat_id": chat_id,
        "text": text,
        "disable_web_page_preview": True,
    }).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        return resp.read().decode("utf-8")


def main():
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat_id:
        print("Telegram secrets not configured — skipping alert cleanly.")
        return

    data_path = Path("egx_prices.json")
    if not data_path.exists():
        print("egx_prices.json not found — skipping alert.")
        return

    data = json.loads(data_path.read_text(encoding="utf-8"))
    stocks = data.get("stocks") or []
    by_sym = {str(s.get("symbol", "")).upper(): s for s in stocks}

    raw_wl = os.environ.get("EGX_WATCHLIST", "").strip()
    if raw_wl:
        targets = [x.strip().upper() for x in raw_wl.split(",") if x.strip()]
    else:
        # Default: top 5 most active movers if user hasn't set EGX_WATCHLIST yet
        targets = [
            str(s.get("symbol", "")).upper()
            for s in sorted(stocks, key=lambda x: abs(float(x.get("change_pct") or 0)), reverse=True)[:5]
        ]

    date_str = stocks[0].get("date", "") if stocks else ""
    lines = [f"📊 ملخص متابعة السوق المصري ({date_str})", ""]

    sent_count = 0
    for sym in targets:
        s = by_sym.get(sym)
        if not s:
            continue
        sent_count += 1
        chg = float(s.get("change_pct") or 0)
        icon = "🟢" if chg > 0 else "🔴" if chg < 0 else "🟡"
        close = float(s.get("close") or 0)
        reasons, fund = analyze_reasons(s)

        lines.append(f"{icon} {sym} — {s.get('name', sym)}")
        lines.append(f"السعر: {close:.2f} ج.م ({chg:+.2f}%)")
        if reasons:
            lines.append("فني: " + " | ".join(reasons))
        if fund:
            lines.append("مالي: " + " | ".join(fund))
        lines.append("")

    if sent_count == 0:
        print("No matching watchlist stocks found.")
        return

    lines.append("تنبيه: تحليل رقمي آلي للأغراض المعلوماتية فقط وليست توصية استثمارية.")
    msg = "\n".join(lines)
    if len(msg) > 3900:
        msg = msg[:3900] + "\n..."

    send_telegram(token, chat_id, msg)
    print(f"Sent Telegram alert for {sent_count} stocks.")


if __name__ == "__main__":
    main()
