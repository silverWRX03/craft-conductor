import json,sys,urllib.request
def g(u):
    r=urllib.request.Request(u,headers={'User-Agent':'release-testing-script'}); return json.load(urllib.request.urlopen(r,timeout=30))
v=g('https://launchermeta.mojang.com/mc/game/version_manifest_v2.json')
print(v['latest'],[x['id'] for x in v['versions'] if x['type']=='release'][:14])
key=lambda q:[int(p) for p in q.split('.')]
for slug in sys.argv[1:]:
    try: vs=g(f'https://api.modrinth.com/v2/project/{slug}/version')
    except Exception as e: print(slug,e); continue
    out={}
    for x in vs:
        for l in x['loaders']:
            for gv in x['game_versions']:
                if gv.startswith(('1.20.6','1.21','26')) and 'w' not in gv and '-' not in gv: out.setdefault(l,{}).setdefault(gv,[]).append(x['version_number'])
    for l,s in out.items(): 
        if l in ('fabric','neoforge','paper'): print(slug,l,{k:len(s[k]) for k in sorted(s,key=key)})
