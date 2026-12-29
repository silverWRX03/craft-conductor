"""The table of gaps.py from its .out file (also when it was stopped before its end): python gaptable.py practice/gaps.out"""
import re, sys
c, now = {}, None
for x in open(sys.argv[1], encoding="utf-8"):
    if m := re.search(r"\] (no brake|4G), scripts (kept|not kept): the page is there after (\d+) ms", x): now = (m[1], m[2], m[3])
    elif m := re.search(r"\]    ([\d.]+) (\d+) (came|did not come) scripts lost (\d+) -> (fine|in English|blank|other.*?) (-?[\d.]+)(?: \| loaded again (\d+) \| fine later, after s: (-?[\d.]+))?$", x):
        r = c.setdefault((*now, int(m[2]) / 1000), []); r.append((float(m[1]), int(m[4]), m[5]))
for (speed, kept, usual, off), r in c.items():
    n = lambda f: sum(map(f, r)); print(f"{speed}, scripts {kept} (page there after {usual} ms), gap {off:g} s: {len(r)} tries: fine {n(lambda y: y[2] == 'fine')}, blank {n(lambda y: y[2] == 'blank')}, English {n(lambda y: y[2] == 'in English')} "
        f"(of these with scripts lost: {n(lambda y: y[2] == 'in English' and y[1] > 0)}); bad moments: {sorted({y[0] for y in r if y[2] != 'fine'})}")
