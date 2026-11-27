"""Svođenje naziva proizvoda na klase (vrsta + težina čistog zlata)."""
import re

OZ = 31.1034768

# Težina čistog zlata za kovanice čija težina nije u nazivu
COINS = {
    "coin-dukat1": 3.442,     # Franc Jozef 1 dukat, 3,49 g × 986/1000
    "coin-dukat4": 13.768,    # Franc Jozef 4 dukata, 13,96 g × 986/1000
    "coin-20fr": 5.806,       # 20 franaka, 6,45 g × 900/1000
    "coin-100kruna": 30.488,  # 100 kruna, 33,88 g × 900/1000
}

SKIP = ("srebr", "zlatni standard", "ostale investicione", "oštećen", "ostecen")
COIN_WORDS = ("kovanica", "filharmonija", "krugerrand", "kengur", "javorov",
              "britannia", "zlatnik", "maple", "eagle")


def _g(x: float) -> str:
    return ("%g" % round(x, 3))


BRANDS = {"argor": "argor", "valcambi": "valcambi"}
BRAND_LABEL = {"argor": "Argor-Heraeus", "valcambi": "Valcambi"}


def brand_of(name: str):
    n = name.lower()
    for k, v in BRANDS.items():
        if k in n:
            return v
    return None


def classify(name: str, grams: float | None = None, kind: str | None = None):
    """Prati samo Argor-Heraeus i Valcambi. Vraća dict(brand, kind, cls, fine_g) ili None.
    cls = "<brend>:<vrsta>-<težina>", npr. "argor:bar-10g"."""
    b = brand_of(name)
    if not b:
        return None
    c = _classify(name, grams, kind)
    if not c:
        return None
    c["brand"] = b
    c["cls"] = f"{b}:{c['cls']}"
    return c


def _classify(name: str, grams: float | None = None, kind: str | None = None):
    n = " ".join(name.lower().replace(",", ".").split())
    if any(s in n for s in SKIP):
        return None

    # Paketi: "20 komada 1 gram", "100 x 1 gram", "12 komada 2.5 grama"
    m = re.search(r"(\d+)\s*(?:x|komada|kom)\s*(\d+(?:\.\d+)?)\s*g", n)
    if m:
        qty, g = int(m.group(1)), float(m.group(2))
        return {"kind": "pack", "cls": f"pack-{qty}x{_g(g)}g", "fine_g": qty * g}

    if "kruna" in n:
        return {"kind": "coin", "cls": "coin-100kruna", "fine_g": COINS["coin-100kruna"]}
    if "dukat" in n or "franaka" in n:
        if "franaka" in n:
            c = "coin-20fr"
        elif "4 dukat" in n or "veliki" in n:
            c = "coin-dukat4"
        else:
            c = "coin-dukat1"
        return {"kind": "coin", "cls": c, "fine_g": COINS[c]}

    coin = kind == "coin" or any(w in n for w in COIN_WORDS)
    k = "coin" if coin else "bar"

    m = re.search(r"(\d+)\s*/\s*(\d+)\s*oz", n)
    if m:
        a, b = int(m.group(1)), int(m.group(2))
        return {"kind": k, "cls": f"{k}-{a}/{b}oz", "fine_g": OZ * a / b}
    if re.search(r"\b1\s*(?:oz|unc)", n) or (grams is not None and abs(grams - 31.1) < 0.06):
        return {"kind": k, "cls": f"{k}-1oz", "fine_g": OZ}

    if grams is None:
        m = re.search(r"(\d+(?:\.\d+)?)\s*(kg|g)(?:r|ram|rama|rami)?\b", n)
        if not m:
            return None
        grams = float(m.group(1)) * (1000 if m.group(2) == "kg" else 1)
    return {"kind": k, "cls": f"{k}-{_g(grams)}g", "fine_g": float(grams)}
