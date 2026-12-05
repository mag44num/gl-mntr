"""Iz sirovih CSV podataka pravi JSON za dashboard i analizu formule.

docs/data/latest.json   – trenutno stanje: gdje je najjeftinije po klasi
docs/data/series.json   – vremenske serije premije nad spotom
docs/data/analysis.json – procjena formule po prodavnici i klasi
"""
import glob
import json
import os

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "docs", "data")
SHOPS = ["tavex", "gaga", "goldenspace", "zlataraas"]
SLOT = pd.Timedelta(minutes=15)
FULL_DAYS = 30          # zadnjih 30 dana u punoj rezoluciji, starije po satu
MIN_N_LAG = 300         # minimum tačaka za analizu kašnjenja (~3 dana)
MAX_LAG = 8             # do 2 sata unazad


def load():
    pf = sorted(glob.glob(os.path.join(ROOT, "data/prices/*/*/*.csv")))
    sf = sorted(glob.glob(os.path.join(ROOT, "data/spot/*/*.csv")))
    if not pf or not sf:
        return None, None
    p = pd.concat([pd.read_csv(f) for f in pf], ignore_index=True)
    s = pd.concat([pd.read_csv(f) for f in sf], ignore_index=True)
    for d in (p, s):
        d["ts"] = pd.to_datetime(d["ts"], utc=True)
    s = s.dropna(subset=["rsd_g"]).drop_duplicates("ts", keep="last").sort_values("ts")
    p = p.drop_duplicates(["ts", "shop", "pid"], keep="last")
    return p, s


BRAND_ORDER = {"argor": 0, "valcambi": 1}
BRAND_LABEL = {"argor": "Argor-Heraeus", "valcambi": "Valcambi"}


def cls_sort_key(c):
    b, _, c = c.rpartition(":")
    return (BRAND_ORDER.get(b, 9),) + _sort_key(c)


def _sort_key(c):
    kind, _, w = c.partition("-")
    order = {"bar": 0, "coin": 1, "pack": 2}.get(kind, 3)
    try:
        if w.endswith("oz"):
            a = w[:-2]
            g = eval(a) * 31.1035 if "/" in a else float(a or 1) * 31.1035  # noqa: S307
        elif "x" in w:
            q, gg = w.rstrip("g").split("x")
            g = float(q) * float(gg)
        else:
            g = float(w.rstrip("g"))
    except Exception:  # noqa: BLE001
        g = 9e9
    return (order, g)


LABELS = {"coin-dukat1": "Dukat (1)", "coin-dukat4": "Dukat (4, veliki)",
          "coin-20fr": "20 franaka", "coin-100kruna": "100 kruna"}


def label(c):
    b, _, c = c.rpartition(":")
    base = _label(c)
    return f"{BRAND_LABEL.get(b, b)} {base}".strip() if b else base


def _label(c):
    if c in LABELS:
        return LABELS[c]
    kind, _, w = c.partition("-")
    w = w.replace(".", ",").replace("g", " g").replace("oz", " oz").replace("1000 g", "1 kg")
    if kind == "bar":
        return w
    k = {"coin": "kovanica", "pack": "paket"}.get(kind, kind)
    return f"{k} {w}"


def f(x, nd=4):
    if x is None or (isinstance(x, float) and not np.isfinite(x)):
        return None
    return round(float(x), nd)


def per_class(p, s):
    """Po (ts, prodavnica, klasa): najniža prodajna i najviša otkupna (među brendovima)."""
    p = p[p["sell"] > 0]
    g = p.groupby(["ts", "shop", "cls"]).agg(
        sell=("sell", "min"), buy=("buy", "max"), fine_g=("fine_g", "first"),
        kind=("kind", "first"), in_stock=("in_stock", "max")).reset_index()
    g = g.merge(s[["ts", "rsd_g"]], on="ts", how="inner")
    g["prem"] = g["sell"] / (g["rsd_g"] * g["fine_g"]) - 1
    g["bprem"] = g["buy"] / (g["rsd_g"] * g["fine_g"]) - 1
    g["spread"] = 1 - g["buy"] / g["sell"]
    return g


def build_latest(g, s, p):
    t = g["ts"].max()
    sp = s[s["ts"] == t].iloc[0]
    cur = g[g["ts"] == t]
    # Ako neka prodavnica fali u zadnjem slotu, uzmi njenu zadnju vrijednost (max 2h staru)
    for shop in SHOPS:
        if shop not in set(cur["shop"]):
            prev = g[(g["shop"] == shop) & (g["ts"] >= t - pd.Timedelta(hours=2))]
            if len(prev):
                cur = pd.concat([cur, prev[prev["ts"] == prev["ts"].max()]])
    rows = []
    for c in sorted(cur["cls"].unique(), key=cls_sort_key):
        sub = cur[cur["cls"] == c]
        shops = {}
        for _, r in sub.iterrows():
            shops[r["shop"]] = dict(sell=int(r["sell"]), buy=None if pd.isna(r["buy"]) else int(r["buy"]),
                                    per_g=f(r["sell"] / r["fine_g"], 0), prem=f(r["prem"]),
                                    spread=f(r["spread"]), in_stock=int(r["in_stock"]),
                                    ts=r["ts"].strftime("%Y-%m-%dT%H:%MZ"))
        best = min(shops, key=lambda k: shops[k]["sell"])
        buys = {k: v["buy"] for k, v in shops.items() if v["buy"]}
        best_buy = max(buys, key=buys.get) if buys else None
        rt = (1 - shops[best_buy]["buy"] / shops[best]["sell"]) if best_buy else None
        rows.append(dict(cls=c, brand=c.rpartition(":")[0], label=label(c), fine_g=f(sub["fine_g"].iloc[0], 3),
                         n_shops=len(shops), shops=shops, best=best, best_buy=best_buy,
                         round_trip=f(rt)))
    names = (p[p["ts"] == p["ts"].max()].groupby(["shop", "cls"])["name"]
             .apply(lambda x: sorted(set(x))).reset_index())
    prod = {f"{r.shop}|{r.cls}": r.name for r in names.itertuples()}
    return dict(ts=t.strftime("%Y-%m-%dT%H:%MZ"),
                spot=dict(xau_usd=f(sp["xau_usd"], 2), xau_eur=f(sp["xau_eur"], 2),
                          eurusd=f(sp["eurusd"], 5), eurrsd=f(sp["eurrsd"], 4),
                          rsd_g=f(sp["rsd_g"], 1), src=sp.get("src_xau")),
                rows=rows, products=prod)


def build_series(g, s):
    common = [c for c, n in g.groupby("cls")["shop"].nunique().items() if n >= 2]
    common = sorted(common, key=cls_sort_key)
    t_max = s["ts"].max()
    cut = t_max - pd.Timedelta(days=FULL_DAYS)
    sp = s.set_index("ts")["rsd_g"]
    old = sp[sp.index < cut].resample("1h").mean().dropna()
    new = sp[sp.index >= cut]
    spot = pd.concat([old, new])
    idx = spot.index
    out = dict(t=[int(x.timestamp() * 1000) for x in idx], spot=[f(v, 3) for v in spot.values],
               cls={}, buy={}, labels={c: label(c) for c in common},
               fine={c: f(g.loc[g["cls"] == c, "fine_g"].iloc[0], 4) for c in common})
    def ser_of(sub):
        ser = pd.concat([sub[sub.index < cut].resample("1h").mean(), sub[sub.index >= cut]])
        return ser[~ser.index.duplicated()].reindex(idx)

    for c in common:
        out["cls"][c], out["buy"][c] = {}, {}
        for shop in SHOPS:
            sub = g[(g["cls"] == c) & (g["shop"] == shop)].set_index("ts")
            if sub.empty:
                continue
            out["cls"][c][shop] = [f(v * 100, 4) for v in ser_of(sub["prem"]).values]
            out["buy"][c][shop] = [f(v * 100, 4) for v in ser_of(sub["bprem"]).values]
    return out


def lag_asym(sell, spot):
    """Regresija Δlog(prodajna) na pozitivne i negativne Δlog(spot) sa kašnjenjima 0..MAX_LAG.
    Vraća koliki dio promjene spota se prenese u cijenu (posebno za rast i pad)."""
    df = pd.DataFrame({"y": np.log(sell), "x": np.log(spot)}).asfreq(SLOT)
    dy, dx = df["y"].diff(), df["x"].diff()
    X = {}
    for k in range(MAX_LAG + 1):
        X[f"u{k}"] = dx.clip(lower=0).shift(k)
        X[f"d{k}"] = dx.clip(upper=0).shift(k)
    X = pd.DataFrame(X)
    m = pd.concat([dy.rename("y"), X], axis=1).dropna()
    m = m[(m.drop(columns="y") != 0).any(axis=1) | (m["y"] != 0)]
    if len(m) < MIN_N_LAG:
        return None
    A = np.column_stack([m.drop(columns="y").values, np.ones(len(m))])
    coef, *_ = np.linalg.lstsq(A, m["y"].values, rcond=None)
    cu = np.cumsum(coef[0:2 * (MAX_LAG + 1):2])
    cd = np.cumsum(coef[1:2 * (MAX_LAG + 1):2])

    def half(cum):
        tot = cum[-1]
        if tot <= 0.05:
            return None
        return int(np.argmax(cum >= 0.5 * tot)) * 15

    # Učestalost promjene cijene
    ch = (df["y"].diff().dropna() != 0).mean()
    return dict(n=len(m), pass_up_1h=f(cu[3]), pass_up_2h=f(cu[-1]),
                pass_down_1h=f(cd[3]), pass_down_2h=f(cd[-1]),
                half_up_min=half(cu), half_down_min=half(cd), change_share=f(ch))


def build_analysis(g, s):
    sp = s.set_index("ts")["rsd_g"].asfreq(SLOT)
    ch1 = sp.pct_change(4, fill_method=None)      # promjena spota zadnjih 1h
    ch24 = sp.pct_change(96, fill_method=None)    # zadnjih 24h
    tr = pd.DataFrame({"ch1": ch1, "ch24": ch24})
    res = []
    for (shop, c), sub in g.groupby(["shop", "cls"]):
        sub = sub.sort_values("ts").set_index("ts")
        n = len(sub)
        if n < 8:
            continue
        x, y = sub["rsd_g"].values, (sub["sell"] / sub["fine_g"]).values
        a = b = r2 = None
        if n >= 20 and np.ptp(x) > 0:
            a, b = np.polyfit(x, y, 1)
            yhat = a * x + b
            r2 = 1 - ((y - yhat) ** 2).sum() / max(((y - y.mean()) ** 2).sum(), 1e-9)
        j = sub.join(tr, how="left")

        def med(mask):
            v = j.loc[mask, "prem"]
            return (f(v.median()), int(len(v))) if len(v) >= 12 else (None, int(len(v)))

        up1, nu1 = med(j["ch1"] > 0.001)
        dn1, nd1 = med(j["ch1"] < -0.001)
        up24, nu24 = med(j["ch24"] > 0.005)
        dn24, nd24 = med(j["ch24"] < -0.005)
        la = lag_asym(sub["sell"], sp.reindex(sub.index)) if n >= MIN_N_LAG else None
        res.append(dict(
            shop=shop, cls=c, label=label(c), n=n,
            days=f((sub.index.max() - sub.index.min()) / pd.Timedelta(days=1), 1),
            prem_med=f(sub["prem"].median()), prem_p10=f(sub["prem"].quantile(0.1)),
            prem_p90=f(sub["prem"].quantile(0.9)), bprem_med=f(sub["bprem"].median()),
            spread_med=f(sub["spread"].median()),
            a=f(a, 5), b=f(b, 1), r2=f(r2),
            trend=dict(up1h=up1, down1h=dn1, n_up1h=nu1, n_down1h=nd1,
                       up24h=up24, down24h=dn24, n_up24h=nu24, n_down24h=nd24),
            lag=la))
    res.sort(key=lambda r: (cls_sort_key(r["cls"]), r["shop"]))
    span = (s["ts"].max() - s["ts"].min()) / pd.Timedelta(days=1)
    return dict(span_days=f(span, 1), n_slots=int(len(s)), rows=res,
                from_=s["ts"].min().strftime("%Y-%m-%dT%H:%MZ"),
                to=s["ts"].max().strftime("%Y-%m-%dT%H:%MZ"))


def main():
    p, s = load()
    os.makedirs(OUT, exist_ok=True)
    if p is None:
        print("nema podataka")
        return
    g = per_class(p, s)
    for name, obj in (("latest", build_latest(g, s, p)), ("series", build_series(g, s)),
                      ("analysis", build_analysis(g, s))):
        with open(os.path.join(OUT, f"{name}.json"), "w", encoding="utf-8") as fh:
            json.dump(obj, fh, ensure_ascii=False, separators=(",", ":"))
    print("build ok:", len(g), "redova po klasi")


if __name__ == "__main__":
    main()
