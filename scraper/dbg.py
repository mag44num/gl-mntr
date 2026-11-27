import requests
UA="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
for u in ["https://golden-space.rs/investiciono-zlato/","https://golden-space.rs/last_gold_price.json","https://golden-space.rs/wp-json/wc/store/v1/products?include=5704"]:
    try:
        r=requests.get(u,headers={"User-Agent":UA},timeout=25)
        print(u,r.status_code,r.headers.get('server'),r.headers.get('content-type'),len(r.text)); print(r.text[:400].replace('\n',' '))
    except Exception as e: print(u,e)
