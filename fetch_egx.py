import json
import re
import urllib.request
from datetime import datetime, timezone
from html.parser import HTMLParser
import pandas as pd
import yfinance as yf

# قائمة احتياطية في حال تعذر الوصول لمسح TradingView مؤقتاً
FALLBACK_EGX_TICKERS = [
    ("COMI.CA", "البنك التجاري الدولي (CIB)"),
    ("ETEL.CA", "المصرية للاتصالات"),
    ("SWDY.CA", "السويدي إليكتريك"),
    ("TMGH.CA", "مجموعة طلعت مصطفى"),
    ("FWRY.CA", "فوري"),
    ("ABUK.CA", "أبو قير للأسمدة"),
    ("ADIB.CA", "مصرف أبوظبي الإسلامي - مصر"),
    ("EMFD.CA", "إعمار مصر"),
    ("EFIH.CA", "إي فاينانس"),
    ("HDBK.CA", "بنك التعمير والإسكان"),
    ("CIEB.CA", "كريدي أجريكول مصر"),
    ("EFID.CA", "إيديتا للصناعات الغذائية"),
    ("OCDI.CA", "سوديك"),
    ("RAYA.CA", "راية القابضة"),
    ("AMOC.CA", "أموك"),
    ("ALCN.CA", "الإسكندرية لتداول الحاويات"),
    ("PHAR.CA", "إيبيكو للأدوية"),
    ("MTIE.CA", "إم إم جروب"),
    ("OLFI.CA", "عبور لاند"),
    ("CICH.CA", "سي آي كابيتال"),
    ("ORAS.CA", "أوراسكوم كونستراكشون"),
    ("CCAP.CA", "القلعة للاستثمارات"),
    ("GBCO.CA", "جي بي كورب"),
    ("JUFO.CA", "جهينة للصناعات الغذائية"),
    ("RMDA.CA", "راميدا"),
]

# العملات الرئيسية مقابل الجنيه المصري
CURRENCY_TICKERS = [
    ("EGP=X", "USD", "الدولار الأمريكي"),
    ("EUREGP=X", "EUR", "اليورو"),
    ("GBPEGP=X", "GBP", "الجنيه الإسترليني"),
    ("SAREGP=X", "SAR", "الريال السعودي"),
    ("AEDEGP=X", "AED", "الدرهم الإماراتي"),
    ("KWDEGP=X", "KWD", "الدينار الكويتي"),
]

# المعادن النفيسة العالمية (بالدولار للأونصة)
METAL_TICKERS = [
    ("GC=F", "GOLD", "الذهب العالمي (الأونصة)"),
    ("SI=F", "SILVER", "الفضة العالمية (الأونصة)"),
]

TROY_OUNCE_GRAMS = 31.1035
EGX_INVESTORS_URL = "https://www.egx.com.eg/en/InvestorsTypePieChart.aspx"


def safe_float(v):
    try:
        if v is None:
            return None
        f = float(v)
        if f != f:  # NaN
            return None
        return f
    except Exception:
        return None


def safe_round(v, digits=2):
    f = safe_float(v)
    return round(f, digits) if f is not None else None


def compute_fibonacci(high_v, low_v):
    h, l = safe_float(high_v), safe_float(low_v)
    if h is None or l is None or h <= l or l <= 0:
        return None
    diff = h - l
    return {
        "high": round(h, 2),
        "low": round(l, 2),
        "r236": round(h - diff * 0.236, 2),
        "r382": round(h - diff * 0.382, 2),
        "r500": round(h - diff * 0.500, 2),
        "r618": round(h - diff * 0.618, 2),
        "r786": round(h - diff * 0.786, 2),
    }


def compute_session_pressure(close_f, high_v, low_v, chg_f):
    """تقدير ضغط الشراء مقابل البيع من مكان إغلاق السهم في نطاق الجلسة (ليس دفتر أوامر لحظي)."""
    h, l = safe_float(high_v), safe_float(low_v)
    if h is not None and l is not None and h > l:
        pos = (close_f - l) / (h - l)
        buy_pct = max(5.0, min(95.0, pos * 100.0))
        return round(buy_pct, 1), round(100.0 - buy_pct, 1)
    # احتياطي بسيط لو الـ high == low في الجلسة
    if chg_f > 0.5:
        return 68.0, 32.0
    if chg_f < -0.5:
        return 32.0, 68.0
    return 50.0, 50.0


def compute_pos52(close_f, high52_v, low52_v):
    h, l = safe_float(high52_v), safe_float(low52_v)
    if h is None or l is None or h <= l or l <= 0:
        return None
    pct = ((close_f - l) / (h - l)) * 100.0
    return round(max(0.0, min(100.0, pct)), 1)


def fetch_all_egx_from_tradingview():
    """سحب جميع أسهم البورصة المصرية تلقائياً من ماسح TradingView."""
    url = "https://scanner.tradingview.com/egypt/scan"
    payload = {
        "filter": [{"left": "exchange", "operation": "equal", "right": "EGX"}],
        "options": {"lang": "ar"},
        "markets": ["egypt"],
        "columns": [
            "name",
            "description",
            "close",
            "change",
            "volume",
            "SMA20",
            "SMA50",
            "SMA100",
            "SMA200",
            "RSI",
            "relative_volume_10d_calc",
            "High.3M",
            "Low.3M",
            "sector",
            "price_earnings_ttm",
            "earnings_per_share_basic_ttm",
            "return_on_equity",
            "debt_to_equity",
            "market_cap_basic",
            "open",
            "high",
            "low",
            "MACD.macd",
            "MACD.signal",
            "price_52_week_high",
            "price_52_week_low",
        ],
        "sort": {"sortBy": "volume", "sortOrder": "desc"},
        "range": [0, 500],
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "User-Agent": "Mozilla/5.0",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        raw = json.loads(resp.read().decode("utf-8"))

    today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    stocks = []
    for row in raw.get("data", []):
        d = row.get("d") or []
        if len(d) < 13:
            continue
        sym, desc, close_v, chg_v, vol_v, sma20_v, sma50_v, sma100_v, sma200_v, rsi_v, rel_vol_v, high3m_v, low3m_v = d[:13]
        sector_v = d[13] if len(d) > 13 else None
        pe_v = d[14] if len(d) > 14 else None
        eps_v = d[15] if len(d) > 15 else None
        roe_v = d[16] if len(d) > 16 else None
        debt_eq_v = d[17] if len(d) > 17 else None
        mcap_v = d[18] if len(d) > 18 else None
        open_v = d[19] if len(d) > 19 else None
        high_v = d[20] if len(d) > 20 else None
        low_v = d[21] if len(d) > 21 else None
        macd_v = d[22] if len(d) > 22 else None
        macd_sig_v = d[23] if len(d) > 23 else None
        high52_v = d[24] if len(d) > 24 else None
        low52_v = d[25] if len(d) > 25 else None

        if close_v is None:
            continue
        close_f = float(close_v)
        chg_f = float(chg_v) if chg_v is not None else 0.0
        vol_i = int(vol_v) if vol_v is not None else 0
        sma20_f = float(sma20_v) if sma20_v is not None else close_f
        sma50_f = safe_float(sma50_v)
        sma100_f = safe_float(sma100_v)
        sma200_f = safe_float(sma200_v)
        rsi_f = float(rsi_v) if rsi_v is not None else 50.0
        vr_f = float(rel_vol_v) if rel_vol_v is not None else 0.0
        macd_f = safe_float(macd_v)
        macd_sig_f = safe_float(macd_sig_v)
        macd_bull = (macd_f > macd_sig_f) if (macd_f is not None and macd_sig_f is not None) else None
        golden_cross = (sma50_f > sma200_f) if (sma50_f is not None and sma200_f is not None) else False
        traded_val = round(close_f * vol_i, 0)
        buy_pct, sell_pct = compute_session_pressure(close_f, high_v, low_v, chg_f)

        stocks.append({
            "symbol": str(sym),
            "name": str(desc or sym),
            "tradingview_symbol": f"EGX:{sym}",
            "date": today_str,
            "open": safe_round(open_v, 2),
            "high": safe_round(high_v, 2),
            "low": safe_round(low_v, 2),
            "close": round(close_f, 2),
            "change_pct": round(chg_f, 2),
            "volume": vol_i,
            "traded_value": traded_val,
            "buy_pressure_pct": buy_pct,
            "sell_pressure_pct": sell_pct,
            "sma20": round(sma20_f, 2),
            "sma50": round(sma50_f, 2) if sma50_f is not None else None,
            "sma100": round(sma100_f, 2) if sma100_f is not None else None,
            "sma200": round(sma200_f, 2) if sma200_f is not None else None,
            "rsi14": round(rsi_f, 2),
            "vol_ratio": round(vr_f, 2),
            "macd": round(macd_f, 3) if macd_f is not None else None,
            "macd_signal": round(macd_sig_f, 3) if macd_sig_f is not None else None,
            "high52": safe_round(high52_v, 2),
            "low52": safe_round(low52_v, 2),
            "pos52_pct": compute_pos52(close_f, high52_v, low52_v),
            "fib": compute_fibonacci(high3m_v, low3m_v),
            "sector": str(sector_v) if sector_v else None,
            "pe": safe_round(pe_v, 2),
            "eps": safe_round(eps_v, 2),
            "roe": safe_round(roe_v, 2),
            "debt_eq": safe_round(debt_eq_v, 2),
            "mcap": safe_round(mcap_v, 0),
            "signals": {
                "above_sma20": close_f > sma20_f,
                "above_sma50": (close_f > sma50_f) if sma50_f is not None else False,
                "above_sma100": (close_f > sma100_f) if sma100_f is not None else False,
                "above_sma200": (close_f > sma200_f) if sma200_f is not None else False,
                "golden_cross": golden_cross,
                "macd_bullish": bool(macd_bull) if macd_bull is not None else False,
                "rsi_oversold": rsi_f < 30,
                "rsi_overbought": rsi_f > 70,
                "high_volume": vr_f >= 1.5,
            },
        })
    return stocks


def compute_rsi(s, period=14):
    d = s.diff()
    g = d.clip(lower=0).rolling(period).mean()
    l = (-d.clip(upper=0)).rolling(period).mean()
    rs = g / l.replace(0, float("nan"))
    v = (100 - (100 / (1 + rs))).iloc[-1]
    return round(float(v), 2) if pd.notna(v) else 50.0


def fetch_fallback_yfinance():
    tickers = [t[0] for t in FALLBACK_EGX_TICKERS]
    names = dict(FALLBACK_EGX_TICKERS)
    data = yf.download(
        tickers=tickers,
        period="1y",
        interval="1d",
        group_by="ticker",
        auto_adjust=False,
        progress=False,
    )
    stocks = []
    for t in tickers:
        try:
            df = data[t].dropna()
            if len(df) < 2:
                continue
            latest, prev = df.iloc[-1], df.iloc[-2]
            c, pc = float(latest["Close"]), float(prev["Close"])
            o = float(latest["Open"]) if "Open" in latest else c
            h_day = float(latest["High"]) if "High" in latest else c
            l_day = float(latest["Low"]) if "Low" in latest else c
            chg = ((c - pc) / pc) * 100 if pc else 0.0
            sma20 = float(df["Close"].tail(20).mean())
            sma50 = float(df["Close"].tail(50).mean()) if len(df) >= 50 else None
            sma100 = float(df["Close"].tail(100).mean()) if len(df) >= 100 else None
            sma200 = float(df["Close"].tail(200).mean()) if len(df) >= 200 else None
            ema12 = df["Close"].ewm(span=12, adjust=False).mean()
            ema26 = df["Close"].ewm(span=26, adjust=False).mean()
            macd_line = ema12 - ema26
            macd_sig_line = macd_line.ewm(span=9, adjust=False).mean()
            macd_f = float(macd_line.iloc[-1])
            macd_sig_f = float(macd_sig_line.iloc[-1])
            avg_v = float(df["Volume"].tail(20).mean())
            vol = int(latest["Volume"])
            vr = (vol / avg_v) if avg_v > 0 else 0.0
            rsi = compute_rsi(df["Close"], 14)
            win = df.tail(63)
            h3m = float(win["High"].max()) if "High" in win else float(win["Close"].max())
            l3m = float(win["Low"].min()) if "Low" in win else float(win["Close"].min())
            h52 = float(df["High"].max()) if "High" in df else float(df["Close"].max())
            l52 = float(df["Low"].min()) if "Low" in df else float(df["Close"].min())
            buy_pct, sell_pct = compute_session_pressure(c, h_day, l_day, chg)
            sym = t.replace(".CA", "")
            stocks.append({
                "symbol": sym,
                "name": names.get(t, sym),
                "tradingview_symbol": f"EGX:{sym}",
                "date": df.index[-1].strftime("%Y-%m-%d"),
                "open": round(o, 2),
                "high": round(h_day, 2),
                "low": round(l_day, 2),
                "close": round(c, 2),
                "change_pct": round(chg, 2),
                "volume": vol,
                "traded_value": round(c * vol, 0),
                "buy_pressure_pct": buy_pct,
                "sell_pressure_pct": sell_pct,
                "sma20": round(sma20, 2),
                "sma50": round(sma50, 2) if sma50 is not None else None,
                "sma100": round(sma100, 2) if sma100 is not None else None,
                "sma200": round(sma200, 2) if sma200 is not None else None,
                "rsi14": rsi,
                "vol_ratio": round(vr, 2),
                "macd": round(macd_f, 3),
                "macd_signal": round(macd_sig_f, 3),
                "high52": round(h52, 2),
                "low52": round(l52, 2),
                "pos52_pct": compute_pos52(c, h52, l52),
                "fib": compute_fibonacci(h3m, l3m),
                "sector": None,
                "pe": None,
                "eps": None,
                "roe": None,
                "debt_eq": None,
                "mcap": None,
                "signals": {
                    "above_sma20": c > sma20,
                    "above_sma50": (c > sma50) if sma50 is not None else False,
                    "above_sma100": (c > sma100) if sma100 is not None else False,
                    "above_sma200": (c > sma200) if sma200 is not None else False,
                    "golden_cross": (sma50 > sma200) if (sma50 is not None and sma200 is not None) else False,
                    "macd_bullish": macd_f > macd_sig_f,
                    "rsi_oversold": rsi < 30,
                    "rsi_overbought": rsi > 70,
                    "high_volume": vr >= 1.5,
                },
            })
        except Exception as e:
            print(f"Fallback error {t}: {e}")
    return stocks


class _TableParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.rows = []
        self._in_cell = False
        self._cur_row = None
        self._cur_cell = []

    def handle_starttag(self, tag, attrs):
        t = tag.lower()
        if t == "tr":
            self._cur_row = []
        elif t in ("td", "th") and self._cur_row is not None:
            self._in_cell = True
            self._cur_cell = []

    def handle_data(self, data):
        if self._in_cell:
            self._cur_cell.append(data)

    def handle_endtag(self, tag):
        t = tag.lower()
        if t in ("td", "th") and self._in_cell:
            txt = " ".join("".join(self._cur_cell).split())
            self._cur_row.append(txt)
            self._in_cell = False
            self._cur_cell = []
        elif t == "tr" and self._cur_row is not None:
            if any(self._cur_row):
                self.rows.append(self._cur_row)
            self._cur_row = None


def _parse_money(text):
    if not text:
        return None
    cleaned = re.sub(r"[^\d.\-]", "", text.replace(",", ""))
    if cleaned in ("", "-", "."):
        return None
    try:
        return float(cleaned)
    except Exception:
        return None


def fetch_egx_investors_summary():
    """محاولة آمنة لسحب تعاملات المصريين والعرب والأجانب (والأفراد/المؤسسات) من موقع البورصة المصرية."""
    base = {
        "available": False,
        "source_url": EGX_INVESTORS_URL,
        "categories": [],
        "note": "تعذر سحب جدول تعاملات المستثمرين آلياً من موقع البورصة المصرية اليوم. استخدم الرابط الرسمي أدناه للاطلاع المباشر.",
    }
    try:
        req = urllib.request.Request(
            EGX_INVESTORS_URL,
            headers={
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
                "Accept-Language": "en-US,en;q=0.9,ar;q=0.8",
            },
        )
        with urllib.request.urlopen(req, timeout=12) as resp:
            html = resp.read().decode("utf-8", errors="ignore")

        parser = _TableParser()
        parser.feed(html)

        label_map = {
            "egyptians": "المصريين",
            "egyptian": "المصريين",
            "arab": "العرب",
            "arabs": "العرب",
            "non-arab foreigners": "الأجانب غير العرب",
            "foreigners": "الأجانب",
            "individuals": "الأفراد",
            "retail": "الأفراد",
            "institutions": "المؤسسات",
        }

        found = []
        seen = set()
        for row in parser.rows:
            if len(row) < 3:
                continue
            key = row[0].strip().lower()
            matched_ar = None
            for k, v in label_map.items():
                if k in key:
                    matched_ar = v
                    break
            if not matched_ar or matched_ar in seen:
                continue
            nums = [n for n in (_parse_money(c) for c in row[1:]) if n is not None]
            if len(nums) >= 2:
                buy_v, sell_v = nums[0], nums[1]
                net_v = nums[2] if len(nums) >= 3 else (buy_v - sell_v)
                seen.add(matched_ar)
                found.append({
                    "label": matched_ar,
                    "buy": round(buy_v, 0),
                    "sell": round(sell_v, 0),
                    "net": round(net_v, 0),
                })

        if found:
            return {
                "available": True,
                "source_url": EGX_INVESTORS_URL,
                "categories": found,
                "note": "بيانات منشورة على الموقع الرسمي للبورصة المصرية (قد تعكس آخر فترة منشورة على الصفحة).",
            }
        return base
    except Exception as e:
        print(f"EGX investors summary skipped: {e}")
        return base


def build_market_report(indices, stocks, investors):
    adv = sum(1 for s in stocks if (s.get("change_pct") or 0) > 0.15)
    dec = sum(1 for s in stocks if (s.get("change_pct") or 0) < -0.15)
    unch = len(stocks) - adv - dec
    total_val = round(sum(float(s.get("traded_value") or 0) for s in stocks), 0)

    egx30_chg = 0.0
    for idx in indices:
        if idx.get("symbol") == "EGX30":
            egx30_chg = float(idx.get("change_pct") or 0)
            break

    if egx30_chg >= 0.45 or (adv > dec * 1.25 and egx30_chg >= 0):
        status, status_ar = "rising", "صعود"
    elif egx30_chg <= -0.45 or (dec > adv * 1.25 and egx30_chg <= 0):
        status, status_ar = "falling", "هبوط"
    else:
        status, status_ar = "stable", "مستقر / عرضي"

    sec_map = {}
    for s in stocks:
        sec = s.get("sector") or "غير مصنف"
        item = sec_map.setdefault(sec, {"sector": sec, "count": 0, "sum_chg": 0.0, "traded_value": 0.0})
        item["count"] += 1
        item["sum_chg"] += float(s.get("change_pct") or 0)
        item["traded_value"] += float(s.get("traded_value") or 0)

    sectors_list = []
    for item in sec_map.values():
        if item["sector"] == "غير مصنف" and len(sec_map) > 1:
            continue
        sectors_list.append({
            "sector": item["sector"],
            "count": item["count"],
            "avg_change_pct": round(item["sum_chg"] / max(1, item["count"]), 2),
            "traded_value": round(item["traded_value"], 0),
        })
    sectors_list.sort(key=lambda x: x["traded_value"], reverse=True)

    return {
        "status": status,
        "status_ar": status_ar,
        "advancers": adv,
        "decliners": dec,
        "unchanged": unch,
        "egx30_change_pct": round(egx30_chg, 2),
        "total_traded_value": total_val,
        "top_sectors": sectors_list[:8],
        "investors": investors,
    }


def fetch_simple_quote(ticker):
    try:
        df = yf.download(tickers=ticker, period="5d", interval="1d", auto_adjust=False, progress=False)
        if df is None or len(df) == 0:
            return None
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.get_level_values(0)
        df = df.dropna(subset=["Close"])
        if len(df) == 0:
            return None
        latest = df.iloc[-1]
        prev = df.iloc[-2] if len(df) >= 2 else latest
        c = float(latest["Close"])
        pc = float(prev["Close"])
        chg = ((c - pc) / pc) * 100 if pc else 0.0
        return {
            "price": round(c, 4),
            "change_pct": round(chg, 2),
            "date": df.index[-1].strftime("%Y-%m-%d"),
        }
    except Exception as e:
        print(f"Quote error {ticker}: {e}")
        return None


def fetch_egx_indices():
    """سحب مؤشرات البورصة المصرية: EGX30 و EGX70 EWI و EGX100 EWI."""
    url = "https://scanner.tradingview.com/egypt/scan"
    payload = {
        "symbols": {
            "tickers": ["EGX:EGX30", "EGX:EGX70EWI", "EGX:EGX100EWI"],
            "query": {"types": []},
        },
        "columns": ["name", "description", "close", "change"],
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "User-Agent": "Mozilla/5.0"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        raw = json.loads(resp.read().decode("utf-8"))

    labels = {
        "EGX30": "EGX 30",
        "EGX70EWI": "EGX 70",
        "EGX100EWI": "EGX 100",
    }
    today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    indices = []
    for row in raw.get("data", []):
        d = row.get("d") or []
        if len(d) < 4 or d[2] is None:
            continue
        sym, desc, close_v, chg_v = d[:4]
        indices.append({
            "symbol": str(sym),
            "label": labels.get(str(sym), str(sym)),
            "name": str(desc or sym),
            "value": round(float(close_v), 2),
            "change_pct": round(float(chg_v), 2) if chg_v is not None else 0.0,
            "date": today_str,
        })
    return indices


def fetch_all():
    # 1) سحب جميع أسهم البورصة المصرية من TradingView (أو قائمة احتياطية إن فشل)
    source = "TradingView Scanner"
    try:
        stocks = fetch_all_egx_from_tradingview()
        if not stocks:
            raise RuntimeError("Empty TradingView response")
    except Exception as e:
        print(f"TradingView scan failed ({e}), switching to yfinance fallback...")
        source = "Yahoo Finance (fallback)"
        stocks = fetch_fallback_yfinance()

    # 2) سحب العملات مقابل الجنيه المصري
    currencies = []
    usd_egp = 0.0
    for ticker, code, label in CURRENCY_TICKERS:
        q = fetch_simple_quote(ticker)
        if q:
            if code == "USD":
                usd_egp = q["price"]
            currencies.append({
                "code": code,
                "pair": f"{code}/EGP",
                "name": label,
                "rate": round(q["price"], 2),
                "change_pct": q["change_pct"],
                "date": q["date"],
            })

    # 3) سحب الذهب والفضة وحساب السعر المرجعي للجرام بالجنيه المصري
    metals = []
    for ticker, code, label in METAL_TICKERS:
        q = fetch_simple_quote(ticker)
        if not q:
            continue
        oz_usd = q["price"]
        item = {
            "code": code,
            "name": label,
            "ounce_usd": round(oz_usd, 2),
            "change_pct": q["change_pct"],
            "date": q["date"],
        }
        if usd_egp > 0:
            gram_24_egp = (oz_usd * usd_egp) / TROY_OUNCE_GRAMS
            item["gram_egp"] = round(gram_24_egp, 2)
            if code == "GOLD":
                item["karat_24_egp"] = round(gram_24_egp, 2)
                item["karat_21_egp"] = round(gram_24_egp * (21 / 24), 2)
                item["karat_18_egp"] = round(gram_24_egp * (18 / 24), 2)
        metals.append(item)

    # 4) سحب مؤشرات البورصة المصرية (30 و70 و100)
    indices = []
    try:
        indices = fetch_egx_indices()
    except Exception as e:
        print(f"Indices error: {e}")

    # 5) تقرير السوق + محاولة آمنة لجلب تعاملات المصريين/العرب/الأجانب
    investors = fetch_egx_investors_summary()
    market_report = build_market_report(indices, stocks, investors)

    out = {
        "market": "EGX",
        "source": source,
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "count": len(stocks),
        "indices": indices,
        "market_report": market_report,
        "stocks": stocks,
        "currencies": currencies,
        "metals": metals,
    }

    with open("egx_prices.json", "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)

    print(f"Saved {len(indices)} indices, {len(stocks)} stocks ({source}), {len(currencies)} currencies, {len(metals)} metals | investors_ok={investors['available']}")


fetch_all()
