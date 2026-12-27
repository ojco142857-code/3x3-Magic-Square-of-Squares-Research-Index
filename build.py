"""MILO public metadata catalog. Python 3.11+, standard library only."""
import datetime as dt, json, os, re, sqlite3, sys, time
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from urllib.parse import quote
from xml.etree import ElementTree as ET
from email.utils import format_datetime
from html import escape

OWNER = 'ojco142857-code'
REPO = OWNER + '/3x3-Magic-Square-of-Squares-Research-Index'
HOME = 'https://github.com/' + REPO
RAW = 'https://raw.githubusercontent.com/' + REPO + '/main/'
AUTHOR = 'Guillermo Antonio Rojas Aviles'
TITLE = 'MILO · 3×3 Magic Square of Squares Research Index'
PAT = re.compile(r'^(?:MILO[-_](?:Theorem|Teorema)[-_](\d+)|3x3-Magic-Squares?-of-Squares.*?\b(N\d+)\b|MILO[-_]Block[-_](\d+))', re.I)
TAGS = {'Lean 4':r'\.lean\b|lean ?4', 'elliptic curves':'elliptic|elíptica',
        'infinite descent':'infinite descent|descenso infinito',
        'modular obstructions':'modular|congruen', 'Diophantine equations':'diophant|diofánt',
        'biprime centers':'biprime|biprimo', 'three prime factors':'triprime|three.prime|triprimo',
        '7/9':'7/9','8/9':'8/9','9/9':'9/9'}

def api(path, raw=False, optional=False):
    headers = {'Authorization':'Bearer '+os.environ['GITHUB_TOKEN'],
               'Accept':'application/vnd.github.raw+json' if raw else 'application/vnd.github+json'}
    for i in range(4):
        try:
            with urlopen(Request('https://api.github.com/'+path,headers=headers),timeout=35) as f:
                if int(f.headers.get('X-RateLimit-Remaining',5000)) < 15:
                    raise RuntimeError('API reserve reached')
                return f.read().decode('utf8','replace') if raw else json.load(f)
        except HTTPError as e:
            if optional and e.code in (404,409): return None
            if e.code < 500 or i == 3: raise
        except OSError:
            if i == 3: raise
        time.sleep(2**i)

def inventory():
    result = {}
    page = 1
    while True:
        rows = api(f'users/{OWNER}/repos?type=owner&sort=full_name&direction=asc&per_page=100&page={page}')
        for r in rows:
            m = PAT.search(r['name'])
            if m and not r['private'] and not r['fork'] and r['owner']['login']==OWNER:
                result[str(r['id'])] = dict(name=r['name'],number=int(m[1]) if m[1] else m[2] or 'Block '+m[3],
                    kind='theorem' if m[1] else 'series' if m[2] else 'block',
                    url=r['html_url'],created=r['created_at'],pushed=r['pushed_at'],
                    branch=r['default_branch'],description=r['description'] or '',keywords=r.get('topics',[]))
        if len(rows)<100: break
        page += 1
    if not result: raise ValueError('Empty inventory')
    return result

def block_entries(body,code,url):
    ids=[int(n) for n in re.findall(r'#(\d+)',body.splitlines()[0])]
    names=dict((int(n),name) for n,name in re.findall(
        r'(?:\|\s*\d+\s*\|\s*|\d+\.\s+\*\*Teorema\s+)\x60#(\d+)\x60(?:\s*\|\s*|\s+\()\x60([^\x60]+)\x60',body))
    lines={m[1]:i for i,line in enumerate(code.splitlines(),1)
           if (m:=re.match(r'\s*theorem\s+(\S+)',line))}
    if len(ids)!=9 or len(set(ids))!=9 or any(names.get(n) not in lines for n in ids):
        raise RuntimeError('Check nine theorem IDs and Lean declarations: '+url)
    return [dict(number=n,declaration=names[n],source=url+'#L'+str(lines[names[n]])) for n in ids]

def enrich(r):
    base='repos/'+OWNER+'/'+r['name']
    branch=quote(r['branch'],safe='')
    tree=api(base+'/git/trees/'+branch+'?recursive=1',optional=True)
    if not tree or tree.get('truncated'): raise ValueError('Incomplete tree')
    src=r['url']+'/blob/'+branch+'/'
    lean=[src+quote(x['path']) for x in tree['tree'] if x['path'].endswith('.lean') and x['type']=='blob']
    body=api(base+'/readme?ref='+branch,True,True) or ''
    if r['kind']=='block':
        path=next(x['path'] for x in tree['tree'] if re.fullmatch(r'Bloque\d+MILO\.lean',x['path'],re.I))
        code=api(base+'/contents/'+quote(path)+'?ref='+branch,True)
        r['members']=block_entries(body,code,src+quote(path))
    heads=re.findall(r'^#+\s+(.+)$',body,re.M)
    title=next((h for h in heads if re.search(r'\bTheorem\b|Magic Square',h,re.I)),None)
    title=title or (heads or [r['name']])[0]
    summary=''
    for part in re.split(r'\n\s*\n',body):
        if re.match(r'^(?:#+\s*|\*\*)?(?:Abstract|English summary)\b',part.strip(),re.I):
            summary=re.sub(r'^[#* ]*(?:Abstract|English summary)[* :\n-]*','',part.strip(),flags=re.I)
            if len(summary)>30: break
    s=' '.join([title,r['description'],summary,' '.join(r['keywords'])])
    tags=[k for k,v in TAGS.items() if re.search(v,s,re.I)]
    if lean and 'Lean 4' not in tags: tags.append('Lean 4')
    tags+=sorted(set(re.findall(r'\bN\d+\b',s.replace('_',''))))
    return dict(title=title[:500],summary=' '.join(summary.split())[:650] or r['description'],
        doi_mentions=sorted(set(re.findall(r'10\.5281/zenodo\.\d+',body,re.I))),
        lean=lean,topics=tags,checked=dt.date.today().isoformat())

import subprocess, tempfile
from zoneinfo import ZoneInfo

def inspect_history(folder,r):
    def git(*args):
        return subprocess.check_output(['git','-C',folder,*args],timeout=30).decode('utf8','replace')
    wanted={m['declaration'] for m in r.get('members',[])}
    result={}
    for row in git('log','--reverse','--first-parent','--format=%H %ct').splitlines():
        sha,epoch=row.split()
        when=dt.datetime.fromtimestamp(int(epoch),dt.timezone.utc)
        stamp=dict(sha=sha,commit=r['url']+'/commit/'+sha,utc=when.strftime('%Y-%m-%dT%H:%M:%SZ'),
                   colombia=when.astimezone(ZoneInfo('America/Bogota')).isoformat())
        files=git('ls-tree','-r','--name-only','-z',sha).strip('\0').split('\0')
        for path in files:
            if not path.endswith('.lean') or path.split('/')[-1]=='lakefile.lean' or '.lake/' in path: continue
            code=git('show',sha+':'+path)
            for i,line in enumerate(code.splitlines(),1):
                m=re.match(r'^\s*(?:@\[[^\]]*\]\s*)?(?:(?:private|protected|noncomputable)\s+)*(?:theorem|lemma)\s+([^\s:(\[]+)',line)
                if not m: continue
                name=m[1]
                entry=dict(stamp,declaration=name,source=r['url']+'/blob/'+sha+'/'+quote(path)+'#L'+str(i))
                result.setdefault('first_lean',entry)
                if name in wanted:
                    result.setdefault('declarations',{})[name]=entry
                    wanted.remove(name)
        if result and not wanted: break
    if wanted: raise ValueError('Missing historical declarations')
    return result or {'status':'no matching Lean declaration'}

def histories(records):
    queue=[r for r in records.values() if r.get('checked') and not r.get('history')]
    print('Historical scans queued',len(queue),flush=True)
    for r in queue[:200]:
        try:
            with tempfile.TemporaryDirectory() as folder:
                subprocess.run(['git','clone','--quiet','--bare','--single-branch','--no-tags','--branch',r['branch'],
                                'https://github.com/'+OWNER+'/'+r['name']+'.git',folder],check=True,timeout=75)
                r['history']=inspect_history(folder,r)
        except (subprocess.SubprocessError,OSError,ValueError) as e:
            print('History pending',r['name'],str(e)[:100])

def timeline(r,member=None):
    h=r.get('history',{})
    first=h.get('declarations',{}).get(member['declaration']) if member and 'declaration' in member else h.get('first_lean')
    return dict(repository_created_utc=r['created'],first_lean=first,zenodo_dates=r.get('zenodo_dates',{}))

def chronology(t):
    first=t['first_lean']
    parts=['GitHub · '+t['repository_created_utc']]
    if first:
        parts+=['[Primer registro Lean · '+first['utc']+']('+first['commit']+')',
                'Colombia · '+first['colombia'],'[Fuente histórica]('+first['source']+')']
    else: parts.append('Sin fecha Lean verificada')
    for doi,date in sorted(t['zenodo_dates'].items()):
        parts.append('[Zenodo · '+date+'](https://doi.org/'+doi+')')
    return '  \n'.join(parts)

def fill_dates(records):
    budget=40
    for r in records.values():
        for doi in r.get('zenodo',[]):
            if doi in r.get('zenodo_dates',{}) or not re.fullmatch(r'10\.5281/zenodo\.\d+',doi): continue
            if not budget: return
            budget-=1
            for url in ['https://api.datacite.org/dois/'+doi,'https://zenodo.org/api/records/'+doi.split('.')[-1]]:
                try:
                    with urlopen(Request(url,headers={'User-Agent':'MILO-Index/1.0 ('+HOME+')'}),timeout=10) as f:
                        payload=json.load(f)
                    if 'data' in payload:
                        info=payload['data']['attributes']
                        if info['doi'].lower()!=doi.lower(): continue
                        date=next((d['date'] for d in info.get('dates') or [] if d.get('dateType')=='Issued'),None) or info.get('published','')
                    else:
                        if doi not in (payload.get('doi'),payload.get('conceptdoi')): continue
                        date=payload['metadata']['publication_date']
                    if re.fullmatch(r'\d{4}-\d\d-\d\d',date):
                        r.setdefault('zenodo_dates',{})[doi]=date
                        break
                except (OSError,ValueError,KeyError,TypeError): pass

def zenodo(records):
    # Match registered DOI metadata by exact repository URL. Never match on number alone.
    mapping={r['url'].lower():r for r in records.values()}
    endpoint='https://api.datacite.org/dois?page[size]=250&query='
    q='prefix:10.5281 AND (relatedIdentifiers.relatedIdentifier:*ojco142857* OR creators.nameIdentifiers.nameIdentifier:*0009-0006-4857-2093*)'
    url=endpoint+quote(q)
    try:
        for _ in range(50):
            if not url or not url.startswith('https://api.datacite.org/'): break
            with urlopen(Request(url,headers={'User-Agent':'MILO-Index/1.0 ('+HOME+')'}),timeout=25) as f:
                page=json.load(f)
            for item in page['data']:
                info=item['attributes']
                doi=info['doi']
                if not re.fullmatch(r'10\.5281/zenodo\.\d+',doi): continue
                for ref in info.get('relatedIdentifiers') or []:
                    if ref.get('relationType') not in ('IsSupplementTo','IsIdenticalTo','IsDerivedFrom','IsVersionOf'): continue
                    target=ref.get('relatedIdentifier','').lower().split('/tree/')[0].rstrip('/').removesuffix('.git')
                    if target in mapping:
                        r=mapping[target]
                        issued=next((d['date'] for d in (info.get('dates') or []) if d.get('dateType')=='Issued'),None)
                        date=issued or info.get('published') or ''
                        if re.fullmatch(r'\d{4}-\d\d-\d\d',date):
                            r.setdefault('zenodo_dates',{})[doi]=date
                        r['zenodo']=sorted(set(r.get('zenodo',[])+[doi]))
            url=page.get('links',{}).get('next')
    except (OSError,KeyError,ValueError,TypeError) as e:
        print('DataCite unavailable:',str(e)[:100])
    # The Zenodo badge is keyed by the stable numeric repository ID.
    budget=150
    for key,r in records.items():
        if r.get('zenodo') or not budget: continue
        budget-=1
        try:
            with urlopen('https://zenodo.org/badge/'+str(int(key))+'.svg',timeout=8) as f:
                badge=f.read(50000).decode('utf8','replace')
            match=re.search(r'10\.5281/zenodo\.\d+',badge)
            if match: r['zenodo']=[match[0]]
        except HTTPError as e:
            if e.code!=404:
                print('Zenodo badge response',e.code)
                break
        except OSError: break
        time.sleep(1)
    print('Repositories linked to Zenodo:',sum(bool(r.get('zenodo')) for r in records.values()))

def collect(old,limit):
    inv=inventory()
    if len(inv)<len(old)*0.9: raise ValueError('Unexpected inventory drop, review before publishing')
    out={}
    queue=[]
    for key,r in inv.items():
        prev=old.get(key,{})
        same=all(prev.get(k,v if k=='kind' else None)==v for k,v in r.items())
        out[key]=dict(prev if same else {},**r)
        if prev.get('zenodo'): out[key]['zenodo']=prev['zenodo']
        if (r.get("kind")=="block" and not prev.get("members")) or not same or not prev.get('checked') or os.getenv('AUDIT')=='true':
            queue.append(key)
    queue.sort(key=lambda k:(out[k].get('checked',''),-int(k)))
    for key in queue[:limit]:
        try: out[key].update(enrich(out[key]))
        except ValueError: print('Pending tree:',out[key]['name'])
    return out

def write(path,data):
    Path(path).parent.mkdir(parents=True,exist_ok=True)
    Path(path).write_text(data if isinstance(data,str) else json.dumps(data,ensure_ascii=False,sort_keys=True)+'\n',encoding='utf8')

def render(records):
    import hashlib
    rows=sorted(records.items(),key=lambda x:int(x[0]))
    latest=sorted(records.values(),key=lambda r:r['created'],reverse=True)[:30]
    pending=sum('checked' not in r for r in records.values())
    topics={}
    blocks=[]
    db=sqlite3.connect(':memory:')
    db.execute('CREATE TABLE catalog(id INTEGER PRIMARY KEY, number, name TEXT, url TEXT, metadata TEXT)')
    db.execute('CREATE INDEX by_number ON catalog(number)')
    for i in range(0,len(rows),100):
        block=dict(rows[i:i+100])
        name=f'blocks/{i//100+1:05}'
        write(name+'.json',block)
        md=['# MILO · '+str(i+1)+'–'+str(i+len(block)),'[Index](../README.md)']
        for key,r in block.items():
            db.execute('INSERT INTO catalog VALUES(?,?,?,?,?)',(int(key),r['number'],r['name'],r['url'],json.dumps(r,ensure_ascii=False)))
            for t in r.get('topics',[]): topics.setdefault(t,[]).append(key)
            md.append('### ['+r['name']+']('+r['url']+')')
            md.append(escape(r.get('title',r['description'])))
            md.append(chronology(timeline(r)))
            if r.get('summary'): md.append(escape(r['summary']))
            if r.get('zenodo'): md.append('Zenodo · '+' · '.join('['+d+'](https://doi.org/'+d+')' for d in r['zenodo']))
            if r.get('doi_mentions'): md.append('DOI mentions · '+' · '.join('['+d+'](https://doi.org/'+d+')' for d in r['doi_mentions']))
        write(name+'.md','\n\n'.join(md)+'\n')
        blocks.append(dict(url=RAW+name+'.json',path=name+'.json',count=len(block),sha256=hashlib.sha256(Path(name+'.json').read_bytes()).hexdigest()))
    assert db.execute('SELECT count(*) FROM catalog').fetchone()[0]==len(rows)
    import gzip
    db.execute('CREATE TABLE chronology(number,repository_id INTEGER,created_utc TEXT,first_lean_utc TEXT,colombia TEXT,commit_url TEXT,source TEXT,zenodo_dates TEXT)')
    def add_date(number,key,t):
        first=t['first_lean'] or {}
        db.execute('INSERT INTO chronology VALUES(?,?,?,?,?,?,?,?)',(number,int(key),t['repository_created_utc'],first.get('utc'),first.get('colombia'),first.get('commit'),first.get('source'),json.dumps(t['zenodo_dates'])))
    by_id={}
    groups=[]
    db.execute('CREATE TABLE theorems(number INTEGER, repository_id INTEGER, declaration TEXT, source TEXT, PRIMARY KEY(number,repository_id))')
    for key,r in rows:
        if r.get('kind')=='series': add_date(r['number'],key,timeline(r))
        members=r.get('members',[])
        if isinstance(r['number'],int):
            members=[dict(number=r['number'],source=r['url'])]
        if r.get('kind')=='block':
            groups.append((r,members))
        for member in members:
            n=member['number']
            ref=dict(chronology=timeline(r,member),repository_id=key,repository=r['url'],collection=r['number'],**member)
            add_date(n,key,ref["chronology"])
            by_id.setdefault(n,[]).append(ref)
            db.execute('INSERT INTO theorems VALUES(?,?,?,?)',(n,int(key),member.get('declaration'),member['source']))
    pages=[]
    ids=sorted(by_id)
    for start in range(0,len(ids),100):
        subset=ids[start:start+100]
        path='blocks/theorems-'+str(start//100+1).zfill(5)
        label=str(subset[0])+'–'+str(subset[-1])
        pages.append(dict(first=subset[0],last=subset[-1],count=len(subset),url=RAW+path+'.json',markdown=path+'.md'))
        write(path+'.json',{n:by_id[n] for n in subset})
        listing=['# MILO · '+label,'[Index](../README.md)']
        for n in subset:
            listing.append('## Theorem '+str(n))
            for ref in by_id[n]:
                r=records[ref['repository_id']]
                if 'declaration' in ref:
                    listing.append('['+r['number']+']('+r['url']+') · [Lean '+chr(96)+ref['declaration']+chr(96)+']('+ref['source']+')')
                else:
                    listing.append('['+r['name']+']('+r['url']+') · '+escape(r.get('title') or r['description']))
                listing.append(chronology(ref['chronology']))
        write(path+'.md','\n\n'.join(listing)+'\n')
    group_md=[]
    for r,members in groups:
        group_md.append('**['+r['number']+']('+r['url']+') · '+str(len(members))+' teoremas**  \n'+' · '.join('[#'+str(m['number'])+']('+m['source']+')' for m in members))
    data=gzip.compress(db.serialize(),compresslevel=5,mtime=0)
    if len(data)>90000000: raise ValueError('Split database before publishing')
    Path('catalog.db.gz').write_bytes(data)
    db.close()
    dated=sum(any(ref['chronology']['first_lean'] for ref in refs) for refs in by_id.values())
    dated_z=sum(bool(r.get('zenodo_dates')) for r in records.values())
    write('index.json',dict(dated_theorems=dated,dated_zenodo_repositories=dated_z,author=AUTHOR,title=TITLE,theorem_count=len(ids),theorem_pages=pages,count=len(rows),pending=pending,blocks=blocks,topics=RAW+'topics.json',latest=RAW+'latest.json'))
    write('topics.json',topics)
    write('latest.json',latest)
    write('llms.txt',f'# {TITLE}\n\n> Public research metadata by {AUTHOR}. Follow theorem_pages[].url for individual theorems and blocks[].url in the JSON index. Cite original sources, check assumptions.\n\n- [Index]({RAW}index.json)\n- [Recent]({RAW}latest.json)\n- [Topics]({RAW}topics.json)\n')
    write('CITATION.cff',f"""cff-version: 1.2.0
message: "Cite individual theorems from their original sources."
title: "{TITLE}"
authors:
  - family-names: Rojas Aviles
    given-names: Guillermo Antonio
    orcid: "https://orcid.org/0009-0006-4857-2093"
repository-code: "{HOME}"
""")
    def add(node,k,v): ET.SubElement(node,k).text=v
    rss=ET.Element('rss',version='2.0')
    channel=ET.SubElement(rss,'channel')
    atom=ET.Element('feed',xmlns='http://www.w3.org/2005/Atom')
    add(atom,'id',HOME)
    add(atom,'title',TITLE)
    add(atom,'updated',latest[0]['created'])
    add(ET.SubElement(atom,'author'),'name',AUTHOR)
    ET.SubElement(atom,'link',href=RAW+'atom.xml',rel='self')
    add(channel,'title',TITLE)
    add(channel,'link',HOME)
    add(channel,'description','Latest MILO repositories by creation date')
    for r in latest:
        item=ET.SubElement(channel,'item')
        entry=ET.SubElement(atom,'entry')
        for node in (item,entry): add(node,'title',r.get('title',r['name']))
        add(item,'link',r['url'])
        add(item,'guid',r['url'])
        add(item,'pubDate',format_datetime(dt.datetime.fromisoformat(r['created'])))
        add(entry,'id',r['url'])
        add(entry,'updated',r['created'])
        ET.SubElement(entry,'link',href=r['url'])
    site=ET.Element('urlset',xmlns='http://www.sitemaps.org/schemas/sitemap/0.9')
    for b in blocks: add(ET.SubElement(site,'url'),'loc',b['url'])
    for file,node in [('feed',rss),('atom',atom),('sitemap',site)]:
        ET.ElementTree(node).write(file+'.xml',encoding='utf-8',xml_declaration=True)
        ET.parse(file+'.xml')
    write('README.md',f"""# {TITLE}

**{len(ids):,} distinct numbered theorems / teoremas numerados distintos** · **{len(rows):,} public repositories** · {len(rows)-pending:,} scanned for source files · {pending:,} pending · {sum(bool(r.get("zenodo")) for r in records.values())} linked to Zenodo

[Guillermo Antonio Rojas Aviles](https://orcid.org/0009-0006-4857-2093) · [Proyecto MILO](https://cuadradosmagicos3x3.com/)

Research on 3×3 magic squares of distinct perfect squares, prime factors of the center, modular obstructions and Lean 4 formalization. Each entry links to the author's original repository.

Catálogo de cuadrados mágicos de cuadrados perfectos distintos. Cada registro representa un repositorio. Para citar un teorema, consulte el enunciado, las hipótesis y el DOI en la fuente original.

## Chronology / Cronología

**{dated} de {len(ids)} teoremas con fecha Lean** · {dated_z} repositorios con fecha de publicación de Zenodo según DataCite o Zenodo.

Cada entrada muestra la creación del repositorio, la hora del commit en UTC y Colombia y el enlace al código histórico. Para cada bloque se busca la declaración exacta de cada teorema. Para cada repositorio individual o serie se identifica el primer commit con una línea de declaración Lean de teorema o lema. Se recorre la rama predeterminada por su primer padre. La fecha Git no acredita por sí sola la primera difusión pública ni la prioridad científica. Zenodo se muestra por DOI y sin hora cuando solo se dispone del día.

First Lean evidence uses Git committer time, not a public release timestamp. See the chronology field in each theorem entry and the SQLite chronology table. Dates for shared Zenodo records apply to the whole collection.

## Theorem index / Índice por número

"""+' · '.join('['+str(p['first'])+'–'+str(p['last'])+']('+p['markdown']+')' for p in pages)+"""

## MILO blocks / Teoremas por bloque

Cada número abre la declaración Lean. El índice cuenta cada número una vez y conserva sus fuentes. Las series como N2 se registran aparte.

"""+'\n\n'.join(group_md)+"""

## Latest repositories / Últimos repositorios

"""+'\n'.join('- '+r['created'][:10]+' · ['+r['name']+']('+r['url']+')' for r in latest[:10])+f"""

## Repository inventory / Inventario de repositorios

Ordered by GitHub repository ID. Each link shows up to 100 records.

"""+' · '.join(f"[{i*100+1}–{i*100+b['count']}]("+b['path'].replace('.json','.md')+')' for i,b in enumerate(blocks))+f"""

## Machine access

[JSON index]({RAW}index.json) · [Topics]({RAW}topics.json) · [Recent]({RAW}latest.json) · [RSS]({RAW}feed.xml) · [Atom]({RAW}atom.xml) · [llms.txt]({RAW}llms.txt) · [SQLite, gzip]({RAW}catalog.db.gz) · [Checksums]({RAW}manifest.json)

Read theorem_pages[].url in index.json for individual theorem IDs and sources. For repositories fetch each blocks[].url. Each JSON object maps GitHub IDs to records. Topic lists use the same IDs. After decompression query SQLite with SELECT * FROM theorems WHERE number = 1366. The sitemap lists raw block URLs for crawlers.

Metadata comes from public non-fork repositories owned by {OWNER} matching MILO-Theorem-N, MILO-Teorema-N, MILO-Block-N or 3x3-Magic-Squares-of-Squares…N followed by digits. The zenodo field uses DataCite repository links or Zenodo badges by repository ID. DOI mentions in README files may include unrelated references. Titles and abstracts are extracted when available. Topics are heuristic. Lean links indicate files, not proof verification. Missing checked dates indicate pending enrichment.

GitHub Actions checks inventory every six hours and rotates through older records on Sundays. Only changed or pending records need detailed requests during normal runs. A failed build leaves the published commit intact.
""")
    files=['index.json','topics.json','latest.json','catalog.db.gz','feed.xml','atom.xml','sitemap.xml','llms.txt','README.md','CITATION.cff']+list(map(str,Path('blocks').glob('*')))
    write('manifest.json',{f:hashlib.sha256(Path(f).read_bytes()).hexdigest() for f in sorted(files)})
    print(len(rows),'records',pending,'pending',len(blocks),'blocks',len(data),'database bytes')

def read_old():
    import hashlib
    old={}
    if Path('index.json').exists():
        idx=json.loads(Path('index.json').read_text())
        for b in idx['blocks']:
            raw=Path(b['path']).read_bytes()
            assert hashlib.sha256(raw).hexdigest()==b['sha256']
            old.update(json.loads(raw))
        assert len(old)==idx['count']
    return old

if __name__=='__main__':
    if len(sys.argv)>1:
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            os.chdir(tmp)
            n=int(sys.argv[1])
            mock={str(i):dict(number=i,name=f'MILO-Theorem-{i}',url=f'https://github.com/example/test-{i}',created='2026-01-01T00:00:00Z',checked='2026-01-01',description='a & b',topics=['Lean 4'],summary='test '*100,lean=[f'https://github.com/example/test-{i}/blob/main/Test.lean']) for i in range(1,n+1)}
            render(mock)
            assert read_old()==mock
            inventory=lambda:{k:{field:v[field] for field in ('number','name','url','created','description')} for k,v in mock.items()}
            assert collect(mock,100)==mock
            mock[str(n+1)]=dict(mock['1'],number=n+1,name='new')
            enrich=lambda r:dict(checked='new')
            updated=collect(read_old(),100)
            assert len(updated)==n+1 and updated[str(n+1)]['checked']=='new'
            render(updated)
            assert read_old()==updated
    else:
        import shutil
        records=collect(read_old(),int(os.getenv('LIMIT','300')))
        zenodo(records)
        fill_dates(records)
        histories(records)
        if Path('blocks').exists(): shutil.rmtree('blocks')
        render(records)
        assert read_old()==records
