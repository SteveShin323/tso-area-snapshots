"""Save same-day operator forecast / BG plan / actual files and the curtailment outlook once, OCCTO reserve forecasts, plus some files once a day (public pages, no login).
Run every 30 min at :18 and :48 JST. Files: raw/<YYYYMMDD>/<HHMM>_<area>_<kind>.csv.gz (fetch time, JST).
A file identical to the last saved one is not stored again; its log line points to the earlier path.
Log: log/<YYYYMMDD>.csv, one line per file per run. check.py lists missed runs."""
import glob, gzip, zipfile, hashlib, os, re, subprocess, tempfile, csv, io, datetime as dt
from concurrent.futures import ThreadPoolExecutor
D = os.path.dirname(os.path.abspath(__file__))
JST = dt.timezone(dt.timedelta(hours=9))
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
    s[2][1].extend((k, T+f'ONCE_{n}.csv', None) for k, n in (('plan_next', 'BGKEI'), ('forecast_next', 'YOSOKU')))  # Tokyo's next-day files; header only until filled
    s.append(('chugoku', [(k, G, f'{d}_{m}_chugoku.csv') for k, m in (('plan', 'bgkeikaku'), ('forecast', 'yosoku'), ('actual', 'jiseki'))]))
    return s
def outlook():
    """Curtailment outlook for today, tomorrow and the day after: pages are overwritten and not archived. Tokyo: tomorrow to three days ahead."""
    return {'hokkaido': 'https://denkiyoho.hepco.co.jp/renewable_energy_output_control_forecast.html',
            'tohoku': 'https://setsuden.nw.tohoku-epco.co.jp/common/demand/seigyo_mitoshi.gif',
            'tokyo': 'https://www.tepco.co.jp/forecast/html/images/saiene_mitoshi_jukyu.csv',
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
def reserve(kind, a, b):
    """OCCTO wide-area reserve CSV for supply days a to b: kind 02 = next day and same day, 05 = two days ahead, 06 = planned flow and spare capacity of the interties, two days ahead."""
    return f'https://web-kohyo.occto.or.jp/kks-web-public/download/downloadCsv?jhSybt={kind}&tgtYmdFrom={a:%Y/%m/%d}&tgtYmdTo={b:%Y/%m/%d}'
HJKS = 'https://hjks.jepx.or.jp/hjks/outages'
def hjks():
    """The whole HJKS outage list (about 12 MB): the page gives a token, the same address then returns the CSV."""
    with tempfile.TemporaryDirectory() as t:
        rc, page = curl(HJKS, '-c', t+'/c'); m = re.search(rb'name="_csrf" value="([^"]+)', page)
        if rc or not m: return rc or 'token', b''
        f = ['_csrf='+m[1].decode(), 'csv=csv']+[k+'=' for k in 'area company plantcd name format unitname maintemode assortment startdtfrom startdtto'.split()]
        rc, b = curl(HJKS, '-b', t+'/c', '-m', '120', *sum((['--data-urlencode', x] for x in f), []))
    return (rc, b) if rc or b.count(b'\n') > 50000 else ('short', b'')
def rows(b): return list(csv.reader(io.StringIO(b.decode('cp932', 'replace'))))
def hjks_part(b, t):
    """Full list once a month; on other days only the difference from the last full list: '+' rows added or changed, '-' rows gone. Returns (kind, bytes)."""
    full = sorted(glob.glob(f'{D}/raw/{t:%Y%m}*/*_national_hjks_full.csv.gz'))
    if not full: return 'hjks_full', b
    old, new = (rows(x) for x in (gzip.open(full[-1]).read(), b)); o, n = ({tuple(r) for r in x} for x in (old, new)); w = io.StringIO()
    csv.writer(w).writerows([['#', 'difference from '+os.path.relpath(full[-1], D)]]+[['+', *r] for r in new if tuple(r) not in o]+[['-', *r] for r in old if tuple(r) not in n])
    return 'hjks_diff', w.getvalue().encode('cp932', 'replace')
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
def curl(url, *a):
    r = subprocess.run(['curl', '-sS', '-f', '-L', '-m', '30', '--retry', '3', '--retry-all-errors', '--retry-delay', '5', '--retry-max-time', '40', '-w', '%{http_code}', *a, url], capture_output=True)
    return f'http{r.stdout[-3:].decode()}' if r.returncode == 22 else r.returncode, r.stdout[:-3]
def area_rows(x):
    """One area at a time, its files one after another; a zip shared by several kinds is downloaded once."""
    area, L = x; got = {}; out = []
    if area == 'hjks': area = 'national'  # its own worker, because the list is slow
    for kind, url, member in L:
        if url not in got: got[url] = (*(hjks() if kind == 'hjks' else curl(url)), dt.datetime.now(JST))
        rc, b, t = got[url]
        if member and not rc:
            try: b = zipfile.ZipFile(io.BytesIO(b)).read(member)
            except KeyError: rc, b = 'nomember', b''
            except Exception: rc, b = 'zip', b''
        if kind == 'hjks' and not rc: kind, b = hjks_part(b, t)
        out.append(save(area, kind, rc, b, t, url))
    return out
def save(area, kind, rc, b, t, url):
    upd = ''; st = 'ok'; p = ''
    if kind == 'actual' and t.hour < 2 and rc in ('http404', 'nomember'): st = 'not_yet'  # the first actual file of a day appears between 00:20 and 01:25
    elif rc or not b: st = f'error:{rc}'
    else:
        if kind in ('plan', 'forecast', 'actual', 'plan_next', 'forecast_next'):
          try:
              q = list(csv.reader(io.StringIO(b.decode('cp932', 'replace')))); i = next(i for i, l in enumerate(q) if l and l[0][:2] == '20'); upd = q[i][0]+' '+q[i][1]
              if kind.endswith('_next') and q[i+1][0][:2] == '日付' and not any(any(l[4:]) for l in q[i+2:]): st = 'empty'  # published without values
          except Exception: st = 'error:format'
        if kind.startswith('reserve'):
            m = re.search(rb'(\d{4}/\d\d/\d\d \d\d:\d\d) UPDATE', b[:60]); upd = m[1].decode() if m else ''
            if not m or b.count(b'\n') < 400: st = 'error:format'
        ext = url.rsplit('.', 1)[-1] if url[-4:] in ('.csv', '.gif') else 'csv' if kind.startswith(('imb', 'reserve', 'hjks')) or url.endswith('.zip') else 'html'
        p = f'raw/{t:%Y%m%d}/{t:%H%M}_{area}_{kind}.{ext}.gz'; z = gzip.compress(b, mtime=0)
        old = LAST.get((area, kind, hashlib.sha256(b).hexdigest()[:12]))
        if old and os.path.exists(f'{D}/{old}'): p = old
        else:
            os.makedirs(os.path.dirname(f'{D}/{p}'), exist_ok=True)
            with open(f'{D}/{p}', 'wb') as f: f.write(z)
    return [t.isoformat(timespec='seconds'), area, kind, st, upd, len(b), hashlib.sha256(b).hexdigest()[:12], p]
now = dt.datetime.now(JST)
LAST = {}; DONE = set(); bad = 0  # files saved in the last two log days; (area, kind) done today; failed HJKS tries today
for q in sorted(glob.glob(D+'/log/*.csv'))[-2:]:
    for r in csv.reader(open(q)):
        if r[3] in ('ok', 'empty'):
            LAST[r[1], r[2], r[6]] = r[7]
            if r[0][:10] == f'{now:%Y-%m-%d}': DONE.add((r[1], r[2]))
        elif r[2] == 'hjks' and r[0][:10] == f'{now:%Y-%m-%d}': bad += 1
jobs = dict(sources(f'{now:%Y%m%d}'))
for a, u in outlook().items(): jobs[a].append(('outlook', u, None))
jobs['national'] = [('imbalance_price', f'{IMB}price/{now:%Y%m}/', None)]
one = dt.timedelta(days=1); today = now.date()
jobs['occto'] = [('reserve_day', reserve('02', today, today+one), None)]
if (now.hour, now.minute) >= (18, 15) and ('occto', 'reserve_d2') not in DONE: jobs['occto'].append(('reserve_d2', reserve('05', today+2*one, today+2*one), None))
if (now.hour, now.minute) >= (18, 15) and ('occto', 'reserve_ties_d2') not in DONE: jobs['occto'].append(('reserve_ties_d2', reserve('06', today+2*one, today+2*one), None))
if (6, 0) <= (now.hour, now.minute) < (7, 15):  # last version before the 07:15 forecast deadline
    jobs['occto'] += [(k, reserve(n, today+one, today+one), None) for k, n in (('reserve_d2_am', '05'), ('reserve_ties_d2_am', '06')) if ('occto', k) not in DONE]
if now.hour >= 5:  # a file that failed is tried again in the next run
    for a, k, u, m in daily(now.date()):
        if (a, k) not in DONE: jobs[a].append((k, u, m))
# HJKS often answers 500 around 07:00, so it is asked from 09:40, at most three runs a day
if (now.hour, now.minute) >= (9, 40) and bad < 3 and not {('national', 'hjks_full'), ('national', 'hjks_diff')} & DONE: jobs['hjks'] = [('hjks', HJKS, None)]
jobs = list(jobs.items())
with ThreadPoolExecutor(10) as ex: R = sum(ex.map(area_rows, jobs), [])
os.makedirs(D+'/log', exist_ok=True)
with open(f'{D}/log/{now:%Y%m%d}.csv', 'a', newline='') as f: csv.writer(f).writerows(R)
for r in R: print(*r)
print('SAVED %d/%d' % (sum(r[3] in ('ok', 'empty') for r in R), sum(r[3] != 'not_yet' for r in R)))
