"""Real Modrinth modpacks (small ones) whose files bring a server.properties: which versions, which port."""
import io,json,sys,urllib.request,urllib.parse,zipfile,concurrent.futures as cf
UA={'User-Agent':'release-testing-script'}
def g(u): return urllib.request.urlopen(urllib.request.Request(u,headers=UA),timeout=40).read()
def look(slug):
    try:
        vs=json.loads(g(f'https://api.modrinth.com/v2/project/{slug}/version'))
        out=[]
        for v in vs[:3]:
            f=next((x for x in v['files'] if x['primary']),v['files'][0])
            if f['size']>25_000_000 or not f['filename'].endswith('.mrpack'): return None
            z=zipfile.ZipFile(io.BytesIO(g(f['url'])))
            idx=json.loads(z.read('modrinth.index.json')); sp=[n for n in z.namelist() if n.endswith('/server.properties')]
            port=[l for n in sp for l in z.read(n).decode('utf-8','replace').splitlines() if l.split('=')[0] in ('server-port','max-players','difficulty','level-seed','online-mode','server-ip')]
            smods=sum(1 for x in idx['files'] if (x.get('env') or {}).get('server','required')!='unsupported')
            out.append((v['id'],v['version_number'],v['game_versions'][-1:],v['loaders'],round(f['size']/1e6,1),len(idx['files']),smods,sp,port,sorted(x['path'].split('/')[-1] for x in idx['files'] if (x.get('env') or {}).get('server','required')!='unsupported')))
        return slug,out
    except Exception as e: return slug,[str(e)[:80]]
seen=set()
for q in sys.argv[1:]:
    u='https://api.modrinth.com/v2/search?limit=60&'+urllib.parse.urlencode({'query':q,'facets':'[["project_type:modpack"],["server_side:required","server_side:optional"],["versions:1.21.1","versions:1.21.4","versions:1.21.8","versions:1.21.11","versions:26.1.2","versions:26.3","versions:1.21.10"]]'})
    slugs=[h['slug'] for h in json.loads(g(u))['hits'] if h['slug'] not in seen]; seen|=set(slugs)
    with cf.ThreadPoolExecutor(6) as ex:
        for r in ex.map(look,slugs):
            if r and any(isinstance(x,tuple) and x[7] for x in r[1]): print(r[0]); L=[x for x in r[1] if isinstance(x,tuple)]; [print('   ',x[:-1], 'vs next: +%d -%d'%(len(set(x[-1])-set(y[-1])),len(set(y[-1])-set(x[-1])))) for x,y in zip(L,L[1:])]
