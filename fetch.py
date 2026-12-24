"""Save same-day operator forecast / BG plan / actual files once (public pages, no login).
Run every 30 min at :18 and :48 JST. Files: raw/<YYYYMMDD>/<HHMM>_<area>_<kind>.csv.gz (fetch time, JST).
Log: log/<YYYYMMDD>.csv, one line per file per run. check.py lists missed runs."""
import sys, gzip, zipfile, hashlib, os, subprocess, csv, io, datetime as dt
from concurrent.futures import ThreadPoolExecutor
D = os.path.dirname(os.path.abspath(__file__))
JST = dt.timezone(dt.timedelta(hours=9)); END = dt.datetime(2027, 1, 7, 14, 0, tzinfo=JST)
def sources(d):
    """(area, kind, url[, zip member]) for supply day d (YYYYMMDD)."""
    T = 'https://www.tepco.co.jp/forecast/html/images/AREA_'; C = 'https://powergrid.chuden.co.jp/denki_yoho_content_data/keito_'
    H = f'https://denkiyoho.hepco.co.jp/area/data/{d}_hokkaido_'; O = 'https://setsuden.nw.tohoku-epco.co.jp/common/demand/area_'
    R = 'https://www.rikuden.co.jp/nw/denki-yoho/csv/jukyu_'; K = 'https://www.kansai-td.co.jp/interchange/denkiyoho/imbalance/jukyu_'
    Y = 'https://www.yonden.co.jp/nw/denkiyoho/supply_demand/csv/'; G = f'https://www.energia.co.jp/nw/jukyuu/sys/{d[:6]}_jyukyu2_chugoku.zip'
    U = {'hokkaido': (H+'BGplan.csv', H+'yosoku.csv', H+'jisseki.csv'),
         'tohoku': (f'{O}bg_keikaku_{d}.csv', f'{O}tso_yosoku_{d}.csv', f'{O}jisseki_{d}.csv'),
         'tokyo': (T+'BGKEI.csv', T+'YOSOKU.csv', T+'JISEKI.csv'),
         'chubu': (C+'keikaku_cepco003.csv', C+'yosoku_cepco003.csv', C+'jisseki_cepco003.csv'),
         'hokuriku': tuple(f'{R}{k}_{d}_05.csv' for k in ('keikaku', 'yosoku', 'jisseki')),
         'kansai': tuple(f'{K}{k}_{d}_06.csv' for k in ('keikaku', 'yosoku', 'jisseki')),
         'shikoku': (Y+'keikaku_today.csv', Y+'yosoku_today.csv', Y+'jisseki_today.csv'),
         'kyushu': tuple(f'https://www.kyuden.co.jp/td_power_usages/csv/kouhyo/imbalance/{n}110_TSO9_0_{d}.csv' for n in (23, 21, 22))}
    s = [(a, [(k, u, None) for k, u in zip(('plan', 'forecast', 'actual'), v)]) for a, v in U.items()]
    s.append(('chugoku', [(k, G, f'{d}_{m}_chugoku.csv') for k, m in (('plan', 'bgkeikaku'), ('forecast', 'yosoku'), ('actual', 'jiseki'))]))
    return s
def curl(url):
    r = subprocess.run(['curl', '-sS', '-f', '-L', '-m', '30', '--retry', '3', '--retry-all-errors', '--retry-delay', '5', url], capture_output=True)
    return r.returncode, r.stdout
def area_rows(x):
    """One area at a time, its files one after another; a zip shared by several kinds is downloaded once."""
    area, L = x; got = {}; out = []
    for kind, url, member in L:
        if url not in got: got[url] = (*curl(url), dt.datetime.now(JST))
        rc, b, t = got[url]
        if member and not rc:
            try: b = zipfile.ZipFile(io.BytesIO(b)).read(member)
            except Exception: rc, b = 'zip', b''
        out.append(save(area, kind, rc, b, t))
    return out
def save(area, kind, rc, b, t):
    upd = ''; st = 'ok'; p = ''
    if rc or not b: st = f'error:{rc}'
    else:
        try:
            x = next(l for l in csv.reader(io.StringIO(b.decode('cp932', 'replace'))) if l and l[0][:2] == '20'); upd = x[0]+' '+x[1]
        except Exception: st = 'error:format'
        p = f'raw/{t:%Y%m%d}/{t:%H%M}_{area}_{kind}.csv.gz'; os.makedirs(os.path.dirname(f'{D}/{p}'), exist_ok=True)
        with open(f'{D}/{p}', 'wb') as f: f.write(gzip.compress(b, mtime=0))
    return [t.isoformat(timespec='seconds'), area, kind, st, upd, len(b), hashlib.sha256(b).hexdigest()[:12], p]
now = dt.datetime.now(JST)
if now > END: print('FINISHED: collection period is over, nothing saved'); sys.exit()
with ThreadPoolExecutor(9) as ex: R = sum(ex.map(area_rows, sources(f'{now:%Y%m%d}')), [])
os.makedirs(D+'/log', exist_ok=True)
with open(f'{D}/log/{now:%Y%m%d}.csv', 'a', newline='') as f: csv.writer(f).writerows(R)
for r in R: print(*r)
print('SAVED %d/%d' % (sum(r[3] == 'ok' for r in R), len(R)))
