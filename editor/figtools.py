"""Versioned changes to a figure and its two local source recipes."""
from __future__ import annotations
from i18n import tr
from pathlib import Path
from datetime import datetime
import os,sys,hashlib,shutil,subprocess,json,zipfile,tempfile,time,io,re
import pdf_engine
from workspace import atomic,read_text
from provenance import inputs
import host
HOME=host.ROOT
PYTHON=Path(sys.executable)
DEFAULTS={'font':12,'scale':1.0,'legend':'keep','grid':'keep'}
def catalog(pr):
    folder=pr.base/'plots'
    try:meta=json.loads(read_text(pr.base/'rsstudio.json')).get('figures',{})
    except (TypeError,ValueError,AttributeError):meta={}
    if not isinstance(meta,dict):meta={}
    names=set()
    for d,mask in [('Python','*.py'),('MATLAB','*.m')]:
        for path in (folder/d).glob(mask):
            if path.stem in ('rs_open','plot_figures') or not re.fullmatch(r'[A-Za-z0-9][\w.-]{0,95}',path.stem):continue
            if path.is_file() and not path.is_symlink() and path.resolve().is_relative_to(folder.resolve()):names.add(path.stem)
    found={}
    for key in sorted(names,key=lambda q:tuple((0,int(s)) if s.isdigit() else (1,s.casefold()) for s in re.split(r'(\d+)',q))):
        fallback=(key,'plots/data')
        desc=meta.get(key,fallback)
        if not isinstance(desc,(tuple,list)) or len(desc)!=2:desc=fallback
        found[key]=(str(desc[0])[:60],str(desc[1])[:240])
    return found

from localapps import matlab_path

def stamp(p):
    if not p.is_file():return (0,0)
    st=p.stat()
    return st.st_mtime_ns,st.st_size
def checked(raw):
    if not raw.startswith(b'%PDF-') or len(raw)>50000000:raise ValueError(tr('Select a PDF up to 50 MB.'))
    with pdf_engine.Document(raw) as d:
        if d.needs_pass or len(d)!=1:raise ValueError(tr('A figure must be a single-page PDF.'))
        if b'%%EOF' not in raw[-4096:]:raise ValueError(tr('The file is incomplete. Reopen it when saving finishes.'))
        rect=d[0].rect
        if min(rect.width,rect.height)<5 or max(rect.width,rect.height)>6000:raise ValueError(tr('Check the PDF page size.'))
        if not d[0].has_content():raise ValueError(tr('The PDF is empty.'))
        return (rect.width,rect.height)
def file_bytes(p):
    return p.read_bytes() if p and p.is_file() else None
class Artwork:
    def __init__(self,project,key):
        if key not in catalog(project):raise ValueError(tr('This figure is not linked to the manuscript.'))
        self.pr=project;self.key=key;self.folder=project.base/'plots'
        from project_io import inside
        for rel in ('plots/data','plots/settings','plots/maps','plots/inbox','plots/Python','plots/MATLAB',
                    '.session/plot-preview','.session/artwork/'+key,'paper/'+key+'.pdf'):
            inside(project.base,rel)
        self.data=self.folder/'data'
        self.history=project.state/'artwork'/key
        self.inbox=self.folder/'inbox'
        self.tmp=project.state/'plot-preview'
        for p in (self.tmp,self.inbox,self.history,self.folder/'settings'):p.mkdir(parents=True,exist_ok=True)
        self.paths={
            'pdf':project.paper/(key+'.pdf'),'fig':self.folder/'MATLAB'/(key+'.fig'),
            'Python':self.folder/'Python'/(key+'.py'),'MATLAB':self.folder/'MATLAB'/(key+'.m'),
            'style':self.folder/'settings'/(key+'.json'),
            'map':self.folder/'maps'/(key+'.json')}
        self.original=self.folder/'original'
        self.original_pdf=self.original/(key+'.pdf')
    @property
    def settings(self):
        try:info=json.loads(read_text(self.paths['style']))
        except Exception:info={}
        return {**DEFAULTS,**info}
    def style_data(self,settings,engine):
        return (json.dumps({**settings,'engine':engine},indent=2,ensure_ascii=False)+'\n').encode('utf8')
    def origin(self,lang):return self.original/lang/self.paths[lang].name
    def script(self,lang):return read_text(self.paths[lang])
    def latest(self):return sorted(self.history.glob('*.zip'),reverse=True)
    def state(self):
        return {k:stamp(p) for k,p in self.paths.items()} | {'data':inputs(self.pr,self.key)}
    def save_state(self):
        target=self.history/(datetime.now().strftime('%Y%m%d-%H%M%S-%f')+'.zip')
        memory=io.BytesIO()
        with zipfile.ZipFile(memory,'w',zipfile.ZIP_DEFLATED,compresslevel=3) as z:
            for k,p in self.paths.items():
                if p.exists():z.writestr(k,p.read_bytes())
        atomic(target,memory.getvalue())
        return target
    def backup_items(self,path):
        if path not in self.latest():raise ValueError(tr('Could not verify figure history.'))
        with zipfile.ZipFile(path,'r') as z:
            return {k:z.read(k) if k in z.namelist() else None for k in self.paths}
    def factory(self):
        if not self.original_pdf.is_file():raise ValueError(tr('No original saved. Choose an earlier version in figure history.'))
        changes={'pdf':self.original_pdf.read_bytes(),'style':None}
        for k in ['MATLAB','Python','fig']:
            p=self.original/('MATLAB' if k=='fig' else k)/self.paths[k].name
            if p.exists():changes[k]=p.read_bytes()
        return changes
    def replace(self,changes,original=None):
        if original and self.state()!=original:raise RuntimeError(tr('Another window changed the figure or source. Reload before applying.'))
        if not set(changes).issubset(self.paths):raise ValueError(tr('Unrelated manuscript files cannot be changed.'))
        if 'pdf' in changes:checked(changes['pdf'])
        if not any(file_bytes(self.paths[k])!=v for k,v in changes.items()):return False
        before={k:file_bytes(self.paths[k]) for k in changes}
        self.save_state()
        try:
            for k,raw in changes.items():
                if raw is not None:atomic(self.paths[k],raw)
                elif k in ('style','map'):self.paths[k].unlink(missing_ok=True)
        except Exception:
            for k,raw in before.items():
                if raw is not None:atomic(self.paths[k],raw)
                elif self.paths[k].exists():self.paths[k].unlink()
            raise
        for p in self.latest()[40:]:
            try:p.unlink()
            except OSError:pass
        return True
    def stage(self,lang,script,options):
        if lang not in ('MATLAB','Python'):raise ValueError(tr('Select Python or an installed copy of MATLAB.'))
        exe=matlab_path() if lang=='MATLAB' else PYTHON
        if not exe:raise RuntimeError(tr('Running .m files requires MATLAB on this computer. Check the path in External apps.'))
        if not self.paths[lang].is_file():raise ValueError(self.paths[lang].name+tr(' is missing. No other language will run automatically.'))
        if not script.strip():raise ValueError(tr('No figure code found.'))
        self.data.mkdir(exist_ok=True,parents=True)
        work=Path(tempfile.mkdtemp(prefix=self.key+'-',dir=self.tmp))
        file=work/self.paths[lang].name
        atomic(file,script.encode('utf8'))
        atomic(work/'style.json',self.style_data(options,lang))
        env=host.reentry_env() if lang=='Python' else host.clean_external_env()
        env.update(RS_FIG_DATA=str(self.data.resolve()),RS_FIG_OUTPUT=str(work.resolve()),
                   RS_FIG_STYLE=str((work/'style.json').resolve()),MPLCONFIGDIR=str((self.pr.state/'matplotlib').resolve()),
                   MPLBACKEND='Agg')
        if lang=='Python':
            cmd=host.plot_command(file.resolve())
        else:
            shutil.copyfile(host.ROOT/'resources/rs_designer.m',work/'rs_designer.m')
            cmd=host.matlab_command(exe,work.resolve(),file.name)
            cmd[-1]=cmd[-1].replace('close all force;', "rs_designer('"+self.key+"'); close all force;")
        return work,cmd,env
    def start(self,lang,script,options):
        work,cmd,env=self.stage(lang,script,options)
        with open(work/'render.log','wb') as fd:
            pr=subprocess.Popen(cmd,cwd=work,env=env,stdin=subprocess.DEVNULL,stdout=fd,stderr=subprocess.STDOUT,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        return work,pr
    def fetch(self,path,lang,script,options):
        raw=(path/(self.key+'.pdf')).read_bytes()
        checked(raw)
        changed={'pdf':raw,lang:script.encode('utf8'),'style':self.style_data(options,lang)}
        fig=path/(self.key+'.fig')
        if lang=='MATLAB' and fig.is_file():changed['fig']=fig.read_bytes()
        coord=path/(self.key+'.map.json')
        if coord.is_file() and coord.stat().st_size<16*1024*1024:
            metadata=json.loads(read_text(coord))
            metadata['pdf']=hashlib.sha256(raw).hexdigest()
            changed['map']=json.dumps(metadata,ensure_ascii=False).encode('utf8')
        else:changed['map']=None
        return changed
    def open_fig(self):
        exe=matlab_path()
        if not exe:raise RuntimeError(tr('MATLAB installation not found.'))
        folder=self.folder.as_posix().replace("'","''")
        # Executed only by an explicit request from the editor's MATLAB button.
        call="rs_open('"+folder+"','"+self.key+"')"
        env=host.clean_external_env()
        subprocess.Popen([str(exe),'-nosplash','-sd',str(self.folder/'MATLAB'),'-r',call],cwd=self.folder/'MATLAB',env=env,
                         stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
