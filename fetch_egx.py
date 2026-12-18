import json
import urllib.request
from datetime import datetime, timezone
import pandas as pd
import yfinance as yf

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

CURRENCY_TICKERS = [
    ("EGP=X", "USD", "الدولار الأمريكي"),
    ("EUREGP=X", "EUR", "اليورو"),
    ("GBPEGP=X", "GBP", "الجنيه الإسترليني"),
    ("SAREGP=X", "SAR", "الريال السعودي"),
    ("AEDEGP=X", "AED", "الدرهم الإماراتي"),
    ("KWDEGP=X", "KWD", "الدينار الكويتي"),
]

METAL_TICKERS = [
    ("GC=F", "GOLD", "الذهب العالمي (الأونصة)"),
    ("SI=F", "SILVER", "الفضة العالمية (الأونصة)"),
]

TROY_OUNCE_GRAMS = 31.1035


def fetch_all_egx_from_tradingview():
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
            "RSI",
            "relative_volume_10d_calc",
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
        if len(d) < 8:
            continue
        sym, desc, close_v, chg_v, vol_v, sma20_v, rsi_v, rel_vol_v = d[:8]
        if close_v is None:
            continue
        close_f = float(close_v)
        chg_f = float(chg_v) if chg_v is not None else 0.0
        vol_i = int(vol_v) if vol_v is not None else 0
        sma20_f = float(sma20_v) if sma20_v is not None else close_f
        rsi_f = float(rsi_v) if rsi_v is not None else 50.0
        vr_f = float(rel_vol_v) if rel_vol_v is not None else 0.0

        stocks.append({
            "symbol": str(sym),
            "name": str(desc or sym),
            "tradingview_symbol": f"EGX:{sym}",
            "date": today_str,
            "close": round(close_f, 2),
            "change_pct": round(chg_f, 2),
            "volume": vol_i,
            "sma20": round(sma20_f, 2),
            "rsi14": round(rsi_f, 2),
            "vol_ratio": round(vr_f, 2),
            "signals": {
                "above_sma20": close_f > sma20_f,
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
        period="3mo",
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
            chg = ((c - pc) / pc) * 100 if pc else 0.0
            sma20 = float(df["Close"].tail(20).mean())
            avg_v = float(df["Volume"].tail(20).mean())
            vol = int(latest["Volume"])
            vr = (vol / avg_v) if avg_v > 0 else 0.0
            rsi = compute_rsi(df["Close"], 14)
            sym = t.replace(".CA", "")
            stocks.append({
                "symbol": sym,
                "name": names.get(t, sym),
                "tradingview_symbol": f"EGX:{sym}",
                "date": df.index[-1].strftime("%Y-%m-%d"),
                "close": round(c, 2),
                "change_pct": round(chg, 2),
                "volume": vol,
                "sma20": round(sma20, 2),
                "rsi14": rsi,
                "vol_ratio": round(vr, 2),
                "signals": {
                    "above_sma20": c > sma20,
                    "rsi_oversold": rsi < 30,
                    "rsi_overbought": rsi > 70,
                    "high_volume": vr >= 1.5,
                },
            })
        except Exception as e:
            print(f"Fallback error {t}: {e}")
    return stocks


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
    source = "TradingView Scanner"
    try:
        stocks = fetch_all_egx_from_tradingview()
        if not stocks:
            raise RuntimeError("Empty TradingView response")
    except Exception as e:
        print(f"TradingView scan failed ({e}), switching to yfinance fallback...")
        source = "Yahoo Finance (fallback)"
        stocks = fetch_fallback_yfinance()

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

    indices = []
    try:
        indices = fetch_egx_indices()
    except Exception as e:
        print(f"Indices error: {e}")

    out = {
        "market": "EGX",
        "source": source,
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "count": len(stocks),
        "indices": indices,
        "stocks": stocks,
        "currencies": currencies,
        "metals": metals,
    }

    with open("egx_prices.json", "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)

    print(f"Saved {len(indices)} indices, {len(stocks)} stocks ({source}), {len(currencies)} currencies, {len(metals)} metals")


fetch_all()
