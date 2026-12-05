import requests,re,os
UA="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
r=requests.get("https://www.zlatara-as.rs/investiciono-zlato/brzi-cenovnik/",headers={"User-Agent":UA},timeout=30)
os.makedirs("dbg/out",exist_ok=True)
open("dbg/out/page.html","w").write(r.text)
print(r.status_code,len(r.text))
for src in re.findall(r'<script[^>]+src="([^"]+)"',r.text):
    if "zlatara-as" in src and not re.search(r"jquery|wp-includes|elementor|woocommerce/assets",src):
        try:
            t=requests.get(src if src.startswith("http") else "https://www.zlatara-as.rs"+src,headers={"User-Agent":UA},timeout=30).text
            if re.search(r"provera|cenovnik|ajax|turnstile|recaptcha|captcha",t,re.I):
                fn="dbg/out/"+re.sub(r"[^a-z0-9.]+","_",src.split("?")[0].split("/")[-1].lower())
                open(fn,"w").write(t); print("saved",src,len(t))
        except Exception as e: print(src,e)
