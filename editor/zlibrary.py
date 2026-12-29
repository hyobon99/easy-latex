"""Zotero local API or immutable in-memory snapshot. Never writes to a Zotero database."""
from __future__ import annotations
from i18n import tr
from dataclasses import dataclass,field,asdict
from pathlib import Path
from contextlib import closing
import html,unicodedata,re,json,urllib.request,urllib.parse,urllib.error,sqlite3,os,time
from collections import Counter, defaultdict
from workspace import read_text,atomic
from manuscript import bibliography,brace_end
from notation import CITE
from localapps import zotero_path,zotero_db
from zotero_store import is_project

DEFAULT=''
KEY=re.compile(r'^[A-Z0-9]{8}$')
TEX_KEY=re.compile(r'^[a-zA-Z][\w:.-]*$',re.ASCII)
def plain(s):
    s=html.unescape(html.unescape(str(s or '')))
    s=re.sub(r'(?i)</?(?:inf|sup|sub|i|b|em|strong|span|small|sc|math|mml:\w+|jats:\w+)(?:\s+[^>]*)?>','',s)
    s=re.sub(r'[\u2010\u2011\u2212]','-',s)
    return ' '.join(s.replace('\xa0',' ').replace('\u200b','').split())
def norm(s):
    return re.sub('[^0-9a-z가-힣]','',unicodedata.normalize('NFKD',plain(s).casefold()))
def title_id(s):
    return norm(re.sub(r"\\(?:[a-zA-Z]+|[\"'~^])\{?([A-Za-z])\}?",r'\1',s))
def doi(s):
    m=re.search(r'10\.\d{4,9}/[^\s<>?#{}]+',urllib.parse.unquote(str(s or '').replace('\\_','_')),re.I)
    return m[0].strip().rstrip('.,;').casefold() if m else ''
def year(s):
    m=re.search(r'\b(1[6-9]\d{2}|20\d{2}|21\d{2})\b',str(s or ''))
    return m[0] if m else ''
def tex(s):
    safe={'\\':r'\textbackslash{}','&':r'\&','%':r'\%','#':r'\#','$':r'\$','_':r'\_',
          '{':r'\{','}':r'\}','~':r'\textasciitilde{}','^':r'\textasciicircum{}',
          '–':'--','—':'---','α':r'$\alpha$','β':r'$\beta$','γ':r'$\gamma$','μ':r'$\mu$','µ':r'$\mu$',
          '₂':r'$_2$','₀':r'$_0$','₁':r'$_1$','°':r'$^\circ$','≠':r'$\ne$','≤':r'$\le$','≥':r'$\ge$',
          '→':r'$\rightarrow$','×':r'$\times$','∞':r'$\infty$','−':'-'}
    return ''.join(safe.get(c,c) for c in plain(s))
def url_of(d,u):
    if d:return 'https://doi.org/'+d
    if u.startswith(('https://','http://')):return u
    return ''
def urltex(u):
    return urllib.parse.quote(u,safe=":/?=.,_-~+!();@&$#%").replace('%',r'\%').replace('#',r'\#').replace('&',r'\&')
def initials(given):
    return ' '.join('-'.join(p[0].upper() for p in s.split('-') if p) for s in plain(given).split() if s)
def authors_of(persons,bib=False):
    names=[]
    for last,first in persons:
        if last:
            if bib:names.append(tex(last)+', '+tex(first) if first else '{'+tex(last)+'}')
            else:names.append(tex(last)+((' '+tex(initials(first))) if first else ''))
    if bib:return ' and '.join(names)
    if len(names)>10:return names[0]+r' \textit{et al}'
    return ', '.join(names[:-1])+' and '+names[-1] if len(names)>1 else ''.join(names)

@dataclass
class Entry:
    zk:str=''
    kind:str='journalArticle'
    title:str=''
    authors:list=field(default_factory=list)
    year:str=''
    venue:str=''
    abbr:str=''
    volume:str=''
    number:str=''
    pages:str=''
    publisher:str=''
    doi:str=''
    url:str=''
    folders:list=field(default_factory=list)
    pdf:str=''
    citekey:str=''
    @property
    def author(self):
        return (self.authors[0][0]+(' et al.' if len(self.authors)>1 else '')) if self.authors else '—'
    @property
    def browse(self):return ('zotero://select/library/items/'+self.zk if KEY.fullmatch(self.zk) else '')
    @property
    def pdfurl(self):return ('zotero://open-pdf/library/items/'+self.pdf if KEY.fullmatch(self.pdf) else '')
    @property
    def search(self):
        return ' '.join((self.zk,self.pdf,self.citekey,self.title,self.year,self.venue,self.abbr,self.doi,self.url,*[' '.join(a) for a in self.authors])).casefold()
    def key_for(self,used):
        base=self.citekey if TEX_KEY.fullmatch(self.citekey) else ''
        if not base:
            stem=self.authors[0][0] if self.authors else ''
            stem=re.sub('[^a-zA-Z]','',unicodedata.normalize('NFKD',stem))[:24]
            base=(stem or 'Z'+self.zk)+(self.year or 'Undated')
        key=base;n=0;reserved={k.lower() for k in used}
        while key.lower() in reserved:
            n+=1
            key=base+(chr(n+64) if n<=26 else str(n))
        return key
    def bibtex(self,key):
        if not TEX_KEY.fullmatch(key):raise ValueError(tr('Unsupported citation key.'))
        typ={'journalArticle':'article','book':'book','bookSection':'incollection','conferencePaper':'inproceedings',
             'report':'techreport','thesis':'phdthesis'}.get(self.kind,'misc')
        venue={'article':'journal','inproceedings':'booktitle','incollection':'booktitle'}.get(typ,'howpublished')
        fields={'author':authors_of(self.authors,True),'title':'{'+tex(self.title)+'}','year':self.year,
                venue:tex(self.venue),'volume':tex(self.volume),'number':tex(self.number),
                'pages':re.sub(r'(?<=\d)[–\-\s]+(?=\d)','--',tex(self.pages)),
                'publisher':tex(self.publisher),'doi':self.doi if not re.search(r'[{}\\%#]',self.doi) else '',
                'url':urltex(url_of(self.doi,self.url))}
        return '@'+typ+'{'+key+',\n'+',\n'.join('  '+k+' = {'+v+'}' for k,v in fields.items() if v)+'\n}'
    def bibitem(self,key):
        if not TEX_KEY.fullmatch(key) or not self.title:raise ValueError(tr('Missing reference title or citation key.'))
        reach=url_of(self.doi,self.url)
        title=tex(self.title)
        name=authors_of(self.authors)
        authors=(' '.join(x for x in [name,self.year] if x)).strip()
        if reach:title=r'\href{'+urltex(reach)+'}{'+title+'}'
        venue=self.abbr or self.venue or self.publisher
        info=[]
        if venue:info.append(r'\textit{'+tex(venue)+'}')
        if self.volume:info.append(r'\textbf{'+tex(self.volume)+'}')
        if self.pages:info.append(re.sub(r'(?<=\d)[\-–]+(?=\d)','--',tex(self.pages)))
        if not info:info=[''] if reach else [tex(self.kind)]
        return '\n'.join(x for x in (r'\bibitem{'+key+'}',authors,title+('' if self.title.endswith(('.','?','!')) else '.'),' '.join(info)) if x)

def entry(key,raw,authors,folders,pdf):
    def get(*keys):
        return next((plain(raw[x]) for x in keys if raw.get(x)), '')
    venue=get('publicationTitle','proceedingsTitle','bookTitle','conferenceName','repository','institution','university','websiteTitle')
    return Entry(key,get('itemType'),get('title'),[(plain(x),plain(y)) for x,y in authors if x or y],
           year(get('date')),venue,get('journalAbbreviation'),get('volume'),get('issue','number'),get('pages','articleNumber'),
           get('publisher'),doi(get('DOI') or get('url')),get('url'),list(folders),pdf,get('citationKey'))
@dataclass
class Library:
    items:list
    collections:dict
    mode:str
    detail:str=''
    @property
    def selected(self):
        return next((k for k,v in self.collections.items() if DEFAULT and v.casefold()==DEFAULT),next(iter(self.collections),''))
    def group(self,folder=None):
        folder=self.selected if folder is None else folder
        return [q for q in self.items if not folder or folder in q.folders]

class LocalRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*a,**kw):return None
def request_api(path):
    url='http://127.0.0.1:23119/api/'+path
    op=urllib.request.build_opener(urllib.request.ProxyHandler({}),LocalRedirect)
    req=urllib.request.Request(url,headers={'Zotero-API-Version':'3','Accept':'application/json'})
    with op.open(req,timeout=4) as f:return json.loads(f.read())
def apiread(get=request_api):
    def allitems(resource):
        result=[]
        while True:
            offset=len(result)
            chunk=get('users/0/'+resource+('?limit=100&start=%d'%offset))
            if not isinstance(chunk,list):raise RuntimeError(tr("Check Zotero's response."))
            if offset and chunk and chunk[0].get('key')==result[0].get('key'):raise RuntimeError(tr('Duplicate Zotero page'))
            result+=chunk
            if len(chunk)<100:break
        return result
    folders={c['key']:c['data']['name'] for c in allitems('collections') if not c['data'].get('deleted')}
    data=allitems('items');files={}
    for obj in data:
        o=obj['data']
        if o.get('itemType')=='attachment' and o.get('contentType')=='application/pdf' and not o.get('deleted'):
            files.setdefault(o.get('parentItem'),obj['key'])
    items=[]
    for obj in data:
        d=obj['data'];key=obj['key']
        if d.get('deleted') or d.get('itemType') in ('annotation','attachment','note') or not d.get('title') or is_project(d):continue
        people=[(p.get('lastName',p.get('name','')),p.get('firstName','')) for p in d.get('creators',[]) if p.get('creatorType') in ('author','inventor','programmer','presenter','contributor')]
        items.append(entry(key,d,people,d.get('collections',[]),files.get(key,'')))
    return Library(items,folders,tr('Zotero local API'))

def immutable_copy(file):
    # Read a consistent committed rollback-mode database. No writes or SQLite locks on the live file.
    file=Path(file)
    journal=Path(str(file)+'-journal')
    def stable():
        if Path(str(file)+'-wal').exists():return False
        if not journal.exists():return True
        with journal.open('rb') as f:return not any(f.read(8))
    if not file.exists():raise FileNotFoundError(str(file))
    if file.stat().st_size>256*1024**2:raise RuntimeError(tr('Large library. Use the Zotero local API.'))
    for _ in range(6):
        if stable():
            raw=file.read_bytes()
            if stable() and file.read_bytes()==raw and stable():break
        time.sleep(.18)
    else:raise RuntimeError(tr('Zotero is saving your library. Refresh in a moment.'))
    c=sqlite3.connect(':memory:')
    try:
        c.deserialize(raw)
        c.execute('pragma query_only=ON')
        c.execute('pragma trusted_schema=OFF')
        if c.execute('pragma quick_check').fetchone()[0]!='ok':raise RuntimeError(tr('Cannot verify the library copy.'))
    except BaseException:c.close();raise
    return c
def dbread(file):
    with closing(immutable_copy(file)) as c:
        lid=c.execute("select libraryID from libraries where type='user'").fetchone()[0]
        folders={k:name for k,name in c.execute("select key,collectionName from collections where libraryID=? and collectionID not in (select collectionID from deletedCollections)",(lid,))}
        base={i:(k,t) for i,k,t in c.execute("""select itemID,items.key,typeName from items join itemTypes using(itemTypeID)
               where items.libraryID=? and typeName not in ('attachment','note','annotation')
               and itemID not in (select itemID from deletedItems)""",(lid,))}
        values=defaultdict(dict);contributors=defaultdict(list);members=defaultdict(list);files={}
        for i,k,v in c.execute("""select itemID,fieldName,value from itemData join fields using(fieldID)
                join itemDataValues using(valueID) join items using(itemID) where items.libraryid=?
                and fieldName in ('title','extra','DOI','date','url','publicationTitle','proceedingsTitle','bookTitle','conferenceName',
                'repository','institution','university','websiteTitle','journalAbbreviation','volume','issue','number',
                'publisher','citationKey','articleNumber','pages')""",(lid,)):
            if i in base:values[i][k]=v
        for i,a,b in c.execute("""select itemID,lastName,firstName from itemCreators join creators using(creatorID)
               join creatorTypes using(creatorTypeID) where creatorType in ('author','inventor','programmer','presenter','contributor')
               order by itemID,orderIndex"""):
            if i in base:contributors[i].append((a,b))
        for i,k in c.execute("select itemID,collections.key from collectionItems join collections using(collectionID) where libraryID=?",(lid,)):
            if i in base and k in folders:members[i].append(k)
        for parent,k in c.execute("""select parentItemID,items.key from itemAttachments join items using(itemID)
              where contentType='application/pdf' and libraryID=? and itemID not in (select itemID from deletedItems)
              order by itemID""",(lid,)):
            if parent in base:files.setdefault(parent,k)
        items=[]
        for i,(key,kind) in base.items():
            if values[i].get('title'):
                values[i]['itemType']=kind
                if is_project(values[i]):continue
                items.append(entry(key,values[i],contributors[i],members[i],files.get(i,'')))
        return Library(items,folders,tr('Zotero file · Read-only'))
def fetch(file=None):
    # A leftover profile alone never activates an integration.
    if not zotero_path():return None
    if file:
        chosen=Path(file)
        if not chosen.is_absolute() or str(chosen).startswith(chr(92)*2) or chosen.suffix.lower()!='.sqlite':
            raise ValueError(tr('Choose the Zotero library file on this computer.'))
        lib=dbread(chosen);lib.detail=str(chosen)
        return lib
    try:
        result=apiread()
        result.detail=tr('Reads the personal library from Zotero running on this computer.')
        return result
    except Exception:
        path=zotero_db()
        if not path.is_file():
            raise FileNotFoundError(tr('Set up your library in Zotero and refresh, or select a data file in Reference tools.')) from None
        lib=dbread(path)
        lib.detail=tr('Loaded a saved copy of the library. ')+str(path)
        return lib

BITEM=re.compile(r'(?m)^[ \t]*\\bibitem(?:\[[^]]*\])?\{([^{}]+)\}')
BIB_ENTRY=re.compile(r'(?mi)^[ \t]*@([a-z]+)\s*\{\s*([^,\s]+)\s*,')
EXTERNAL=re.compile(r'\\(?:bibliography|addbibresource)\s*(?:\[[^\]]*\]\s*)?\{[^{}]+\}')
def cite_lines(s):
    for n,line in enumerate(s.splitlines(),1):
        active=re.sub(r'(?<!\\)%.*$', '',line)
        for m in CITE.finditer(active):
            for key in m[1].split(','):
                if key.strip():
                    yield key.strip(),n,active.strip()

def cite_order(s):
    return [k for k,n,row in cite_lines(s) if k!='*']

def project_document(pr,text=None,bib=None,links=None):
    from paper_files import dependencies,bib_path
    src=read_text(pr.main) if text is None else text
    if links is None:
        from provenance import load
        links=load(pr.links)
    if bib is None:bib=read_text(bib_path(pr.paper,src))
    data=dependencies(pr,src)
    extra={}
    subfiles={}
    for name in sorted(data.names):
        p=pr.paper/name
        if p.suffix.lower()=='.bib' and p!=pr.bib:
            extra[name]=read_text(p)
        elif name!='main.tex' and p.suffix.lower() in ('.tex','.ltx'):
            subfiles[name]=read_text(p)
    return Document(src,bib,links,extra,subfiles)

def bibblocks(raw):
    bykey={}
    for match in BIB_ENTRY.finditer(raw):
        if match[1].lower() in ('comment','string','preamble'):continue
        end=brace_end(raw,raw.index('{',match.start()))
        if not end:continue
        bykey[match[2]]=(match.start(),end,raw[match.start():end])
    return bykey
def field_for(raw,name):
    m=re.search(r'(?i)(?:,|\n)\s*'+name+r'\s*=\s*',raw)
    if not m:return ''
    pos=m.end()
    if pos<len(raw) and raw[pos]=='{':
        stop=brace_end(raw,pos)
        if stop:return raw[pos+1:stop-1].strip('{}')
    if pos<len(raw) and raw[pos]=='"':
        i=pos+1
        while i<len(raw):
            if raw[i]=='"' and raw[i-1]!='\\':return raw[pos+1:i]
            i+=1
    return raw[pos:].split(',')[0].split('\n')[0].strip('"{} \t')
def tex_plain(s):
    accents={'"':'\u0308',"'":'\u0301',chr(96):'\u0300','^':'\u0302','~':'\u0303','=':'\u0304'}
    def display(m):
        return unicodedata.normalize('NFC',m[2]+accents[m[1]])
    s=re.sub(r"""\\(["'\x60^~=])\{?([A-Za-z])\}?""",display,s)
    return re.sub(r'\\(?:emph|textbf|textit|mathrm|textrm|textsf)\s*','',s).replace(r'\&','&').replace(r'\%','%').replace(r'\_','_').replace('{','').replace('}','')
def keymap(src):
    return {row[2]:row for row in bibliography(src)}
@dataclass
class DocRef:
    key:str
    number:int
    line:int
    raw:str
    bib:str
    title:str
    doi:str
    year:str
    authors:str
    count:int
    zk:str=''
    @property
    def search(self):return ' '.join((self.key,str(self.number),self.title,self.doi,self.authors,self.year,self.raw,str(self.zk))).casefold()
class Document:
    """Retain hand-edited IOP entries and use the first appearance of each key for numbering."""
    def __init__(self,text,bib,links=None,extra=None,subfiles=None):
        self.text,self.bib=text,bib
        self.links=dict(links or {})
        self.bitems=bibblocks(bib)
        self.refs={}
        self.duplicates=[]
        self.extra=extra or {}
        self.subfiles=subfiles or {}
        self.secondary={}
        self.locations=defaultdict(list)
        self.cited=[]
        self.all_refs=False
        for filename,source in {'main.tex':text,**self.subfiles}.items():
            for k,n,line in cite_lines(source):
                if k=='*':
                    self.all_refs=True
                    continue
                self.cited.append(k)
                self.locations[k].append((filename,n,line))
        self.count=Counter(self.cited)
        self.missing=[]
        begin=re.search(r'(?m)^[ \t]*\\begin\{thebibliography\}\{[^{}]*\}',text)
        end=re.search(r'(?m)^[ \t]*\\end\{thebibliography\}',text)
        self.valid=bool(begin and end and begin.start()<end.start())
        self.start=begin.start() if self.valid else len(text)
        self.stop=end.start() if self.valid else len(text)
        matches=list(BITEM.finditer(text,self.start,self.stop))
        self.before=matches[0].start() if matches else self.stop
        for i,m in enumerate(matches,1):
            key=m[1];chunk=text[m.start():matches[i].start() if i<len(matches) else self.stop].rstrip()
            if key in self.refs:self.duplicates.append(key);continue
            rec=self.bitems.get(key,(-1,-1,''))[2]
            rawlines=chunk.splitlines()
            href=re.search(r'\\href\{([^{}]+)\}\{',chunk)
            title=''
            if href:
                e=brace_end(chunk,href.end()-1)
                if e:title=chunk[href.end():e-1]
            if not title:title=field_for(rec,'title') or (rawlines[2] if len(rawlines)>2 else chunk.split('}',1)[-1].strip())
            title=plain(tex_plain(title))
            identifier=doi(href[1]) if href else ''
            who=tex_plain(rawlines[1]) if len(rawlines)>1 else tex_plain(field_for(rec,'author'))
            y=year(who) or year(field_for(rec,'year'))
            self.refs[key]=DocRef(key,i,text.count('\n',0,m.start())+1,chunk,rec,title,identifier or doi(field_for(rec,'doi')),y,who,self.count[key],self.links.get(key,''))
        from paper_files import uncomment
        self.external=not self.valid and bool(EXTERNAL.search(uncomment(text)))
        self.biblatex=self.external and r'\addbibresource' in uncomment(text)
        if self.external:
            self.valid=True
            mark=re.search(r'\\(?:bibliography\s*\{|printbibliography\b|end\{document\})',text)
            self.start=mark.start() if mark else len(text)
            keys=[]
            for name,src in [('',bib),*self.extra.items()]:
                keys.extend(m[2] for m in BIB_ENTRY.finditer(src) if m[1].lower() not in ('comment','string','preamble'))
                if name:
                    for key,record in bibblocks(src).items():
                        if key not in self.bitems:
                            self.secondary[key]=name
                            self.bitems[key]=record
            self.duplicates=[k for k,c in Counter(keys).items() if c>1]
            order=list(dict.fromkeys([k for k in self.cited if k in self.bitems]+list(self.bitems)))
            for i,k in enumerate(order,1):
                rec=self.bitems[k][2]
                value=lambda field:plain(tex_plain(field_for(rec,field)))
                line=next((n for f,n,s in self.locations[k] if f=='main.tex'),text.count('\n',0,self.start)+1)
                self.refs[k]=DocRef(k,i,line,'',rec,value('title'),doi(value('doi') or value('url')),
                      year(value('year') or value('date')),value('author') or value('editor'),self.count[k],self.links.get(k,''))
        self.missing=list(dict.fromkeys(k for k in self.cited if k not in self.refs))
        self.unused=[] if self.all_refs else [k for k in self.refs if self.count[k]==0]
        self.order=list(dict.fromkeys(k for k in self.cited if k in self.refs))+self.unused
        self.reordered=not self.external and not self.all_refs and not self.subfiles and self.order!=list(self.refs)
        self.duptitle=[x for x,c in Counter(title_id(r.title) for r in self.refs.values() if len(title_id(r.title))>9).items() if c>1]
        self.dupdoi=[x for x,c in Counter(r.doi for r in self.refs.values() if r.doi).items() if c>1]
        self.noBib=[k for k in self.refs if k not in self.bitems]
    def match(self,e):
        if not e:return None
        # A persistent user-selected link has priority even if a record's DOI was corrected.
        if e.zk:
            r=next((ref for ref in self.refs.values() if ref.zk==e.zk),None)
            if r:return r
        if e.doi:
            r=next((ref for ref in self.refs.values() if ref.doi==e.doi),None)
            if r:return r
        title=title_id(e.title)
        if len(title)>=10:
            return next((ref for ref in self.refs.values() if title_id(ref.title)==title and
                not (e.doi and ref.doi and e.doi!=ref.doi) and not(e.year and ref.year and e.year!=ref.year)),None)
        return None
    def bind(self,lib):
        bykey={}
        for e in lib.items:
            r=self.match(e)
            if not r:continue
            rank=lambda q:(r.zk==q.zk,lib.selected in q.folders,bool(q.pdf),bool(q.doi))
            if r.key not in bykey or rank(e)>rank(bykey[r.key]):bykey[r.key]=e
        return bykey
    def audit(self):
        result=[tr('References: {0}  ·  Citations: {1}  ·  BibTeX entries: {2}', len(self.refs), len(self.cited), len(self.bitems))]
        if not self.valid:result.append(tr('Check thebibliography, bibliography or addbibresource.'))
        if self.external:result.append(('BibLaTeX' if self.biblatex else 'BibTeX')+tr('   ·   Output order follows the selected bibliography style.'))
        if self.duptitle:result.append(tr('Possible duplicate titles   ')+', '.join(k for k,r in self.refs.items() if title_id(r.title) in self.duptitle))
        for label,keys in [(tr('Keys missing from references'),self.missing),(tr('Duplicate keys'),self.duplicates),(tr('Duplicate DOIs'),self.dupdoi),(tr('Uncited references'),self.unused),(tr('Keys missing from library.bib'),self.noBib)]:
            if keys:result.append(label+'   '+', '.join(keys))
        if self.reordered:result.append(tr('The reference list differs from first citation order.'))
        if len(result)==1:result.append(tr('No missing or duplicate entries. Order matches the first citations.'))
        return '\n\n'.join(result)
    def verify(self):
        if not self.valid:raise ValueError(tr("Set the manuscript's bibliography environment or external .bib path first."))
        if self.duplicates:raise ValueError(tr('Resolve duplicate citation keys first. ')+', '.join(self.duplicates))
    def formatted(self,items,order=None,base=None):
        self.verify()
        if self.external:return self.text
        keys=order if order is not None else list(items)
        pre=self.text[:self.before]
        marker=r'\item[]\mbox{} % RS empty list'+'\n'
        if keys:
            pre=pre.replace(marker,'')
        elif r'{IEEEtran}' in pre and marker not in pre:
            pre+=marker
        return pre+('\n\n'.join(items[k].rstrip() for k in keys)+'\n\n' if keys else '')+self.text[self.stop:]
    def revised(self,text,bib,links):
        return Document(text,bib,links,self.extra,self.subfiles)
    def bib_update(self,e,key):
        if key in self.secondary:raise ValueError(self.secondary[key]+tr(' entry. Edit its .bib file in the navigation panel.'))
        if key in self.bitems:
            start,stop,_=self.bitems[key]
            return self.bib[:start]+e.bibtex(key)+self.bib[stop:]
        return self.bib.rstrip()+'\n\n'+e.bibtex(key)+'\n'
    def refresh(self,e,key):
        self.verify()
        if key not in self.refs:raise KeyError(key)
        old=self.refs[key]
        if old.doi and e.doi and old.doi!=e.doi and old.zk!=e.zk:raise ValueError(tr('The references have different DOIs.'))
        pairs={k:r.raw for k,r in self.refs.items()}
        pairs[key]=e.bibitem(key)
        return self.revised(self.formatted(pairs),self.bib_update(e,key),{**self.links,key:e.zk})
    def insert(self,pos,key=None,entry=None):
        self.verify()
        if not 0<=pos<=len(self.text):raise ValueError(tr('Choose a citation position in the manuscript first.'))
        if pos>=self.start or pos<self.text.find(r'\begin{document}')+len(r'\begin{document}'):
            raise ValueError(tr('Select an insertion point in the body first.'))
        if re.search(r'(?<!\\)%',self.text[self.text.rfind('\n',0,pos)+1:pos]):raise ValueError(tr('Place the cursor in the manuscript body outside a comment.'))
        linked=self.match(entry)
        if linked:key=linked.key
        items={k:r.raw for k,r in self.refs.items()}
        bib=self.bib
        newlinks=dict(self.links)
        if key is None:
            if entry is None:raise ValueError(tr('Choose a reference to add.'))
            key=entry.key_for(set(items)|set(self.bitems))
            items[key]=entry.bibitem(key)
            bib=self.bib_update(entry,key)
        if key not in items or not TEX_KEY.fullmatch(key):raise ValueError(tr('Check the citation key.'))
        if entry is not None and entry.zk:newlinks[key]=entry.zk
        if self.text[pos:pos+1]=='.' or self.text[pos:pos+1]==',':pass
        elif pos>0 and self.text[pos-1] in '.,' and (pos==len(self.text) or self.text[pos].isspace()):pos-=1
        # Insert a separate citation without deleting the selected text.
        mark=(' ' if pos>0 and self.text[pos-1] not in ' ([\t\n~' else '')+r'\cite{'+key+'}'
        if pos<len(self.text) and self.text[pos].isalnum():mark+=' '
        updated=self.text[:pos]+mark+self.text[pos:]
        order=list(dict.fromkeys([k for k in cite_order(updated) if k in items]+list(items)))
        replacement=self.formatted(items,list(items) if self.subfiles or self.all_refs else order)
        new=replacement[:pos]+mark+replacement[pos:]
        return self.revised(new,bib,newlinks),key,pos+len(mark)
    def sort(self):
        if self.external or self.subfiles or self.all_refs:raise ValueError(tr('External bibliographies, split manuscripts and full-library citations keep their current order.'))
        items={k:r.raw for k,r in self.refs.items()}
        return Document(self.formatted(items,self.order),self.bib,self.links)
    def remove(self,key):
        if self.external or self.all_refs:raise ValueError(tr('Entries in external bibliographies or full-library citations are kept.'))
        if key not in self.refs or self.refs[key].count>0:raise ValueError(tr('Remove the in-text citation first.'))
        pairs={k:r.raw for k,r in self.refs.items() if k!=key}
        bib=self.bib
        if key in self.bitems:
            start,stop,_=self.bitems[key]
            bib=bib[:start]+bib[stop:].lstrip('\n')
        links={k:v for k,v in self.links.items() if k!=key}
        return self.revised(self.formatted(pairs),bib,links)
    def gap_bib(self,lib):
        linked=self.bind(lib)
        return '\n\n'.join(r.bib for k,r in self.refs.items() if k not in linked and r.bib)+'\n'
