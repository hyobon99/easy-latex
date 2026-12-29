"""Regression cases for an open source checkout, never a user's manuscript."""
from __future__ import annotations
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock
import zipfile
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'editor'))
from i18n import tr

from changes import update
from evidence import Notes,locate,note_for
from home import new_project
from journal import (PROFILES,anonymize,clone_with,converted,profile_of,
                     starter,submission_bytes,trim_bib)
from journal_ui import bibtex_backend
from paper_files import dependencies
from preflight import check,figure_info
from revisions import Reviews,compare,diff,line_for,make_review,manifest,restore,snapshot
from structures import rows,patch_cells,blocks
from workspace import Project,Conflict,atomic,read_text
from zlibrary import Document,project_document,entry

BIB="""@article{ex,
    author = {Test, A.},
    title = "A short, synthetic example",
    year = {2024},
    doi = {10.1234/TEST},
    file = {storage/some-local-file.pdf},
    abstract = {A {nested} field},
}
"""
MANUSCRIPT=r"""\documentclass{article}
\usepackage{graphicx}
\begin{document}
\title{Test}
\author{Someone \thanks{Private}}
\section{Results}
First statement \cite{ex}.
% \cite{absent}
\bibliographystyle{plain}
\bibliography{library}
\end{document}
"""


class ManuscriptTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory(prefix='Example Paper ')
        self.addCleanup(tmp.cleanup)
        self.base=Path(tmp.name).resolve()
        self.pr=Project(new_project(self.base/'Demo'))
        self.pr.save(MANUSCRIPT)
        atomic(self.pr.bib,BIB.encode())

    def test_bibtex_insert_preserves_fields_and_comments(self):
        doc=project_document(self.pr)
        self.assertTrue(doc.external)
        self.assertEqual(doc.refs['ex'].title,'A short, synthetic example')
        self.assertEqual(doc.cited,['ex'])
        self.assertEqual(doc.refs['ex'].doi,'10.1234/test')
        result,key,_=doc.insert(doc.text.index('statement'),key='ex')
        self.assertEqual(key,'ex')
        self.assertEqual(result.refs[key].count,2)
        self.assertEqual(result.bib,doc.bib)
        self.assertIn('% '+r'\cite{absent}',result.text)
        with self.assertRaises(ValueError):doc.remove('ex')
        with self.assertRaises(ValueError):doc.sort()

    def test_biblatex_author_year_references_and_alias(self):
        s=MANUSCRIPT.replace(r'\usepackage{graphicx}',r'\usepackage[style=authoryear]{biblatex}'+'\n'+r'\addbibresource{library.bib}')
        s=s.replace(r'\bibliography{library}',r'\printbibliography').replace(r'\cite{ex}',r'\parencite[p.~5]{ex} \textcite{ex} \autocite{ex}')
        doc=Document(s,BIB)
        self.assertEqual(doc.refs['ex'].count,3)
        self.assertTrue(doc.biblatex)
        change=bibtex_backend(s)
        self.assertIn('[backend=bibtex,style=authoryear]',change)
        self.assertEqual(change,bibtex_backend(change))

    def test_shared_bib_and_included_sections(self):
        p=self.pr
        p.save(MANUSCRIPT.replace('First statement',r'\input{part}'+'\nFirst statement').replace('{library}','{library,extra}'))
        atomic(p.paper/'part.tex',b'Example \\cite{next}.\n')
        atomic(p.paper/'extra.bib',BIB.replace('{ex,','{next,').encode())
        doc=project_document(p)
        self.assertEqual(len(doc.refs),2)
        self.assertEqual(doc.locations['next'][0][0],'part.tex')
        self.assertEqual(doc.dupdoi,['10.1234/test'])
        self.assertEqual(len(doc.duptitle),1)
        self.assertFalse(doc.missing)
        self.assertIn('next',doc.secondary)

    def test_external_zotero_pair_and_refresh(self):
        doc=project_document(self.pr)
        rec=entry('AAAAAAAA',dict(title='Revised',DOI='10.1234/test',date='2025',itemType='journalArticle'),[],[],None)
        updated=doc.refresh(rec,'ex')
        self.assertIn('Revised',updated.bib)
        self.assertEqual(updated.text,MANUSCRIPT)
        self.assertEqual(updated.links['ex'],'AAAAAAAA')
        dup=Document(MANUSCRIPT,BIB+BIB)
        with self.assertRaises(ValueError):dup.insert(dup.text.index('First'),key='ex')

    def test_profiles_and_copied_layout(self):
        self.assertEqual(len(PROFILES),6)
        for key in PROFILES:
            s=starter(key,self.pr.paper)
            self.assertIn(r'\begin{document}',s)
            self.assertIn('Fig1.pdf',s)
        ieee=starter('ieee',self.pr.paper)
        self.assertEqual(profile_of(ieee),'ieee')
        self.assertIn('RS empty list',ieee)
        doc=Document(ieee,'')
        rec=entry('ABCD1234',dict(title='A synthetic article',date='2024'),[],[],None)
        updated,_,_=doc.insert(ieee.index('Describe'),entry=rec)
        self.assertNotIn('RS empty list',updated.text)
        new=converted(self.pr,'ieee','native','IEEEtran')
        clone=clone_with(self.pr,self.base,'ieee',new,{'profile':'ieee'})
        self.assertEqual(read_text(self.pr.main),MANUSCRIPT)
        self.assertIn(r'\bibliographystyle{IEEEtran}',read_text(clone/'paper/main.tex'))
        self.assertIn(r'\cite{ex}',read_text(clone/'paper/main.tex'))
        self.assertEqual(read_text(clone/'.session/original-layout.tex'),MANUSCRIPT)

    def test_anonymous_submission_has_no_research_assets(self):
        p=self.pr
        p.save(MANUSCRIPT.replace(r'\title{Test}',r'''\title{Test}
\hypersetup{pdfauthor={Private}}
\fancyhead[R]{Private}
\affil[2]{University {Private}}
\email{private@example.invalid}
% Private remark'''))
        dep=dependencies(p)
        with zipfile.ZipFile(io.BytesIO(submission_bytes(p,dep.names,True))) as z:
            self.assertEqual(set(z.namelist()),{'main.tex','library.bib'})
            text=z.read('main.tex').decode()
            self.assertIn(r'\author{Anonymous}',text)
            self.assertNotIn('private',text.lower())
            self.assertNotIn('storage/',z.read('library.bib').decode())
            self.assertNotIn('nested',z.read('library.bib').decode())
        self.assertIn('Private',read_text(p.main))
        self.assertEqual(read_text(p.bib),BIB)
        self.assertIn(r'50\%',anonymize(r'50\% % hidden'))

    def test_reference_and_figure_checks(self):
        p=self.pr
        p.save(MANUSCRIPT.replace('First statement',r'''\label{x}\label{x}\ref{y}\cite{missing}
\begin{figure}
\includegraphics{Fig1.pdf}
\end{figure}
First statement'''))
        errors,images,stats=check(p)
        self.assertGreaterEqual(sum(i.level==tr('Error') for i in errors),3)
        self.assertEqual(stats['figures'],1)
        self.assertEqual(images[0].kind,tr('Vector/text'))

    def test_pdf_image_inspection(self):
        import matplotlib.pyplot as plt
        f,ax=plt.subplots()
        ax.imshow([[0,1],[1,0]])
        path=self.pr.paper/'image.pdf'
        f.savefig(path,dpi=110)
        plt.close(f)
        info=figure_info(self.pr,path.name)
        self.assertGreater(info.dpi,80)
        self.assertLess(info.dpi,145)
        self.assertEqual(info.kind,tr('Mixed'))

    def test_annotation_reanchors_without_machine_paths(self):
        pr=self.pr
        doc=project_document(pr)
        loc=doc.locations['ex'][0]
        note=note_for('ex',loc,'Methods, Imaging',3,'same excerpt','Support','직접 지지',
                      pdf_text='one same\nexcerpt on page')
        self.assertTrue(note['matched'])
        notes=Notes(pr)
        notes.save(note)
        self.assertEqual(locate(doc,note),loc[:2])
        self.assertIn('## Imaging',notes.markdown(doc))
        self.assertNotIn(str(self.base),read_text(notes.path))
        changed=Document('\n\n'+MANUSCRIPT,BIB)
        self.assertEqual(locate(changed,note)[1],loc[1]+2)
        self.assertIsNone(locate(Document(MANUSCRIPT.replace('First','New'),BIB),note))

    def test_versions_and_responses(self):
        p=self.pr
        old=snapshot(p,'Revision 1')
        rec=make_review(MANUSCRIPT,'Reviewer 1','Editor',7,'Question','Answer','완료')
        notes=Reviews(p)
        notes.save(rec)
        self.assertIn('Answer',notes.markdown())
        self.assertNotIn('Editor',notes.markdown())
        self.assertEqual(line_for('\n'+MANUSCRIPT,rec),8)
        self.assertEqual(line_for(MANUSCRIPT.replace('First','Changed'),rec),-1)
        other=self.base/'team.json'
        atomic(other,json.dumps({'threads':[dict(rec,response='Alternate')]}).encode())
        incoming,n=notes.merge_preview(other)
        self.assertEqual(n,1)
        self.assertNotEqual(incoming[0]['id'],rec['id'])
        p.save(MANUSCRIPT.replace('First','Changed'))
        new=snapshot(p,'Revision 2')
        self.assertEqual(compare(p,old,new),{'paper/main.tex':tr('Modified'),'reviews.json':tr('Added')})
        self.assertIn('Changed',diff(p,old,new,'paper/main.tex'))
        self.assertTrue(manifest(new,True)['files'])
        folder=restore(old,self.base)
        self.assertEqual(read_text(folder/'paper/main.tex'),MANUSCRIPT)
        self.assertIn('Changed',read_text(p.main))

    def test_edit_guard_and_rollback(self):
        p=self.pr
        before=p.main.read_bytes()
        with self.assertRaises(Conflict):update(p,{p.main:b'bad'},{p.main:b'stale'})
        import changes
        original=changes.atomic
        def write(path,data):
            if path==p.bib:raise OSError('simulated disk error')
            return original(path,data)
        with mock.patch.object(changes,'atomic',side_effect=write):
            with self.assertRaises(OSError):update(p,{p.main:b'bad',p.bib:b'bad'})
        self.assertEqual(p.main.read_bytes(),before)

    def test_cells_round_trip_with_escape_and_span(self):
        src=r"""\begin{tabular*}{\linewidth}{@{}llr@{}}
\toprule
A \& B & {C} & D \\
\cmidrule(lr){1-3}
\multicolumn{2}{c}{Mean} & 3.40\\
\bottomrule
\end{tabular*}"""
        cells=rows(src)
        self.assertEqual([sum(c.span for c in r) for r in cells],[3,3])
        self.assertEqual(patch_cells(src,[(c,c.value) for r in cells for c in r]),src)
        self.assertEqual(patch_cells(src,[(cells[1][1],'3.41')]),src.replace('3.40','3.41'))
        self.assertEqual(len(list(blocks(src,'table'))),1)
        with self.assertRaises(ValueError):rows(src.replace('Mean','Mean%note'))


if __name__=='__main__':unittest.main()
