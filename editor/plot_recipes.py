"""Generate editable, non-executed recipes. All user-provided strings are literals."""
from __future__ import annotations
from i18n import tr
import csv
import io
from pathlib import Path
import re

import host
import metrics
from changes import raw,insert_before_end,update
from project_io import inside,safe_rel
from provenance import dump,load
from workspace import read_text

PYTHON_SOURCE='''from pathlib import Path
import os, json, csv
import numpy as np
import matplotlib.pyplot as plt

base = Path(__file__).resolve().parent.parent
src = Path(os.getenv("RS_FIG_DATA", base/"data")) / {filename!r}
out = Path(os.getenv("RS_FIG_OUTPUT", base/"inbox"))
out.mkdir(exist_ok=True, parents=True)
settings = Path(os.getenv("RS_FIG_STYLE", base/"settings"/"{name}.json"))
style = json.loads(settings.read_text("utf8")) if settings.exists() else {{}}
plt.rcParams.update({{"font.size": style.get("font", 12), "pdf.fonttype": 42}})
def numeric(v):
    if v is None or str(v).strip() in ("", "NA", "N/A", "-"):
        return np.nan
    return float(v)

{reader}
fig, ax = plt.subplots(figsize=(6.5, 3.7), layout="constrained")
ax.plot(x, y, label={ylabel!r}, color="#0072BD", linewidth=1.5*style.get("scale",1))
ax.set_xlabel({xlabel!r})
ax.set_ylabel({ylabel!r})
locs = {{"northwest":"upper left", "northeast":"upper right", "best":"best",
        "southwest":"lower left", "southeast":"lower right"}}
ax.legend(loc=locs.get(style.get("legend"), "upper left"))
if style.get("grid")=="off":
    ax.grid(False)
else:
    ax.grid(True, alpha=.3)
fig.savefig(out/"{name}.pdf")
'''
TEXT_READER='''with src.open(encoding="utf-8-sig", newline="") as file:
    rows = csv.reader(file, delimiter={sep!r})
    next(rows)
    x, y = np.asarray([(numeric(v[{x}]),numeric(v[{y}])) for v in rows if v]).T'''
EXCEL_READER='''import openpyxl
book = openpyxl.load_workbook(src, read_only=True, data_only=True, keep_links=False)
try:
    rows = book.worksheets[0].iter_rows(values_only=True)
    next(rows)
    x, y = np.asarray([(numeric(v[{x}]), numeric(v[{y}])) for v in rows]).T
finally:
    book.close()'''
ARRAY_READER='''arr = np.load(src, allow_pickle=False)
if isinstance(arr, np.lib.npyio.NpzFile):
    with arr as bag:
        arr = np.column_stack([bag[n] for n in bag.files]) if len(bag.files)>1 else bag[bag.files[0]]
if arr.ndim == 1:
    arr = arr[:,None]
x, y = arr[:,{x}], arr[:,{y}]'''


def recipes(pr,name,file,x,y,xlabel,ylabel):
    filename=safe_rel(file).as_posix()
    path=inside(pr.base,'plots/data/'+filename,allow_missing=False)
    fields=metrics.columns(path)
    if not re.fullmatch(r'[A-Za-z][A-Za-z0-9_]{0,55}',name) or name in ('rs_open','plot_figures','rs_designer'):
        raise ValueError(tr('Figure IDs must start with a Latin letter and contain only letters, digits or underscores.'))
    if not 0<=x<len(fields) or not 0<=y<len(fields):
        raise ValueError(tr('Select the columns for x and y.'))
    ext=path.suffix.lower()
    if ext in ('.npy','.npz'):
        reader=ARRAY_READER.format(x=x,y=y)
    elif ext=='.xlsx':
        reader=EXCEL_READER.format(x=x,y=y)
    else:
        with path.open(encoding='utf-8-sig',newline='') as f:
            try:sep=csv.Sniffer().sniff(f.read(4096),delimiters=',;\t').delimiter
            except csv.Error:sep='\t' if ext=='.tsv' else ','
        reader=TEXT_READER.format(sep=sep,x=x,y=y)
    py=PYTHON_SOURCE.format(name=name,filename=filename,xlabel=xlabel,ylabel=ylabel,reader=reader)
    scripts={'Python/'+name+'.py':py}
    if ext not in ('.npy','.npz'):
        def quote(s):
            return "'"+re.sub(r'[\r\n\x00-\x1f]',' ',s).replace("'","''")+"'"
        header=read_text(host.ROOT/'starter/plots/MATLAB/Fig1.m')
        export=header[header.index('%% Appearance'):].replace('Fig1.',name+'.')
        code=header[header.index('base ='):header.index('T = readtable')]
        code+=f"""T = readtable(fullfile(data,{quote(filename)}),'VariableNamingRule','preserve');
f1 = figure('Position',[60 60 720 410]);
plot(T{{:,{x+1}}},T{{:,{y+1}}},'-','LineWidth',1.5,'Color',[0 0.447 0.741])
xlabel({quote(xlabel)},'Interpreter','none')
ylabel({quote(ylabel)},'Interpreter','none')
legend({quote(ylabel)},'Location','northwest','Interpreter','none')
grid on

"""
        scripts['MATLAB/'+name+'.m']=code+export
    return scripts


def new_plot(pr,name,file,x,y,xlabel,ylabel,title,insert=True):
    files={}
    expected={}
    for rel,code in recipes(pr,name,file,x,y,xlabel,ylabel).items():
        path=inside(pr.base,'plots/'+rel)
        if path.exists() or (pr.paper/(name+'.pdf')).exists():
            raise ValueError(tr('A figure or script already uses this name.'))
        files[path]=code.encode('utf8')
        expected[path]=None
    for filename,field,payload in (('rsstudio.json','figures',[title or name,file]),('analysis.json','inputs',[file])):
        path=inside(pr.base,filename)
        expected[path]=raw(path)
        obj=load(path)
        if name in obj.setdefault(field,{}):
            raise ValueError(tr('This figure ID is already registered.'))
        obj[field][name]=payload
        files[path]=dump(obj)
    if insert:
        text=read_text(pr.main)
        if not re.search(r'\\(?:usepackage|RequirePackage)(?:\[[^\]]*\])?\{[^}]*graphicx',text):
            text=text.replace(r'\begin{document}',r'\usepackage{graphicx}'+'\n'+r'\begin{document}',1)
        block=r"""\begin{figure}[htbp]
\centering
\IfFileExists{KEY.pdf}{\includegraphics[width=.96\linewidth]{KEY.pdf}}{\fbox{Figure pending}}
\caption{CAPTION}
\label{fig:KEY}
\end{figure}""".replace('KEY',name)
        escape={'\\':r'\textbackslash{}','^':r'\textasciicircum{}','~':r'\textasciitilde{}'}
        caption=''.join(escape.get(c,'\\'+c if c in '#$%&_{}' else c) for c in title or name)
        files[pr.main]=pr.encode(insert_before_end(text,block.replace('CAPTION',caption)))
        expected[pr.main]=pr.last
    update(pr,files,expected,'new-plot')
    pr.load()
