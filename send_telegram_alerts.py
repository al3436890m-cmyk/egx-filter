import asyncio
import io
import json
import os
import tempfile
import urllib.request
from pathlib import Path

APP_BASE_URL = "https://al3436890m-cmyk.github.io/egx-filter/"


def has_num(v):
    return v is not None and isinstance(v, (int, float))


def score_stock(s):
    close = float(s.get("close") or 0)
    chg = float(s.get("change_pct") or 0)
    rsi = float(s.get("rsi14") or 50)
    vr = float(s.get("vol_ratio") or 0)
    sma20 = s.get("sma20")
    sma50 = s.get("sma50")
    sma200 = s.get("sma200")
    score = 50
    if has_num(sma20) and sma20 > 0:
        score += 10 if close >= sma20 else -8
    if has_num(sma50) and sma50 > 0:
        score += 10 if close >= sma50 else -8
    if has_num(sma200) and sma200 > 0:
        score += 8 if close >= sma200 else -6
    if 45 <= rsi <= 68:
        score += 8
    elif rsi < 30:
        score += 4
    elif rsi >= 75:
        score -= 12
    if vr >= 1.5 and chg >= -1.0:
        score += 10
    elif vr >= 1.2:
        score += 4
    sig = s.get("signals") or {}
    if sig.get("golden_cross"):
        score += 6
    if sig.get("macd_bullish"):
        score += 5
    return max(0, min(100, int(round(score))))


def calc_levels(s):
    close = float(s.get("close") or 0)
    if close <= 0:
        return {"valid": False}
    high = float(s.get("high") or close * 1.015)
    low = float(s.get("low") or close * 0.985)
    rng = max(high - low, close * 0.015)
    sma20 = float(s.get("sma20")) if has_num(s.get("sma20")) else close * 0.97
    support = min(close * 0.985, max(close * 0.91, sma20 if sma20 < close else close - rng * 1.5))
    entry = round(close, 2)
    stop = round(max(0.01, support * 0.98), 2)
    risk = max(entry - stop, close * 0.015)
    tp1 = round(entry + risk * 1.8, 2)
    tp2 = round(entry + risk * 2.8, 2)
    rr1 = round((tp1 - entry) / risk, 2) if risk > 0 else 0
    return {"valid": True, "entry": entry, "stop": stop, "tp1": tp1, "tp2": tp2, "rr1": rr1}


def session_scenarios(s, score):
    close = float(s.get("close") or 0)
    high = float(s.get("high") or close * 1.015)
    low = float(s.get("low") or close * 0.985)
    daily_vol = (high - low) / close if close > 0 else 0.02
    vol = max(0.012, min(0.045, daily_vol))
    bull1 = round(close * (1 + vol * 0.85), 2)
    bull2 = round(close * (1 + vol * 1.65), 2)
    bear1 = round(close * (1 - vol * 0.85), 2)
    bear2 = round(close * (1 - vol * 1.65), 2)
    rng_lo = round(close * (1 - vol * 0.4), 2)
    rng_hi = round(close * (1 + vol * 0.4), 2)
    rsi = float(s.get("rsi14") or 50)
    if score >= 62 and rsi < 72:
        leaning = "🟢 ميل صاعد"
        lean_en = "BULLISH LEAN"
    elif score <= 42 or rsi >= 75:
        leaning = "🔴 ضغط بيع محتمل"
        lean_en = "BEARISH LEAN"
    else:
        leaning = "🟡 عرضي / متوازن"
        lean_en = "SIDEWAYS / RANGE"
    return {
        "leaning": leaning,
        "lean_en": lean_en,
        "bull1": bull1, "bull2": bull2,
        "bear1": bear1, "bear2": bear2,
        "rng_lo": rng_lo, "rng_hi": rng_hi,
    }


def portfolio_advice(pnl_pct, score, rsi, pos52):
    if pnl_pct >= 12 or rsi >= 73 or (pos52 is not None and pos52 >= 90):
        return "💰 فكّر في جني ربح جزئي وارفع وقف الخسارة لحماية مكسبك."
    if pnl_pct >= 4 and score >= 58:
        return "✅ الصفقة ماشية كويس — استمر مع رفع وقف الخسارة قرب سعر شرائك."
    if pnl_pct <= -7 and score < 45:
        return "⚠️ انتبه — السهم تحت ضغط وكسر دعم محتمل، راجع وقف الخسارة فوراً."
    if pnl_pct < 0 and score >= 55:
        return "🟡 تراجع مؤقت والمؤشرات لسه متماسكة — راقب أقرب دعم ولا تستعجل التعديل."
    return "🟡 وضع متوازن — تابع الجلسة القادمة والتزم بخطة إدارة رأس المال."


def pre_buy_verdict(s, score, lv):
    rsi = float(s.get("rsi14") or 50)
    pos52 = float(s["pos52_pct"]) if has_num(s.get("pos52_pct")) else None
    vr = float(s.get("vol_ratio") or 0)
    if rsi >= 72 or (pos52 is not None and pos52 >= 90):
        return "⚠️ استنى — لا تطارد السهم", f"تشبع شرائي أو قرب قمة السنة (RSI {rsi:.1f})"
    if score >= 62 and lv.get("valid") and lv.get("rr1", 0) >= 1.4:
        return "✅ مناسب للدخول التدريجي", f"تقييم {score}/100 وعائد/مخاطرة 1:{lv['rr1']}"
    if score >= 48:
        return "🟡 راقب وانتظر تأكيد", f"أداء متوازن ({score}/100) — راقب السيولة ({vr:.1f}x)"
    return "⏳ ضعيف حالياً — انتظر", f"تقييم منخفض ({score}/100) — قارن بالبدائل الأقوى"


def traded_value(s):
    if has_num(s.get("traded_value")):
        return float(s["traded_value"])
    return float(s.get("close") or 0) * float(s.get("volume") or 0)


def find_alternatives(s, all_stocks, limit=2):
    sym = str(s.get("symbol", "")).upper()
    sec = s.get("sector") or ""
    same_sec = [x for x in all_stocks if str(x.get("symbol", "")).upper() != sym and sec and x.get("sector") == sec and traded_value(x) >= 3e6]
    pool = same_sec if len(same_sec) >= 2 else [x for x in all_stocks if str(x.get("symbol", "")).upper() != sym and traded_value(x) >= 5e6]
    ranked = sorted(pool, key=lambda x: (score_stock(x), traded_value(x)), reverse=True)
    return [(str(x.get("symbol", "")).upper(), score_stock(x)) for x in ranked[:limit]]


def load_watchlist(stocks):
    raw_wl = os.environ.get("EGX_WATCHLIST", "").strip()
    if raw_wl:
        return [x.strip().upper() for x in raw_wl.split(",") if x.strip()]
    wl_file = Path("watchlist.json")
    if wl_file.exists():
        try:
            obj = json.loads(wl_file.read_text(encoding="utf-8"))
            if isinstance(obj, list):
                return [str(x).strip().upper() for x in obj if str(x).strip()]
            if isinstance(obj, dict) and isinstance(obj.get("symbols"), list):
                return [str(x).strip().upper() for x in obj["symbols"] if str(x).strip()]
        except Exception as e:
            print("Could not parse watchlist.json:", e)
    return [
        str(s.get("symbol", "")).upper()
        for s in sorted(stocks, key=lambda x: traded_value(x), reverse=True)[:3]
    ]


def load_portfolio():
    raw_pf = os.environ.get("EGX_PORTFOLIO", "").strip()
    if raw_pf:
        try:
            obj = json.loads(raw_pf)
            if isinstance(obj, list):
                return obj
            if isinstance(obj, dict) and isinstance(obj.get("positions"), list):
                return obj["positions"]
        except Exception as e:
            print("Could not parse EGX_PORTFOLIO:", e)
    pf_file = Path("portfolio.json")
    if pf_file.exists():
        try:
            obj = json.loads(pf_file.read_text(encoding="utf-8"))
            if isinstance(obj, list):
                return obj
            if isinstance(obj, dict) and isinstance(obj.get("positions"), list):
                return obj["positions"]
        except Exception as e:
            print("Could not parse portfolio.json:", e)
    return []


def _get_fonts():
    from PIL import ImageFont
    d = ImageFont.load_default()
    try:
        return (
            ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 46),
            ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 23),
            ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 18),
        )
    except Exception:
        return d, d, d


def build_card_png(sym, close, chg, score, lv, alts):
    try:
        from PIL import Image, ImageDraw
    except ImportError:
        return None
    w, h = 800, 440
    img = Image.new("RGB", (w, h), (15, 23, 42))
    draw = ImageDraw.Draw(img)
    accent = (52, 211, 153) if chg >= 0 else (251, 113, 133)
    draw.rounded_rectangle([14, 14, w - 14, h - 14], radius=24, fill=(2, 6, 23), outline=(51, 65, 85), width=2)
    draw.rounded_rectangle([32, 30, 235, 68], radius=12, fill=(245, 158, 11))
    font_xl, font_md, font_sm = _get_fonts()
    draw.text((50, 38), "EGX WATCHLIST", fill=(2, 6, 23), font=font_sm)
    draw.text((40, 92), sym, fill=(255, 255, 255), font=font_xl)
    draw.text((40, 158), f"{close:.2f} EGP   ({chg:+.2f}%)", fill=accent, font=font_md)
    draw.text((w - 260, 98), f"SCORE: {score}/100", fill=(251, 191, 36), font=font_md)
    draw.rounded_rectangle([w - 260, 140, w - 40, 162], radius=8, fill=(30, 41, 59))
    bar_w = int((w - 220) * (score / 100.0))
    draw.rounded_rectangle([w - 260, 140, w - 260 + max(12, bar_w), 162], radius=8, fill=(52, 211, 153) if score >= 60 else (251, 191, 36))
    if lv.get("valid"):
        boxes = [
            ("ENTRY", f"{lv['entry']:.2f}", (56, 189, 248)),
            ("TARGET 1", f"{lv['tp1']:.2f}", (52, 211, 153)),
            ("TARGET 2", f"{lv['tp2']:.2f}", (110, 231, 183)),
            ("STOP LOSS", f"{lv['stop']:.2f}", (251, 113, 133)),
        ]
        bw = 172
        for i, (lbl, val, col) in enumerate(boxes):
            x0 = 40 + i * (bw + 10)
            draw.rounded_rectangle([x0, 215, x0 + bw, 315], radius=14, fill=(15, 23, 42), outline=col, width=2)
            draw.text((x0 + 16, 230), lbl, fill=col, font=font_sm)
            draw.text((x0 + 16, 262), val, fill=(255, 255, 255), font=font_md)
        draw.text((40, 336), f"Risk / Reward (TP1):  1 : {lv['rr1']}", fill=(203, 213, 225), font=font_sm)
    if alts:
        alt_txt = "   |   ".join([f"{a_sym} ({a_sc}/100)" for a_sym, a_sc in alts])
        draw.text((40, 376), f"Top Alternatives:  {alt_txt}", fill=(165, 180, 252), font=font_sm)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def build_portfolio_card_png(sym, close, chg, score, avg_price, shares, pnl_egp, pnl_pct, sc):
    try:
        from PIL import Image, ImageDraw
    except ImportError:
        return None
    w, h = 800, 460
    img = Image.new("RGB", (w, h), (15, 23, 42))
    draw = ImageDraw.Draw(img)
    pnl_col = (52, 211, 153) if pnl_egp >= 0 else (251, 113, 133)
    draw.rounded_rectangle([14, 14, w - 14, h - 14], radius=24, fill=(2, 6, 23), outline=(79, 70, 229), width=2)
    draw.rounded_rectangle([32, 30, 245, 68], radius=12, fill=(99, 102, 241))
    font_xl, font_md, font_sm = _get_fonts()
    draw.text((50, 38), "MY PORTFOLIO", fill=(255, 255, 255), font=font_sm)
    draw.text((w - 285, 38), sc["lean_en"], fill=(251, 191, 36), font=font_sm)
    draw.text((40, 88), f"{sym}", fill=(255, 255, 255), font=font_xl)
    draw.text((40, 150), f"Close: {close:.2f} EGP ({chg:+.2f}%)   |   Score: {score}/100", fill=(203, 213, 225), font=font_sm)
    draw.text((40, 186), f"P&L: {pnl_egp:+,.0f} EGP  ({pnl_pct:+.2f}%)", fill=pnl_col, font=font_md)
    draw.text((40, 222), f"Avg: {avg_price:.2f} EGP   |   Shares: {shares:g}", fill=(148, 163, 184), font=font_sm)

    # 3 Scenario Boxes for Next 1-2 Sessions
    boxes = [
        ("BULLISH (1-2d)", f"{sc['bull1']:.2f} -> {sc['bull2']:.2f}", (52, 211, 153)),
        ("SIDEWAYS (1d)", f"{sc['rng_lo']:.2f} - {sc['rng_hi']:.2f}", (251, 191, 36)),
        ("BEARISH (1-2d)", f"{sc['bear1']:.2f} -> {sc['bear2']:.2f}", (251, 113, 133)),
    ]
    bw = 230
    for i, (lbl, val, col) in enumerate(boxes):
        x0 = 40 + i * (bw + 15)
        draw.rounded_rectangle([x0, 268, x0 + bw, 368], radius=14, fill=(15, 23, 42), outline=col, width=2)
        draw.text((x0 + 14, 284), lbl, fill=col, font=font_sm)
        draw.text((x0 + 14, 320), val, fill=(255, 255, 255), font=font_sm)

    draw.text((40, 396), "Conditional scenarios from daily volatility — Informational only.", fill=(100, 116, 139), font=font_sm)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def send_telegram_text(token, chat_id, text):
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    payload = json.dumps({"chat_id": chat_id, "text": text, "disable_web_page_preview": True}).encode("utf-8")
    req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=20) as resp:
        return resp.read().decode("utf-8")


def send_telegram_photo(token, chat_id, png_bytes, caption):
    boundary = "----EGXBoundary7MA4YWxkTrZu0gW"
    parts = []
    def add_field(name, value):
        parts.append(f"--{boundary}\r\nContent-Disposition: form-data; name=\"{name}\"\r\n\r\n{value}\r\n".encode("utf-8"))
    add_field("chat_id", str(chat_id))
    add_field("caption", caption[:1020])
    parts.append(
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"photo\"; filename=\"card.png\"\r\nContent-Type: image/png\r\n\r\n".encode("utf-8")
        + png_bytes
        + f"\r\n--{boundary}--\r\n".encode("utf-8")
    )
    body = b"".join(parts)
    url = f"https://api.telegram.org/bot{token}/sendPhoto"
    req = urllib.request.Request(
        url, data=body, headers={"Content-Type": f"multipart/form-data; boundary={boundary}"}, method="POST"
    )
    with urllib.request.urlopen(req, timeout=25) as resp:
        return resp.read().decode("utf-8")



EGYPTIAN_VOICE = os.environ.get("EGX_TTS_VOICE", "ar-EG-ShakirNeural").strip() or "ar-EG-ShakirNeural"


def build_voice_mp3(text):
    """Generate a natural Egyptian Arabic MP3 using edge-tts. Returns bytes or None."""
    try:
        import edge_tts
    except ImportError:
        return None
    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as tf:
            tmp_path = tf.name

        async def _run():
            comm = edge_tts.Communicate(text, voice=EGYPTIAN_VOICE)
            await comm.save(tmp_path)

        asyncio.run(_run())
        data = Path(tmp_path).read_bytes()
        return data if len(data) > 500 else None
    except Exception as e:
        print("edge-tts generation failed:", e)
        return None
    finally:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.unlink(tmp_path)
            except Exception:
                pass


def send_telegram_audio(token, chat_id, mp3_bytes, title, performer="EGX Filter"):
    boundary = "----EGXAudioBoundary7MA4YWxkTrZu0gW"
    parts = []
    def add_field(name, value):
        parts.append(f"--{boundary}\r\nContent-Disposition: form-data; name=\"{name}\"\r\n\r\n{value}\r\n".encode("utf-8"))
    add_field("chat_id", str(chat_id))
    add_field("title", title[:60])
    add_field("performer", performer[:60])
    parts.append(
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"audio\"; filename=\"report.mp3\"\r\nContent-Type: audio/mpeg\r\n\r\n".encode("utf-8")
        + mp3_bytes
        + f"\r\n--{boundary}--\r\n".encode("utf-8")
    )
    body = b"".join(parts)
    url = f"https://api.telegram.org/bot{token}/sendAudio"
    req = urllib.request.Request(
        url, data=body, headers={"Content-Type": f"multipart/form-data; boundary={boundary}"}, method="POST"
    )
    with urllib.request.urlopen(req, timeout=35) as resp:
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
    date_str = stocks[0].get("date", "") if stocks else ""

    # 1. Watchlist (Pre-Buy) Daily Visual Reports
    wl_sent = 0
    for sym in load_watchlist(stocks)[:6]:
        s = by_sym.get(sym)
        if not s:
            continue
        close = float(s.get("close") or 0)
        chg = float(s.get("change_pct") or 0)
        score = score_stock(s)
        lv = calc_levels(s)
        badge, reason = pre_buy_verdict(s, score, lv)
        alts = find_alternatives(s, stocks, limit=2)
        explain_url = f"{APP_BASE_URL}?explain={sym}"
        lines = [
            f"👁️ متابعة قبل الشراء: {sym} — {s.get('name', sym)} ({date_str})",
            f"السعر: {close:.2f} ج.م ({chg:+.2f}%) | التقييم: {score}/100",
            f"{badge}",
            f"السبب: {reason}",
        ]
        if lv.get("valid"):
            lines.append(f"🎯 الدخول: {lv['entry']:.2f} | هدف1: {lv['tp1']:.2f} | هدف2: {lv['tp2']:.2f} | وقف: {lv['stop']:.2f} (R:R 1:{lv['rr1']})")
        if alts:
            lines.append("💡 بدائل أقوى للمقارنة: " + " ، ".join([f"{a_sym} ({a_sc}/100)" for a_sym, a_sc in alts]))
        lines.append(f"🎬 شرح مرئي تفصيلي (6 شرائح): {explain_url}")
        lines.append("تنبيه: قراءة آلية من آخر إغلاق وليست توصية استثمارية.")
        caption = "\n".join(lines)
        png = build_card_png(sym, close, chg, score, lv, alts)
        sent_ok = False
        if png:
            try:
                send_telegram_photo(token, chat_id, png, caption)
                sent_ok = True
            except Exception as e:
                print(f"sendPhoto failed for watchlist {sym}:", e)
        if not sent_ok:
            send_telegram_text(token, chat_id, caption)
        wl_sent += 1

        # Optional Egyptian Arabic voice note (non-fatal)
        dir_word = "طالع" if chg > 0 else "نازل" if chg < 0 else "مستقر"
        alt_speech = f" وأقوى بديل للمقارنة هو {alts[0][0]} بتقييم {alts[0][1]} من مية." if alts else ""
        lvl_speech = f" الدخول المقترح عند {lv['entry']:.2f} جنيه، الهدف الأول {lv['tp1']:.2f}، الهدف الثاني {lv['tp2']:.2f}، ووقف الخسارة {lv['stop']:.2f} جنيه." if lv.get("valid") else ""
        voice_txt = f"متابعة قبل الشراء لسهم {s.get('name', sym)}. السعر قفل عند {close:.2f} جنيه، يعني {dir_word} {abs(chg):.2f} في المية، وتقييمه {score} من مية. القرار المبدئي: {badge}. {reason}.{lvl_speech}{alt_speech}"
        mp3 = build_voice_mp3(voice_txt)
        if mp3:
            try:
                Path("audio").mkdir(exist_ok=True)
                (Path("audio") / f"{sym}.mp3").write_bytes(mp3)
            except Exception as e:
                print(f"Saving audio/{sym}.mp3 failed:", e)
            try:
                send_telegram_audio(token, chat_id, mp3, f"متابعة {sym} ({date_str})")
            except Exception as e:
                print(f"sendAudio failed for watchlist {sym}:", e)

    # 2. My Portfolio (After-Buy) Daily Visual Reports + Next-Session Scenarios
    pf_sent = 0
    for pos in load_portfolio()[:8]:
        sym = str(pos.get("symbol", "")).upper().strip()
        s = by_sym.get(sym)
        if not s:
            continue
        shares = float(pos.get("shares") or 0)
        avg_price = float(pos.get("avgPrice") or 0)
        if shares <= 0 or avg_price <= 0:
            continue
        close = float(s.get("close") or 0)
        chg = float(s.get("change_pct") or 0)
        score = score_stock(s)
        rsi = float(s.get("rsi14") or 50)
        pos52 = float(s["pos52_pct"]) if has_num(s.get("pos52_pct")) else None
        cost = shares * avg_price
        value = shares * close
        pnl_egp = value - cost
        pnl_pct = ((close - avg_price) / avg_price) * 100.0
        sc = session_scenarios(s, score)
        advice = portfolio_advice(pnl_pct, score, rsi, pos52)
        explain_url = f"{APP_BASE_URL}?explain={sym}"

        lines = [
            f"💼 متابعة محفظتي: {sym} — {s.get('name', sym)} ({date_str})",
            f"الإغلاق: {close:.2f} ج.م ({chg:+.2f}%) | التقييم: {score}/100",
            f"صفقتك: {shares:g} سهم × متوسط {avg_price:.2f} | الصافي: {pnl_egp:+,.0f} ج.م ({pnl_pct:+.2f}%)",
            f"الجلسة القادمة: {sc['leaning']}",
            f"🟢 صعود (بكرة/جلستين): {sc['bull1']:.2f} ← {sc['bull2']:.2f}",
            f"🟡 عرضي (بكرة): {sc['rng_lo']:.2f} – {sc['rng_hi']:.2f}",
            f"🔴 هبوط (بكرة/جلستين): {sc['bear1']:.2f} ← {sc['bear2']:.2f}",
            f"الإدارة: {advice}",
            f"🎬 شرح مرئي تفصيلي (6 شرائح): {explain_url}",
            "تنبيه: سيناريوهات شرطية محسوبة آلياً وليست توقعات مضمونة أو توصية استثمارية.",
        ]
        caption = "\n".join(lines)
        png = build_portfolio_card_png(sym, close, chg, score, avg_price, shares, pnl_egp, pnl_pct, sc)
        sent_ok = False
        if png:
            try:
                send_telegram_photo(token, chat_id, png, caption)
                sent_ok = True
            except Exception as e:
                print(f"sendPhoto failed for portfolio {sym}:", e)
        if not sent_ok:
            send_telegram_text(token, chat_id, caption)
        pf_sent += 1

        # Optional Egyptian Arabic voice note (non-fatal)
        pnl_word = "كسبان" if pnl_egp >= 0 else "خسران"
        voice_txt = f"متابعة محفظتك لسهم {s.get('name', sym)}. الإغلاق {close:.2f} جنيه. إنت {pnl_word} حوالي {abs(pnl_egp):.0f} جنيه، يعني {abs(pnl_pct):.2f} في المية. الجلسة القادمة: {sc['leaning']}. لو صعد ممكن يوصل {sc['bull1']:.2f} ثم {sc['bull2']:.2f}، ولو عرضي بين {sc['rng_lo']:.2f} و{sc['rng_hi']:.2f}، ولو هبط ممكن يختبر {sc['bear1']:.2f} ثم {sc['bear2']:.2f}. النصيحة: {advice}"
        mp3 = build_voice_mp3(voice_txt)
        if mp3:
            try:
                Path("audio").mkdir(exist_ok=True)
                (Path("audio") / f"{sym}.mp3").write_bytes(mp3)
            except Exception as e:
                print(f"Saving audio/{sym}.mp3 failed:", e)
            try:
                send_telegram_audio(token, chat_id, mp3, f"محفظتي {sym} ({date_str})")
            except Exception as e:
                print(f"sendAudio failed for portfolio {sym}:", e)

    print(f"Sent Telegram reports: watchlist={wl_sent}, portfolio={pf_sent}.")


if __name__ == "__main__":
    main()
