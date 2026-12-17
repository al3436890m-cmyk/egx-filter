
import json
from datetime import datetime, timezone
import pandas as pd
import yfinance as yf

EGX_TICKERS = [
    ("COMI.CA", "CIB"),
    ("ETEL.CA", "المصرية للاتصالات"),
    ("SWDY.CA", "السويدي إليكتريك"),
    ("TMGH.CA", "طلعت مصطفى"),
    ("FWRY.CA", "فوري"),
    ("ABUK.CA", "أبو قير للأسمدة"),
    ("ADIB.CA", "مصرف أبوظبي الإسلامي"),
    ("EMFD.CA", "إعمار مصر"),
    ("EFIH.CA", "إي فاينانس"),
    ("HDBK.CA", "التعمير والإسكان"),
    ("CIEB.CA", "كريدي أجريكول"),
    ("EFID.CA", "إيديتا"),
    ("OCDI.CA", "سوديك"),
    ("RAYA.CA", "راية"),
    ("AMOC.CA", "أموك"),
    ("ALCN.CA", "الإسكندرية للحاويات"),
    ("PHAR.CA", "إيبيكو"),
    ("MTIE.CA", "إم إم جروب"),
    ("OLFI.CA", "عبور لاند"),
    ("CICH.CA", "سي آي كابيتال"),
]

def compute_rsi(s, period=14):
    d = s.diff()
    g = d.clip(lower=0).rolling(period).mean()
    l = (-d.clip(upper=0)).rolling(period).mean()
    rs = g / l.replace(0, float("nan"))
    v = (100 - (100 / (1 + rs))).iloc[-1]
    return round(float(v), 2) if pd.notna(v) else 50.0

def fetch_egx_eod():
    tickers = [t[0] for t in EGX_TICKERS]
    names = dict(EGX_TICKERS)
    data = yf.download(tickers=tickers, period="3mo", interval="1d", group_by="ticker", auto_adjust=False, progress=False)
    results = []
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
            results.append({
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
            print(f"Error {t}: {e}")
    out = {"market": "EGX", "updated_at": datetime.now(timezone.utc).isoformat(), "count": len(results), "stocks": results}
    with open("egx_prices.json", "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    print(f"Saved {len(results)} stocks to egx_prices.json")

fetch_egx_eod()
