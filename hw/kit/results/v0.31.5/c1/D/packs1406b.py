"""Real Modrinth modpacks whose newest two versions bring a server.properties with their own max-players and difficulty, and other mods. Only the needed pieces of each file are fetched."""
import io,json,urllib.request,urllib.parse,zipfile,concurrent.futures as cf
UA={'User-Agent':'release-testing-script'}
def g(u,h={}): return urllib.request.urlopen(urllib.request.Request(u,headers={**UA,**h}),timeout=30).read()
class R(io.RawIOBase):
    def __init__(s,u,n): s.u,s.n,s.p,s.b=u,n,0,{}
    def seekable(s): return True
    def readable(s): return True
    def tell(s): return s.p
    def seek(s,o,w=0): s.p={0:o,1:s.p+o,2:s.n+o}[w]; return s.p
    def read(s,k=-1):
        k=s.n-s.p if k<0 else min(k,s.n-s.p); out=b''
        while k>0:
            c=s.p//65536
            if c not in s.b: s.b[c]=g(s.u,{'Range':f'bytes={c*65536}-{min(s.n,(c+1)*65536)-1}'})
            x=s.b[c][s.p-c*65536:][:k]; out+=x; s.p+=len(x); k-=len(x)
        return out
def one(v):
    f=next((x for x in v['files'] if x['primary']),v['files'][0])
    if not f['filename'].endswith('.mrpack'): return None
    z=zipfile.ZipFile(R(f['url'],f['size'])); sp=[n for n in z.namelist() if n in ('overrides/server.properties','server-overrides/server.properties')]
    if not sp: return None
    p=dict(l.strip().split('=',1) for l in z.read(sp[-1]).decode('utf-8','replace').splitlines() if '=' in l and l[0]!='#')
    mods={x['path'].split('/')[-1] for x in json.loads(z.read('modrinth.index.json'))['files'] if (x.get('env') or {}).get('server','required')!='unsupported'}
    return v['id'],v['version_number'],v['game_versions'][-1],v['loaders'],round(f['size']/1e6,1),mods,{k:p.get(k) for k in ('max-players','difficulty','server-port','server-ip','online-mode','level-seed','white-list')}
def look(slug):
    try:
        vs=json.loads(g(f'https://api.modrinth.com/v2/project/{slug}/version')); a=one(vs[0])
        if not a or a[6]['max-players'] in (None,'20') : return None
        return slug,[x for x in [a]+[one(v) for v in vs[1:4]] if x]
    except Exception as e: return None
slugs=[]
for q in ('server','survival','smp','vanilla','optimized','adventure','','fabric','multiplayer','friends','performance','create','rpg'):
    for off in (0,100):
        try: slugs+=[h['slug'] for h in json.loads(g('https://api.modrinth.com/v2/search?'+urllib.parse.urlencode({'limit':100,'offset':off,'query':q,'facets':json.dumps([["project_type:modpack"],["server_side:required","server_side:optional"],[f"versions:{v}" for v in ('1.21.1','1.21.4','1.21.5','1.21.8','1.21.10','1.21.11','26.1','26.1.1','26.1.2','26.2')]])})))['hits'] if h['slug'] not in slugs]
        except Exception as e: print('!',q,e)
print(len(slugs),'packs',flush=True)
with cf.ThreadPoolExecutor(8) as ex:
    for r in ex.map(look,slugs):
        if r:
            print(r[0],flush=True)
            for i,x in enumerate(r[1]): nx=r[1][i+1][5] if i+1<len(r[1]) else x[5]; print('   ',*x[:5],len(x[5]),'mods',x[6],f'+{len(x[5]-nx)} -{len(nx-x[5])}',flush=True)
print('done')
