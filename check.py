"""List half-hour slots with no (or partly failed) save. Slot = the :00 or :30 that the fetch time falls after."""
import csv, glob, os, datetime as dt
D = os.path.dirname(os.path.abspath(__file__)); JST = dt.timezone(dt.timedelta(hours=9)); ok = {}
fl = lambda t: t.replace(minute=t.minute//30*30, second=0, microsecond=0)
for p in sorted(glob.glob(D+'/log/*.csv')):
    for r in csv.reader(open(p)):
        s = ok.setdefault(fl(dt.datetime.fromisoformat(r[0])), set())
        if r[3] == 'ok': s.add((r[1], r[2]))
S = sorted(ok)
first = {}
for s in S:
    for k in ok[s]:
        if k[1] in ('plan', 'forecast', 'actual', 'outlook', 'imbalance_price'): first.setdefault(k, s)
t = S[0]; e = min(fl(dt.datetime.now(JST)), dt.datetime(2027, 1, 7, 13, 30, tzinfo=JST)); n = m = 0
while t <= e:
    n += 1; miss = {k for k, s in first.items() if s <= t}-ok.get(t, set())
    if miss: m += 1; print(t.strftime('%m-%d %H:%M'), 'MISSED' if t not in ok else 'partial', '' if t not in ok else sorted(miss))
    t += dt.timedelta(minutes=30)
print(f'{n} slots since {S[0]:%m-%d %H:%M} JST, {m} with a gap')
