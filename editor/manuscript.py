"""Visual editing of IOP prose with an exact copy of embedded TeX expressions."""
from i18n import tr
from dataclasses import dataclass
import re,unicodedata
from notation import CITE, SYMBOLS, citation_keys

@dataclass
class Block:
    line:int
    end:int
    kind:str
    text:str=""
    prefix:str=""
    suffix:str=""
    tag:str=""
    source:bool=False

def brace_end(s,start):
    if start>=len(s) or s[start]!='{':return None
    level=0
    i=start
    while i<len(s):
        if s[i]=='\\':i+=2;continue
        if s[i]=='{':level+=1
        if s[i]=='}':
            level-=1
            if not level:return i+1
        i+=1
    return None

def bibliography(text):
    entries=[]
    lines=text.split('\n')
    for i,s in enumerate(lines):
        m=re.match(r'^\s*\\bibitem(?:\[[^\]]*\])?\{([^}]+)\}',s)
        if not m:continue
        body=[s[m.end():].strip()] if s[m.end():].strip() else []
        j=i+1
        while j<len(lines) and lines[j].strip() and not re.match(r'^\s*\\(?:bibitem|end\{thebibliography\})',lines[j]):
            body.append(lines[j].strip());j+=1
        raw=' '.join(body)
        what=re.search(r'\\href\{[^}]*\}\{(.+?)\}\.',raw)
        title=what.group(1) if what else raw[:190]
        entries.append((i+1,j,m.group(1),body[0] if body else '',title))
    return entries

def parse(text):
    lines=text.split('\n')
    citations={n:(j,key,auth,title,k) for k,(n,j,key,auth,title) in enumerate(bibliography(text),1)}
    result=[]
    on=bib=abstract=enum=supplement=False
    fig=tab=eq=sec=sub=itemno=0
    caption=doc_type=''
    i=0
    while i<len(lines):
        n=i+1
        s=lines[i]
        i+=1
        v=s.strip()
        if not on:
            if r'\begin{document}' in s and not v.startswith('%'):on=True
            continue
        if v.startswith(r'\end{document}'):break
        if not v or v.startswith('%'):continue
        if v.startswith(r'\begin{thebibliography}'):
            bib=True;result.append(Block(n,n,'heading',tr('References'),tag=tr('References'),source=True));continue
        if bib:
            if v.startswith(r'\end{thebibliography}'):bib=False
            if n in citations:
                j,key,auth,title,k=citations[n]
                result.append(Block(n,j,'ref',title,tag=f'[{k}]  {key}',source=True))
            continue
        if v.startswith(r'\begin{abstract}'):
            abstract=True;result.append(Block(n,n,'lead',tr('Abstract'),tag=tr('Abstract'),source=True));continue
        if v.startswith(r'\end{abstract}'):abstract=False;continue
        if v.startswith(r'\begin{enumerate}'):enum=True;itemno=0;continue
        if v.startswith(r'\end{enumerate}'):enum=False;continue
        if v.startswith(r'\begin{figure}'):
            fig+=1;caption=tr('Figure {0}',('S' if supplement else '')+str(fig));doc_type='figure';continue
        if v.startswith(r'\begin{table}'):
            tab+=1;caption=tr('Table {0}',tab);doc_type='table';continue
        if v.startswith((r'\end{figure}',r'\end{table}')):doc_type=caption='';continue
        if v.startswith(r'\includegraphics'):
            file=re.search(r'\{([^{}]+)\}\s*$',v)
            result.append(Block(n,n,'figure',file[1] if file else tr('Figures'),tag=caption,source=True));continue
        m=re.match(r'\\begin\{(equation\*?|align\*?|gather\*?|tabular\*?|tabularx|array|multline\*?)\}',v)
        if m:
            env=m[1];j=i
            while j<len(lines) and ('\\end{'+env+'}') not in lines[j]:j+=1
            if j>=len(lines):j=i
            sample=lines[i:j]
            if env.startswith('tabular'):
                what=tr('Table body  ·  Rows: {0}', sum(1 for l in sample if "&" in l))
                tag=caption
                kind='table'
            else:
                kind='formula'
                count=max(sum(1 for l in sample if r'\label{' in l),1)
                tag=tr('Equation ')+str(eq+1)+(f'–{eq+count}' if count>1 else '')
                eq+=count
                what=tr('Edit in LaTeX')
            i=min(j+1,len(lines))
            result.append(Block(n,i,kind,what,tag=tag,source=True));continue
        m=re.match(r'^(\s*(?:\\noindent\s*)?\\(title|author|affil|email|keywords|section\*?|subsection\*?|subsubsection\*?|caption|tabnote|textbf|data|suppdata|ack|funding|roles)\s*)\{',s)
        if m:
            a=m.end()
            b=brace_end(s,a-1)
            if b is None:
                result.append(Block(n,n,'raw',tr('Multiline command'),tag='LaTeX',source=True));continue
            opt=m[2]
            kind='para'
            tag={'title':tr('Title'),'author':tr('Authors'),'affil':tr('Affiliation'),'email':tr('Contact'),'keywords':tr('Keywords'),
                 'data':tr('Data availability'),'suppdata':tr('Supplementary data'),'tabnote':tr('Table note'),
                 'ack':tr('Acknowledgements'),'funding':tr('Funding'),'roles':tr('Author contributions')}.get(opt,'')
            if opt=='title':kind='title'
            if opt in ('affil','email','keywords','author'):kind='meta'
            if opt=='caption':kind='caption';tag=caption+tr('  ·  Caption')
            if opt=='tabnote':kind='caption'
            if opt=='section':sec+=1;sub=0;kind='heading';tag=str(sec)
            if opt=='section*':
                kind='heading'
                if 'Supplementary' in s:supplement=True;fig=0
            if opt.startswith('subsection'):sub+=1;kind='subhead';tag=f'{sec}.{sub}'
            if opt.startswith('subsubsection') or opt=='textbf':kind='subhead'
            result.append(Block(n,n,kind,s[a:b-1],s[:a],s[b-1:],tag));continue
        m=re.match(r'^(\s*\\item(?:\[[^\]]+\])?(?:\\label\{[^{}]+\})?\s*)',s)
        if m:
            itemno+=1
            lead='Q'+str(itemno) if (r'\label{q:' in m[1]) else str(itemno)+'.' if enum else '•'
            result.append(Block(n,n,'item',s[m.end():],m[1],'',lead));continue
        # Encoded punctuation and a leading line break are still prose.
        inline_start=(CITE.match(v) or any(v.startswith(k) for k in PLAIN)
                      or s.lstrip().startswith(r'\par '))
        if not inline_start and v.startswith(('\\begin','\\end','\\label','\\centering','\\small','\\par','\\phantom','\\addcontents','\\renewcommand','\\reviewbreak','\\raggedright','\\set','\\linespread','\\newpage','\\clearpage','\\vspace')):continue
        if v.startswith('\\') and not inline_start and not re.match(r'^\\(?:text|emph|cite|ref|noindent|[A-Z])',v):
            result.append(Block(n,n,'raw',v[:65],tag='LaTeX',source=True));continue
        if doc_type=='table' and '&' in v:
            result.append(Block(n,n,'table',v[:60],tag=caption,source=True));continue
        result.append(Block(n,n,'abstract' if abstract else 'para',s))
    return result

def shortmath(s):
    repl={**SYMBOLS,'operatorname':'','mathrm':'','mathbf':'','left':'','right':'','widehat':'','rm':'',
          ',':' ','quad':' ','qquad':' ','EQrel':'EQ,rel','EQ':'EQ','EA':'EA','EC':'EC','MAC':'MACc',
          'MPC':'MPC','gs':'g','rs':'z','sqrt':'√','ii':'i','ee':'e','%':'%','|':'‖'}
    accents={'dot':'\u0307','ddot':'\u0308','vec':'\u20d7','bar':'\u0304','hat':'\u0302',
             'tilde':'\u0303','overline':'\u0305'}
    s=re.sub(r'\^\{?\\circ\b\}?','°',s)
    s=re.sub(r'\\(dot|ddot|vec|bar|hat|tilde|overline)\{([^{}]+)\}',
             lambda m:m[2]+accents[m[1]],s)
    s=re.sub(r'\\([A-Za-z@]+|.)',lambda m:repl.get(m[1],m[0]),s)
    s=re.sub(r'\\label\{[^}]*\}','',s)
    s=re.sub(r'\\frac\{([^{}]*)\}\{([^{}]*)\}',r'(\1)/(\2)',s)
    s=re.sub(r'_\{?([0-9]+)\}?',lambda m:m[1].translate(str.maketrans("0123456789","₀₁₂₃₄₅₆₇₈₉")),s)
    s=re.sub(r'\^\{?([0-9]+)\}?',lambda m:m[1].translate(str.maketrans("0123456789","⁰¹²³⁴⁵⁶⁷⁸⁹")),s)
    return ' '.join(re.sub(r'[{}$\\&]', '',s).split())

def chip_label(raw,cites,labels):
    keys=citation_keys(raw)
    if keys:
        notes=re.findall(r'\[([^\]]*)\]',raw.split('{',1)[0])
        numbers=', '.join(str(cites.get(k,k)) for k in keys)
        return '['+' '.join(x for x in (notes[0] if len(notes)>1 else '',numbers,notes[-1] if notes else '') if x)+']'
    m=re.fullmatch(r'\\(\w+)\{(.*)\}',raw)
    if m:
        cmd,body=m.groups()
        if cmd=='cite':return '['+', '.join(str(cites.get(k.strip(),k.strip())) for k in body.split(','))+']'
        if cmd in ('ref','eqref','pageref'):
            v=labels.get(body,body)
            return '('+v+')' if cmd=='eqref' else v
        if cmd in ('Hz','fps','ms','degr'):return shortmath(body)+{'degr':'°','Hz':' Hz','fps':' fps','ms':' ms'}[cmd]
        if cmd in ('emph','textbf','textit','textrm','textsf','texttt','mbox'):return shortmath(body)
        if cmd=='RSvalue':return labels.get('RSvalue:'+body,body)
        if cmd=='label':return '◆ '+body
    if raw.startswith(r"\'") and len(raw)==3:return unicodedata.normalize('NFC',raw[2]+'\u0301')
    if raw==r'$^{*}$':return '∗'
    if raw==r'$^{1,*}$':return '¹,∗'
    if raw==r'\\':return '↵'
    return shortmath(raw) or raw

PLAIN={'\\%':'%','\\&':'&','\\#':'#','\\_':'_','\\$':'$','\\{':'{','\\}':'}','\\,':'\u2009','~':'\u00a0',
       '\\textasciitilde{}':'~','\\textasciicircum{}':'^','\\textbackslash{}':'\\'}
ESC={v:k for k,v in PLAIN.items()}
def encode_plain(s):
    return ''.join(ESC.get(c,c) for c in s)
def tokenize(s):
    i=0
    buf=''
    while i<len(s):
        j=i+1
        if s[i]=='\\':
            match=re.match(r"\\(?:[A-Za-z@]+\*?|['\x60^\"~][A-Za-z]|.)",s[i:])
            citation=CITE.match(s,i)
            if citation:j=citation.end()
            elif match:j=i+match.end()
            while j<len(s) and s[j]=='{':
                end=brace_end(s,j)
                if not end:break
                j=end
        elif s[i]=='$':
            end=re.search(r'(?<!\\)\$',s[i+1:])
            if end:j=i+1+end.end()
        elif s[i]=='{':
            j=brace_end(s,i) or j
        raw=s[i:j]
        if raw in PLAIN:buf+=PLAIN[raw]
        elif s[i] in '\\{}$#&%^_':
            if buf:yield False,buf;buf=''
            yield True,raw
        else:buf+=raw
        i=j
    if buf:yield False,buf

def clean(s,cites,labels):
    return ''.join(chip_label(v,cites,labels) if chip else v for chip,v in tokenize(s))
