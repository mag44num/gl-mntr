# gl-mntr – praćenje cijene investicionog zlata

Svakih 15 minuta (GitHub Actions) bilježi prodajne i otkupne cijene investicionog zlata iz četiri domaće prodavnice i spot cijenu zlata, pa iz toga računa:

- gdje je u datom trenutku najjeftinije kupiti isti proizvod (samo **Argor-Heraeus** i **Valcambi**, sve gramaže),
- premiju svake prodavnice nad spotom i raspon između prodajne i otkupne cijene,
- procjenu formule po kojoj prodavnica formira cijenu, i da li se ona razlikuje kad spot raste i kad pada.

**Dashboard:** https://mag44num.github.io/gl-mntr/

## Izvori

| Šta | Odakle |
|---|---|
| Tavex | `tavex.rs/zlato/` – cijene iz `data-pricelist` atributa (kupovina 1 kom, otkup 1 kom) |
| Gaga | `menjacnicegaga.rs/bs/brzi-cenovnik-zlato-i-srebro` – tabela cjenovnika |
| Golden Space | `golden-space.rs/investicionozlato-argor-heraeus/` i `/investicionozlato-valcambi/` + WooCommerce Store API; otkup = prodajna × faktor sa stranice (trenutno 0,95) |
| Zlatara AS | spisak iz `bc-data` JSON-a na `zlatara-as.rs/investiciono-zlato/brzi-cenovnik/` (jednom dnevno), cijene iz `/wp-json/zas-live/v1/quotes`; otkup = tarifa „Kupljeno kod nas, neoštećena poluga“ (RSD/g sa `/otkup-zlata/`) × gramaža |
| Spot XAU/USD | Swissquote javni feed → rezerva gold-api.com → rezerva Golden Space `last_gold_price.json` |
| EUR/USD | Swissquote → open.er-api.com |
| EUR/RSD | NBS srednji kurs (kurs.resenje.org) → open.er-api.com |

Spot u RSD po gramu = XAU/USD ÷ EUR/USD × EUR/RSD ÷ 31,1035.
Golden Space-ova spot cijena i kurs obračuna bilježe se posebno (`gs_xau_eur`, `gs_kurs`), radi poređenja.

## Podaci

- `data/prices/YYYY/MM/DD.csv` – jedan red po proizvodu i prodavnici u svakom 15-minutnom slotu (UTC)
- `data/spot/YYYY/MM.csv` – spot i kursevi po slotu
- `docs/data/*.json` – pripremljeno za dashboard (pravi se iz CSV-a pri svakom pokretanju)

## Analiza (`scraper/build.py`)

- **Premija** = prodajna ÷ (spot RSD/g × grami čistog zlata) − 1
- **Formula**: linearna regresija cijene po gramu na spot RSD/g → `cijena/g ≈ a × spot + b`
- **Trend**: medijan premije kad je spot u zadnja 24h (i 1h) rastao, odnosno padao
- **Kašnjenje i asimetrija**: regresija promjene cijene na pozitivne i negativne promjene spota sa kašnjenjem 0–2h; pokazuje koliko brzo prodavnica prenosi rast, a koliko pad

Pouzdani zaključci traže 4–8 sedmica podataka, uključujući bar jedan jači rast i pad spota.

## Pokretanje ručno

Actions → `collect` → *Run workflow*. Lokalno: `pip install -r requirements.txt && python scraper/collect.py && python scraper/build.py`.
