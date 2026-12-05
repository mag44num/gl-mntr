import sys; sys.path.insert(0,'scraper')
import collect
rows=collect.zlatara_as()
print('ROWS',len(rows))
for r in rows: print('ROW',r['cls'],r['sell'],r['buy'],r['in_stock'],r['name'])
print('RATE',collect.zas_buyback_rate())
