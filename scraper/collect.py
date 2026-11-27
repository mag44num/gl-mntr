"""Jedan krug prikupljanja: cijene iz tri prodavnice + spot + kurs.

Upisuje u:
  data/prices/YYYY/MM/DD.csv  (jedan red po proizvodu i prodavnici)
  data/spot/YYYY/MM.csv       (jedan red po krugu)
Vrijeme je UTC, zaokruženo na 15-minutni slot, da se serije poklapaju.
"""
import csv
import json
import os
import re
import sys
import time
from datetime import datetime, timezone

import requests
from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from products import OZ, classify  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")
S = requests.Session()
S.headers.update({"User-Agent": UA, "Accept-Language": "sr,en;q=0.8"})

PRICE_COLS = ["ts", "shop", "pid", "name", "brand", "kind", "cls", "fine_g",
              "sell", "buy", "in_stock", "shop_upd"]
SPOT_COLS = ["ts", "xau_usd", "eurusd", "eurrsd", "xau_eur", "rsd_g",
             "src_xau", "src_eurusd", "src_eurrsd", "gs_xau_eur", "gs_kurs"]


def get(url, **kw):
    r = S.get(url, timeout=25, **kw)
    r.raise_for_status()
    return r


def get_plain(url, **kw):
    """Bez sesije i dodatnih zaglavlja (Golden Space drugačije odgovara na sesiju)."""
    r = requests.get(url, headers={"User-Agent": UA}, timeout=25, **kw)
    r.raise_for_status()
    if "json" in url or "wp-json" in url:
        if "json" not in r.headers.get("content-type", ""):
            raise ValueError(f"nije JSON ({r.status_code}, {r.headers.get('content-type')}): {r.text[:150]!r}")
    return r


def num(txt):
    """'1.293.741 RSD' -> 1293741"""
    m = re.search(r"(\d{1,3}(?:\.\d{3})+|\d+)(?:,\d+)?\s*RSD", txt)
    return int(m.group(1).replace(".", "")) if m else None


# ---------------------------------------------------------------- prodavnice

def tavex():
    html = get("https://tavex.rs/zlato/").text
    soup = BeautifulSoup(html, "html.parser")
    upd = re.search(r"A[žz]urirane cene\s*([^<]{0,40})", html)
    out = {}
    for m in soup.select(".product__meta"):
        t = m.select_one(".product__title-inner")
        pl = m.select_one("[data-pricelist]")
        if not t or not pl:
            continue
        j = json.loads(pl["data-pricelist"])
        sell = (j.get("sell") or [{}])[0].get("price")
        buy = (j.get("buy") or [{}])[0].get("price")
        if not sell:
            continue
        name = " ".join(t.get_text().split())
        out[name] = (sell, buy)
    rows = []
    for name, (sell, buy) in out.items():
        c = classify(name)
        if c:
            rows.append(dict(shop="tavex", pid=name, name=name, sell=sell, buy=buy,
                             in_stock=1, shop_upd=(upd.group(1).strip() if upd else ""), **c))
    return rows


def gaga():
    html = get("https://www.menjacnicegaga.rs/bs/brzi-cenovnik-zlato-i-srebro").text
    soup = BeautifulSoup(html, "html.parser")
    upd = re.search(r"A[žz]urirano:\s*([^\n]{0,40}?\d{1,2}:\d{2})", soup.get_text(" "))
    rows = []
    for tr in soup.select("table.price-list-table tbody tr"):
        td = tr.find_all("td")
        if len(td) < 4:
            continue
        name = " ".join(td[0].get_text().split())
        sell_txt = td[1].get_text(" ")
        sell, buy = num(sell_txt), num(td[3].get_text(" "))
        c = classify(name)
        if not c or not sell:
            continue
        stock = 0 if re.search(r"out of stock|nema na stanju|nije na stanju", sell_txt, re.I) else 1
        rows.append(dict(shop="gaga", pid=name, name=name, sell=sell, buy=buy, in_stock=stock,
                         shop_upd=(upd.group(1).strip() if upd else ""), **c))
    return rows


def retry(fn, n=3):
    for i in range(n):
        try:
            v = fn()
            if v:
                return v
        except Exception as e:  # noqa: BLE001
            print(f"  pokušaj {i + 1}: {e}")
        time.sleep(4)
    return None


GS_PAGES = ["https://golden-space.rs/investicionozlato-argor-heraeus/",
            "https://golden-space.rs/investicionozlato-valcambi/"]


def golden_space():
    # Konfiguracija kartica (grami, faktor otkupa) iz HTML-a
    def cards_from_html():
        cards, html = {}, ""
        for url in GS_PAGES:
            html = get_plain(url).text
            soup = BeautifulSoup(html, "html.parser")
            for a in soup.select("article.card[data-id]"):
                h = a.find("h2")
                cards[a["data-id"]] = dict(
                    name=" ".join(h.get_text().split()) if h else a["data-id"],
                    g=float(a.get("data-g", "nan")), kind=a.get("data-c"),
                    of=float(a.get("data-of", "nan")), s=int(a.get("data-s", 0) or 0))
        m = re.search(r'"kurs"\s*:\s*([\d.]+)', html)
        if not cards:
            raise ValueError(f"nema kartica u HTML-u ({len(html)} znakova): {html[:150]!r}")
        return cards, (float(m.group(1)) if m else None)

    got = retry(cards_from_html) or ({}, None)
    cards, kurs = got
    # Svježe cijene iz WooCommerce Store API (HTML može biti iz keša)
    def store():
        params = {"per_page": 100}
        if cards:
            params["include"] = ",".join(cards)
        else:
            return None
        return get_plain("https://golden-space.rs/wp-json/wc/store/v1/products", params=params).json()
    items = retry(store) or []
    of_default = next((c["of"] for c in cards.values() if c["of"] == c["of"]), 0.95)
    rows = []
    seen = set()
    for p in items:
        pid = str(p["id"])
        pr = p.get("prices") or {}
        if not pr.get("price"):
            continue
        sell = int(pr["price"]) / 10 ** int(pr.get("currency_minor_unit", 0))
        c = cards.get(pid, {})
        name = c.get("name") or " ".join(p.get("name", "").split())
        if "zlat" not in name.lower():
            continue
        g = c.get("g") if c.get("g") == c.get("g") else None
        cl = classify(name, grams=g, kind="coin" if c.get("kind") == "coin" else None)
        if not cl or not sell:
            continue
        of = c.get("of", of_default)
        rows.append(dict(shop="goldenspace", pid=pid, name=name, sell=round(sell),
                         buy=round(sell * of) if of == of else None,
                         in_stock=1 if p.get("is_in_stock", True) else 0, shop_upd="", **cl))
        seen.add(pid)
    # Ako API ne radi, koristi cijene iz HTML-a
    for pid, c in cards.items():
        if pid in seen or not c["s"]:
            continue
        cl = classify(c["name"], grams=c["g"], kind="coin" if c["kind"] == "coin" else "bar")
        if cl:
            rows.append(dict(shop="goldenspace", pid=pid, name=c["name"], sell=c["s"],
                             buy=round(c["s"] * c["of"]) if c["of"] == c["of"] else None,
                             in_stock=1, shop_upd="html", **cl))
    gs = {}
    gj = retry(lambda: get_plain("https://golden-space.rs/last_gold_price.json").json(), 2)
    if gj:
        gs["gs_xau_eur"] = float(gj.get("xau_eur") or gj.get("xauPrice"))
        gs["gs_xau_usd"] = float(gj.get("xau_usd") or 0) or None
        gs["gs_eurusd"] = float(gj.get("eurusd") or 0) or None
    if kurs:
        gs["gs_kurs"] = kurs
    return rows, gs


# ---------------------------------------------------------------- spot i kurs

def swissquote(pair):
    j = get(f"https://forex-data-feed.swissquote.com/public-quotes/bboquotes/instrument/{pair}").json()
    for plat in j:
        for p in plat.get("spreadProfilePrices", []):
            if p.get("bid") and p.get("ask"):
                return (float(p["bid"]) + float(p["ask"])) / 2
    raise ValueError("nema cijene")


def first_ok(*fns):
    for name, fn in fns:
        try:
            v = fn()
            if v and v > 0:
                return float(v), name
        except Exception as e:  # noqa: BLE001
            print(f"  {name}: {e}")
    return None, ""


def spot(gs):
    er = {}

    def erapi(cur):
        if not er:
            er.update(get("https://open.er-api.com/v6/latest/EUR").json()["rates"])
        return er[cur]

    xau, s1 = first_ok(("swissquote", lambda: swissquote("XAU/USD")),
                       ("gold-api", lambda: get("https://api.gold-api.com/price/XAU").json()["price"]),
                       ("goldenspace", lambda: gs.get("gs_xau_usd")))
    eurusd, s2 = first_ok(("swissquote", lambda: swissquote("EUR/USD")),
                          ("er-api", lambda: erapi("USD")),
                          ("goldenspace", lambda: gs.get("gs_eurusd")))
    eurrsd, s3 = first_ok(("nbs", lambda: get("https://kurs.resenje.org/api/v1/currencies/eur/rates/today").json()["exchange_middle"]),
                          ("er-api", lambda: erapi("RSD")),
                          ("goldenspace", lambda: gs.get("gs_kurs")))
    xau_eur = xau / eurusd if xau and eurusd else None
    rsd_g = xau_eur * eurrsd / OZ if xau_eur and eurrsd else None
    return dict(xau_usd=xau, eurusd=eurusd, eurrsd=eurrsd, xau_eur=xau_eur, rsd_g=rsd_g,
                src_xau=s1, src_eurusd=s2, src_eurrsd=s3,
                gs_xau_eur=gs.get("gs_xau_eur"), gs_kurs=gs.get("gs_kurs"))


# ---------------------------------------------------------------- upis

def append(path, cols, rows):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    new = not os.path.exists(path)
    with open(path, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        if new:
            w.writeheader()
        for r in rows:
            w.writerow({k: (round(v, 6) if isinstance(v, float) else v) for k, v in r.items()})


def main():
    now = datetime.now(timezone.utc)
    slot = now.replace(minute=now.minute // 15 * 15, second=0, microsecond=0)
    ts = slot.strftime("%Y-%m-%dT%H:%MZ")
    rows, gs, errors = [], {}, []
    for name, fn in (("tavex", tavex), ("gaga", gaga), ("goldenspace", golden_space)):
        try:
            res = fn()
            if name == "goldenspace":
                res, gs = res
            print(f"{name}: {len(res)} proizvoda")
            if not res:
                errors.append(f"{name}: 0 proizvoda")
            rows += res
        except Exception as e:  # noqa: BLE001
            print(f"{name}: GREŠKA {e}")
            errors.append(f"{name}: {e}")
    sp = spot(gs)
    print("spot:", {k: sp[k] for k in ("xau_usd", "eurusd", "eurrsd", "rsd_g", "src_xau")})
    for r in rows:
        r["ts"] = ts
    append(os.path.join(ROOT, "data/prices", slot.strftime("%Y/%m/%d") + ".csv"), PRICE_COLS, rows)
    append(os.path.join(ROOT, "data/spot", slot.strftime("%Y/%m") + ".csv"), SPOT_COLS, [dict(ts=ts, **sp)])
    with open(os.path.join(ROOT, "data/last_run.json"), "w") as f:
        json.dump({"ts": ts, "run_at": now.isoformat(), "rows": len(rows), "errors": errors,
                   "spot_src": [sp["src_xau"], sp["src_eurusd"], sp["src_eurrsd"]]}, f, indent=1)
    if not rows and not sp["rsd_g"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
