"""Save same-day operator forecast / BG plan / actual files and the curtailment outlook once, plus some files once a day (public pages, no login).
Run every 30 min at :19 and :49 JST. Files: raw/<YYYYMMDD>/<HHMM>_<area>_<kind>.csv.gz (fetch time, JST).
Log: log/<YYYYMMDD>.csv, one line per file per run. check.py lists missed runs."""
import sys, glob, gzip, zipfile, hashlib, os, subprocess, csv, io, datetime as dt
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
def outlook():
    """Curtailment outlook for today, tomorrow and the day after: pages are overwritten and not archived. Tokyo refuses automated access to its page, so it is left out."""
    return {'hokkaido': 'https://denkiyoho.hepco.co.jp/renewable_energy_output_control_forecast.html',
            'tohoku': 'https://setsuden.nw.tohoku-epco.co.jp/common/demand/seigyo_mitoshi.gif',
            'chubu': 'https://powergrid.chuden.co.jp/denki_yoho_content_data/saiene_shutsuryoku_seigyo.csv',
            'hokuriku': 'https://www.rikuden.co.jp/nw/denki-yoho/', 'kansai': 'https://www.kansai-td.co.jp/yamasou/saiene_mitoshi.csv',
            'chugoku': 'https://www.energia.co.jp/nw/jukyuu/denkiyohou.html', 'kyushu': 'https://www.kyuden.co.jp/td_power_usages/pc.html',
            'shikoku': 'https://www.yonden.co.jp/nw/renewable_energy/output_control/outlook/index.html'}
def fuelmix(d):
    """Supply by fuel for day d: month file, or day file for Hokkaido and Tohoku."""
    m = d[:6]
    return {'hokkaido': f'https://denkiyoho.hepco.co.jp/area/data/{d}_hokkaido_jukyu.csv',
            'tohoku': f'https://setsuden.nw.tohoku-epco.co.jp/common/demand/realtime_jukyu/realtime_jukyu_{d}_02.csv',
            'tokyo': f'https://www.tepco.co.jp/forecast/html/images/eria_jukyu_{m}_03.csv',
            'chubu': f'https://powergrid.chuden.co.jp/denki_yoho_content_data/eria_jukyu_{m}_04.csv',
            'hokuriku': f'https://www.rikuden.co.jp/nw/denki-yoho/csv/eria_jukyu_{m}_05.csv',
            'kansai': f'https://www.kansai-td.co.jp/interchange/denkiyoho/area-performance/eria_jukyu_{m}_06.csv',
            'chugoku': f'https://www.energia.co.jp/nw/jukyuu/sys/eria_jukyu_{m}_07.csv',
            'shikoku': f'https://www.yonden.co.jp/nw/supply_demand/csv/eria_jukyu_{m}_08.csv',
            'kyushu': f'https://www.kyuden.co.jp/td_area_jukyu/csv/eria_jukyu_{m}_09.csv'}
IMB = 'https://www.imbalanceprices-cs.jp/api/1.0/imb/'
def daily(today):
    """Once a day, for yesterday: supply by fuel, the final actual file (areas whose file names carry the date), and the month's imbalance price basis.
    On days 1 to 7 of a month also last month's month files, because they are still corrected then."""
    y = today-dt.timedelta(days=1); d = f'{y:%Y%m%d}'
    L = [(a, 'fuelmix', u, None) for a, u in fuelmix(d).items()]+[('national', 'imbalance_basis', f'{IMB}basis/{d[:6]}/', None)]
    L += [(a, 'actual_final', u, m) for a, v in sources(d) if a not in ('tokyo', 'chubu', 'shikoku') for k, u, m in v if k == 'actual']
    if today.day <= 7:
        p = f'{today.replace(day=1)-dt.timedelta(days=1):%Y%m%d}'
        L += [('national', f'imbalance_{k}_lastmonth', f'{IMB}{k}/{p[:6]}/', None) for k in ('price', 'basis')]
        L += [(a, 'fuelmix_lastmonth', u, None) for a, u in fuelmix(p).items() if a not in ('hokkaido', 'tohoku', 'chubu')]
        fy = int(p[:4])-(p[4:6] < '04')  # Chubu keeps past months only in a zip per fiscal year
        L.append(('chubu', 'fuelmix_lastmonth', f'https://powergrid.chuden.co.jp/denki_yoho_content_data/eria_jukyu_{fy}.zip', f'eria_jukyu_{p[:6]}_04.csv'))
    return L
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
        out.append(save(area, kind, rc, b, t, url))
    return out
def save(area, kind, rc, b, t, url):
    upd = ''; st = 'ok'; p = ''
    if rc or not b: st = f'error:{rc}'
    else:
        if kind in ('plan', 'forecast', 'actual'):
          try:
              x = next(l for l in csv.reader(io.StringIO(b.decode('cp932', 'replace'))) if l and l[0][:2] == '20'); upd = x[0]+' '+x[1]
          except Exception: st = 'error:format'
        ext = url.rsplit('.', 1)[-1] if url[-4:] in ('.csv', '.gif') else 'csv' if kind.startswith('imb') or url.endswith('.zip') else 'html'
        p = f'raw/{t:%Y%m%d}/{t:%H%M}_{area}_{kind}.{ext}.gz'; os.makedirs(os.path.dirname(f'{D}/{p}'), exist_ok=True)
        with open(f'{D}/{p}', 'wb') as f: f.write(gzip.compress(b, mtime=0))
    return [t.isoformat(timespec='seconds'), area, kind, st, upd, len(b), hashlib.sha256(b).hexdigest()[:12], p]
now = dt.datetime.now(JST)
if now > END: print('FINISHED: collection period is over, nothing saved'); sys.exit()
jobs = dict(sources(f'{now:%Y%m%d}'))
for a, u in outlook().items(): jobs[a].append(('outlook', u, None))
jobs['national'] = [('imbalance_price', f'{IMB}price/{now:%Y%m}/', None)]
if now.hour >= 5:  # a file that failed is tried again in the next run
    for a, k, u, m in daily(now.date()):
        if not glob.glob(f'{D}/raw/{now:%Y%m%d}/*_{a}_{k}.*.gz'): jobs[a].append((k, u, m))
jobs = list(jobs.items())
with ThreadPoolExecutor(10) as ex: R = sum(ex.map(area_rows, jobs), [])
os.makedirs(D+'/log', exist_ok=True)
with open(f'{D}/log/{now:%Y%m%d}.csv', 'a', newline='') as f: csv.writer(f).writerows(R)
for r in R: print(*r)
print('SAVED %d/%d' % (sum(r[3] == 'ok' for r in R), len(R)))
