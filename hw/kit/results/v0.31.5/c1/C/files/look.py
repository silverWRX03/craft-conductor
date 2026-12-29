import json,sys,urllib.request,zipfile,io
UA={'User-Agent':'release-testing-script'}
g=lambda u: urllib.request.urlopen(urllib.request.Request(u,headers=UA),timeout=60).read()
for v in ('uMz0cxHQ','kwoJHnZM','kVzkWWIb'):
    d=json.loads(g('https://api.modrinth.com/v2/version/'+v)); f=d['files'][0]; z=zipfile.ZipFile(io.BytesIO(g(f['url'])))
    i=json.loads(z.read('modrinth.index.json')); print(v,d['version_number'],d['game_versions'],i['dependencies'],[ (x['path'].split('/')[-1]) for x in i['files']]); print(z.read('overrides/server.properties').decode()[:900] if v=='kwoJHnZM' else ''); print([n for n in z.namelist() if n.startswith('overrides')][:20])
d=json.loads(g('https://api.modrinth.com/v2/project/macaws-bridges/version?game_versions=%5B%221.21.11%22%5D&loaders=%5B%22fabric%22%5D')); z=zipfile.ZipFile(io.BytesIO(g(d[0]['files'][0]['url'])))
print(d[0]['version_number'], d[0]['dependencies'], [n for n in z.namelist() if 'blockstates' in n and 'oak' in n][:8])
