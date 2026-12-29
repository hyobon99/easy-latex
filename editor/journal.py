"""Journal working copies, conservative redaction, bibliography and submission files."""
from __future__ import annotations
from i18n import tr, localized
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from io import BytesIO
import os
import shutil
import re
import tempfile
import zipfile

from manuscript import brace_end
from project_io import inside,project_files,safe_rel,unique_name
from paper_files import uncomment,dependencies
from provenance import dump
from workspace import read_text,atomic,Project
from zlibrary import plain,tex_plain,tex,project_document,bibblocks


@dataclass(frozen=True)
class Profile:
    name:str
    cls:str
    options:str
    bst:str
    url:str
    columns:int=1


PROFILES=localized(lambda: {
    'general':Profile(tr('General article'),'article','11pt','unsrt','https://www.latex-project.org/help/documentation/'),
    'iop':Profile('IOP','iopjournal','','unsrt','https://publishingsupport.iopscience.iop.org/questions/latex-template/'),
    'ieee':Profile('IEEE','IEEEtran','journal','IEEEtran','https://journals.ieeeauthorcenter.ieee.org/create-your-ieee-journal-article/authoring-tools-and-templates/tools-for-ieee-authors/ieee-article-templates/',2),
    'elsevier':Profile('Elsevier','elsarticle','preprint,12pt','elsarticle-num','https://www.elsevier.com/researcher/author/policies-and-guidelines/latex-instructions'),
    'springer':Profile('Springer Nature','sn-jnl','sn-mathphys-num','sn-mathphys-num','https://www.springernature.com/gp/authors/campaigns/latex-author-support'),
    'mdpi':Profile('MDPI','Definitions/mdpi','journal,article,submit,moreauthors','unsrt','https://www.mdpi.com/authors/latex')
})
BUNDLED={'article','IEEEtran','elsarticle'}
DOC=re.compile(r'(?m)^[ \t]*\\documentclass\s*(?:\[([^\]]*)\]\s*)?\{([^{}]+)\}')
BST=re.compile(r'(?m)^[ \t]*\\bibliographystyle\s*\{([^{}]+)\}')
COMMANDS=r'\\(?:[a-zA-Z@]+)\*?'
STYLES=localized(lambda: {'keep':tr('Keep current style'),'unsrt':tr('unsrt  ·  First citation order'),'plain':tr('plain  ·  Author order'),
        'alpha':tr('alpha  ·  Author and year'),'abbrv':tr('abbrv  ·  Abbreviated names'),'IEEEtran':'IEEEtran',
        'elsarticle-num':'elsarticle-num','elsarticle-harv':'elsarticle-harv',
        'unsrtnat':'unsrtnat','plainnat':'plainnat'})
ANON='Anonymous'


def class_name(text):
    m=DOC.search(uncomment(text))
    return m[2].strip() if m else ''


def profile_of(text):
    cls=Path(class_name(text)).name.lower()
    return next((k for k,item in PROFILES.items() if Path(item.cls).name.lower()==cls),'general')


def available(profile,folder=None):
    d=PROFILES[profile]
    return d.cls in BUNDLED or (folder is not None and inside(folder,d.cls+'.cls').is_file())


def call(name,value):
    return '\\'+name+'{'+value+'}'


def command_ranges(text,names,count=1):
    """Complete balanced macro arguments, including optional argument lists."""
    pattern=r'(?<!\\)\\('+'|'.join(re.escape(n) for n in names)+r')(?![a-zA-Z@])\*?'
    for m in re.finditer(pattern,text):
        pos=m.end()
        args=[]
        while len(args)<count:
            while pos<len(text) and text[pos].isspace():pos+=1
            if pos>=len(text):break
            if text[pos]=='[':
                end=text.find(']',pos+1)
                if end<0:break
                pos=end+1
            elif text[pos]=='{':
                end=brace_end(text,pos)
                if not end:break
                args.append(text[pos+1:end-1])
                pos=end
            else:break
        if len(args)==count:yield m.start(),pos,m[1],args


def first(text,command,default=''):
    return next((args[0] for _,_,_,args in command_ranges(uncomment(text),[command])),default)


def substitute(text,values,count=1):
    out=[]
    pos=0
    for a,b,name,args in command_ranges(text,values,count):
        if a<pos:continue
        out.append(text[pos:a])
        out.append(values[name])
        pos=b
    return ''.join(out)+text[pos:]


def decomment(text):
    return '\n'.join(re.sub(r'(?<!\\)%.*$','%',line) for line in text.split('\n'))


def anonymize(src):
    """Best-effort textual draft. Images, self-citations and metadata still need human review."""
    text=decomment(src)
    text=re.sub(r'\\begin\{(acknowledg(?:e)?ments?|ack|credits|authorcontributions|funding|biography)\}[\s\S]*?\\end\{\1\}','',text,flags=re.I)
    text=re.sub(r'(?ims)^[ \t]*\\(?:sub)?section\*?\{(?:acknowledg(?:e)?ments?|funding|author contributions|감사의 글|사사)\}.*?(?=^[ \t]*\\(?:section|bibliography|printbibliography|begin\{thebibliography\}|end\{document\})|\Z)','',text)
    values={word:'' for word in (
        'fancyhead fancyfoot affil affiliation affiliations address email Email ead eadURL phone fax thanks thanksref '
        'orcid orcidlink orcidA orcidB orcidC orcidD authorinfo authorrunning institute institution '
        'correspondence correspondingauthor corref cortext fntext fnref tnotetext tnoteref '
        'ack funding roles contribution authorcontributions acknowledgments acknowledgement '
        'hypersetup pdfinfo pdfauthor pdfsubject authornote authormark givenname surname '
        'runningauthor shortauthors cormark credit authorlist biography AuthorNames authornames '
        'AuthorCitation authorcitation IEEEauthorblockN IEEEauthorblockA authoraddress '
        'abstractauthor namedauthors authornote crdata datalocation').split()}
    for name in ('author','Author','authors','name'):
        values[name]=call(name,ANON)
    text=substitute(text,{'markboth':''},2)
    text=substitute(text,values)
    text=re.sub(r'(?ms)^[ \t]*\\if@anonymous\b.*?\\fi\b','',text)
    text=re.sub(r'(?im)^[ \t]*\\(?:def|gdef|xdef)\\(?:author|auth|myname|email|affil|orcid)\w*\s*\{.*?\}\s*$','',text)
    author=r'\author{Anonymous}'
    if text.count(author)>1:
        a=text.find(author)+len(author)
        text=text[:a]+text[a:].replace(author,'')
    return text


def layout_open(cls,title,author,abstract,keywords):
    if cls=='elsarticle':
        return '\n'.join([r'\begin{frontmatter}',call('title',title),call('author',author),
                         r'\begin{abstract}',abstract,r'\end{abstract}',r'\begin{keyword}',
                         keywords.replace(',',r' \sep '),r'\end{keyword}',r'\end{frontmatter}'])
    if cls=='Definitions/mdpi':
        return '\n'.join([call('Title',title),call('Author',author),call('AuthorNames',author),
                         call('address','[Affiliation]'),call('abstract',abstract),call('keyword',keywords)])
    if cls=='sn-jnl':
        return '\n'.join([call('title',title),call('author',author),call('abstract',abstract),
                         call('keywords',keywords),r'\maketitle'])
    lines=[]
    if cls=='iopjournal':lines.append(r'\articletype{Paper}')
    lines.extend([call('title',title),call('author',author)])
    if cls=='iopjournal':
        lines.extend([r'\affil{[Affiliation]}',r'\email{[Email]}',call('keywords',keywords)])
    else:
        if cls=='article':lines.append(r'\date{}')
        lines.append(r'\maketitle')
    lines.extend([r'\begin{abstract}',abstract,r'\end{abstract}'])
    if cls=='IEEEtran':lines.extend([r'\begin{IEEEkeywords}',keywords,r'\end{IEEEkeywords}'])
    elif cls=='article':lines.extend(['',r'\noindent\textbf{Keywords} '+keywords])
    return '\n'.join(lines)


def starter(profile,folder=None,*,layout='auto',title='A new manuscript',author='Author',
            abstract='State the research question, method, main quantitative result and conclusion.',
            keywords='measurement, analysis, validation',body=None,preamble=''):
    profile=profile or 'general'
    p=PROFILES[profile]
    native=layout=='native' or (layout=='auto' and available(profile,folder))
    if native and not available(profile,folder):
        raise ValueError(tr('This project requires ')+p.cls+tr('.cls. Open the official template ZIP or choose a drafting layout.'))
    cls=p.cls if native else 'article'
    two=layout=='double' or (layout=='auto' and p.columns==2)
    options=p.options if native else ('10pt,twocolumn' if two else '11pt')
    docclass='\\documentclass'+('['+options+']' if options else '')+'{'+cls+'}'
    kind='class '+cls if native else 'working draft using article'
    header=f'% easy latex | {p.name} | {kind}\n% Check requirements for the target journal before submission.\n'
    packages=[r'\usepackage{graphicx,amsmath,amssymb,booktabs}']
    if cls not in ('Definitions/mdpi','sn-jnl'):
        packages.append(r'\usepackage{hyperref}')
    if not preamble:packages.insert(1,r'\usepackage{kotex}')
    front=layout_open(cls,title,author,abstract,keywords)
    if body is None:
        body=r"""\section{Introduction}
Describe the gap and the contribution of this study.

\section{Methods}
Specify the data, assumptions, equipment and analysis.

\section{Results}
Figure~\ref{fig:example} illustrates the project workflow with a synthetic signal.

\begin{figure}[htbp]
\centering
\includegraphics[width=.96\linewidth]{Fig1.pdf}
\caption{A synthetic signal. Replace this illustration with a measured result.}
\label{fig:example}
\end{figure}

\section{Discussion}
Evaluate uncertainty and limitations.

\section{Conclusion}
State the main finding and its scope.

\begin{thebibliography}{99}
\end{thebibliography}"""
    if cls=='IEEEtran':
        opening=r'\begin{thebibliography}{99}'
        if opening+'\n'+r'\end{thebibliography}' in body:
            # IEEEtran rejects a completely empty list. This inert item is removed by the first insertion.
            body=body.replace(opening+'\n',opening+'\n'+r'\item[]\mbox{} % RS empty list'+'\n',1)
    parts=[header+docclass,preamble.strip() if preamble else '\n'.join(packages)]
    if cls=='Definitions/mdpi':parts.extend([front,r'\begin{document}'])
    else:parts.extend([r'\begin{document}',front])
    parts.extend(['',body.rstrip(),r'\end{document}',''])
    return '\n'.join(parts)


def set_bibliography(text,pr,style):
    if not style or style=='keep':return text
    if not re.fullmatch(r'[A-Za-z0-9_./-]+',style) or '..' in style or style.startswith('/'):
        raise ValueError(tr('Check the bibliography style name.'))
    if style not in STYLES and not inside(pr.paper,style+'.bst').is_file():
        raise ValueError(tr('Add the corresponding .bst to the manuscript folder first.'))
    doc=project_document(pr,text)
    if doc.biblatex:
        raise ValueError(tr('BibLaTeX uses the style option in usepackage. Keep the current style when using BibLaTeX.'))
    if BST.search(text):
        return BST.sub(lambda _:call('bibliographystyle',style),text,count=1)
    if doc.external:
        pos=text.find(r'\bibliography')
        if pos>=0:return text[:pos]+call('bibliographystyle',style)+'\n'+text[pos:]
    if doc.valid and not doc.external:
        if doc.noBib or doc.duplicates or doc.missing or doc.secondary or not doc.refs:
            raise ValueError(tr('To convert a manual list to BibTeX, every citation key needs a matching .bib entry.'))
        name=pr.bib.relative_to(pr.paper).with_suffix('').as_posix()
        end=text.index(r'\end{thebibliography}',doc.stop)+len(r'\end{thebibliography}')
        return text[:doc.start]+call('bibliographystyle',style)+'\n'+call('bibliography',name)+text[end:]
    raise ValueError(tr('No bibliography environment found to convert.'))


def converted(pr,profile,layout='keep',style='keep',template=None):
    text=read_text(pr.main)
    if layout!='keep':
        p=PROFILES[profile]
        start=re.search(r'(?m)^[ \t]*\\(?:section|chapter)\*?(?:\[|\{)',text)
        stop=text.rfind(r'\end{document}')
        if not start or stop<=start.start():
            raise ValueError(tr('Cannot find the text from the first section to end{document}. Keep the current layout.'))
        body=text[start.start():stop]
        title=first(text,'title') or first(text,'Title') or '[Title]'
        author=first(text,'author') or first(text,'Author') or '[Author]'
        abstract=re.search(r'\\begin\{abstract\}([\s\S]*?)\\end\{abstract\}',text)
        abstract=abstract[1].strip() if abstract else first(text,'abstract') or '[Abstract]'
        keywords=first(text,'keywords') or first(text,'keyword') or '[Keywords]'
        if layout=='template':
            src=read_text(template)
            if src.count('% RS_STUDIO_BODY')!=1:
                raise ValueError(tr('Add a line containing only % RS_STUDIO_BODY where the body belongs in your template.'))
            text=src.replace('% RS_STUDIO_BODY',body).replace('RSSTUDIOTITLE',title).replace('RSSTUDIOABSTRACT',abstract)
        else:
            original=DOC.search(text)
            pos=text.find(r'\begin{document}')
            if not original or pos<original.end():
                raise ValueError(tr('Check documentclass and begin{document} in the manuscript.'))
            pre=text[original.end():pos]
            before=text[:original.start()]
            pre='\n'.join(re.findall(r'(?m)^[ \t]*\\RequirePackage(?:\[[^\]]*\])?\{[^}]+\}',before))+'\n'+pre
            pre=substitute(pre,{key:'' for key in ('title','author','date','abstract','Title','Author','address','keyword','keywords')})
            new_cls=p.cls if layout=='native' or (layout=='auto' and available(profile,pr.paper)) else 'article'
            if class_name(text)=='iopjournal' and new_cls!='iopjournal':
                pre=re.sub(r'(?ms)^[ \t]*\\makeatletter\b(?:(?!\\makeatother).)*?\\if@anonymous.*?\\makeatother\b','',pre)
                for m in reversed(list(re.finditer(r'\\renewcommand\s*\{\\articletype\}\s*\[1\]\s*\{',pre))):
                    stop=brace_end(pre,m.end()-1)
                    if stop:pre=pre[:m.start()]+pre[stop:]
                author=substitute(author,{'orcid':'','email':''})
                for key,caption in [('ack','Acknowledgments'),('roles','Author contributions'),
                                    ('funding','Funding'),('data','Data availability'),('suppdata','Supplementary data')]:
                    if '\\'+key+'{' in body:
                        pre+='\n'+r'\providecommand{'+chr(92)+key+'}[1]{'+call('section*',caption)+'#1}\n'
            modules=[]
            for package in ('graphicx','amsmath','amssymb','booktabs','xcolor','hyperref'):
                if not re.search(r'\\(?:usepackage|RequirePackage)(?:\[[^\]]*\])?\{[^}]*\b'+package+r'\b',pre):
                    modules.append(call('usepackage',package))
            pre='\n'.join(modules)+'\n'+pre
            text=starter(profile,pr.paper,layout=layout,title=title,author=author,abstract=abstract,
                         keywords=keywords,body=body,preamble=pre)
    return set_bibliography(text,pr,style)


def clone_with(pr,parent,profile,source,settings,template=None):
    parent=Path(parent).resolve()
    if parent==pr.base or parent.is_relative_to(pr.base):
        raise ValueError(tr('Save outside the original project.'))
    target=unique_name(parent,pr.base.name+'-'+profile)
    with tempfile.TemporaryDirectory(dir=parent,prefix='.rs-journal-') as work:
        folder=Path(work)/'manuscript'
        for path,name in project_files(pr):
            dest=inside(folder,name)
            dest.parent.mkdir(parents=True,exist_ok=True)
            shutil.copy2(path,dest)
        if template:
            from paper_files import template_assets
            for p,n in template_assets(template):
                dest=inside(folder/'paper',n)
                if dest.exists():
                    if dest.read_bytes()!=p.read_bytes():
                        raise ValueError(tr('Template filename conflicts with an existing file. ')+n)
                else:
                    dest.parent.mkdir(parents=True,exist_ok=True)
                    shutil.copy2(p,dest)
        atomic(folder/'paper/main.tex',pr.encode(source))
        atomic(folder/'journal.json',dump(settings))
        atomic(folder/'.session/original-layout.tex',pr.last)
        folder.rename(target)
    return target


def cover_letter(text,journal):
    title=plain(tex_plain(first(text,'title') or first(text,'Title'))) or '[Manuscript title]'
    return f"""{date.today().isoformat()}

Dear Editor,

Please consider our manuscript “{title}” for publication in {journal or '[Journal name]'}.

[Explain the research question and why it matters to the journal’s readers.]
[Report the main finding, including the experimental conditions and uncertainty.]
[Explain how the work relates to prior publications, preprints or conference abstracts.]

[Add the journal’s required statements on authorship, submission status, competing interests and data availability after verification.]

Sincerely,
[Corresponding author]
[Affiliation and email]"""


def trim_bib(text):
    spans=[]
    for m in re.finditer(r'(?im)^[ \t]*(?:file|localfile|pdf|owner|keywords|abstract|annote|annotation|timestamp|groups|mendeley-tags|bdsk-file-\d+|date-added|date-modified)\s*=\s*',text):
        pos=m.end()
        if pos>=len(text):continue
        if text[pos]=='{':end=brace_end(text,pos)
        elif text[pos]=='"':
            q=re.match(r'"(?:\\.|[^"\\])*"',text[pos:])
            end=pos+q.end() if q else None
        else:
            q=re.match(r'[^,}\n]+',text[pos:])
            end=pos+q.end() if q else None
        if not end:continue
        e=re.match(r'[ \t]*,?[ \t]*\n?',text[end:])
        spans.append((m.start(),end+e.end()))
    for a,b in reversed(spans):text=text[:a]+text[b:]
    return text


def submission_bytes(pr,names,anonymous=False,clean=True):
    selected=set(names)
    allowed={r.as_posix():p for p,r in pr.assets()}
    if 'main.tex' not in selected or not selected.issubset(allowed):
        raise ValueError(tr('Check main.tex and the files to include.'))
    files={}
    for name in sorted(selected):
        safe_rel(name)
        path=allowed[name]
        data=path.read_bytes()
        ext=path.suffix.lower()
        if (anonymous and ext in ('.tex','.ltx','.bbl','.bib')) or (clean and ext=='.bib'):
            from changes import encode
            text=data.decode('utf-8-sig').replace('\r\n','\n')
            if ext=='.bib' and clean:text=trim_bib(text)
            if anonymous and ext!='.bib':text=anonymize(text)
            data=encode(text,data)
        files[name]=data
    buf=BytesIO()
    with zipfile.ZipFile(buf,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=5) as z:
        for name,data in files.items():
            z.writestr(name,data)
    return buf.getvalue()
