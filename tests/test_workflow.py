"""Research workflow checks use generated content and local temporary directories."""
from pathlib import Path
import hashlib
import json
import sys
import tempfile
import unittest
import zipfile

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'editor'))
from i18n import tr
import metrics
from design_ui import mapping
from demo import create_demo
from home import new_project
from journal import clone_with,converted
from paper_files import dependencies,template_assets
from plot_recipes import new_plot,recipes
from provenance import figure_changes,tree_stamp
from revisions import manifest,restore
from workspace import Project,read_text,diagnosis


class Workflow(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base=Path(tmp.name).resolve()
        self.pr=Project(new_project(self.base/'Manuscript'))

    def test_demo_has_auditable_changes_and_restore(self):
        pr=Project(create_demo(self.base/'Tutorial'))
        self.assertTrue(figure_changes(pr)['Fig1']['changes'])
        review=metrics.evaluate(pr,True)
        self.assertEqual([review[k]['proposal']['value'] for k in ('Peak','Rms','Samples')],['0.80','0.563','101'])
        self.assertEqual(len(review['Peak']['lines']),2)
        self.assertEqual(review['Peak']['old'],'1.00')
        metrics.approve(pr,review,['Peak'])
        self.assertEqual(metrics.metrics(pr)['Peak']['value'],'0.80')
        self.assertEqual(metrics.metrics(pr)['Rms']['value'],'0.704')
        self.assertIn('rs-values.tex',dependencies(pr).names)
        original=next((pr.state/'versions').glob('*.zip'))
        self.assertIn('paper/rs-values.tex',manifest(original,True)['files'])
        restored=Project(restore(original,self.base))
        self.assertFalse(any(r['changed'] for r in metrics.evaluate(restored).values()))
        with self.assertRaises(ValueError):
            create_demo(pr.base)

    def test_review_multiple_locations(self):
        source=r"""\documentclass[12pt]{article}
% 5.2
\begin{document}
\begin{abstract}
Amplitude 5.2 mm.
\end{abstract}
5.2, +5.2, -5.2, 5.20, 15.2, 5.2e-3, 5.2a, \label{5.2}, \cite{5.2}, \url{5.2} % 5.2
\begin{table*}
Peak & 5.2 \\
\end{table*}
\begin{thebibliography}{9}
\bibitem{a} 5.2
\end{thebibliography}
\end{document}
"""
        hits=metrics.matches(source,'5.2')
        self.assertEqual([item[3] for item in hits],[tr('Abstract'),tr('Body'),tr('Table')])
        chosen=[hits[0][:2],hits[-1][:2]]
        linked=metrics.link_many(source,'Peak','5.2',chosen)
        self.assertEqual(linked.count(r'\RSvalue{Peak}'),2)
        self.assertEqual(linked.count(r'\input{rs-values.tex}'),1)
        self.assertEqual(metrics.unlink(linked,'Peak','5.2'),metrics.with_input(source))
        with self.assertRaises(ValueError):
            metrics.link_many('a'+source,'Peak','5.2',chosen)
        with self.assertRaises(ValueError):
            metrics.link_many(source,'Peak','5.2',[])

    def test_preserve_unmanaged_macro_file(self):
        path=self.pr.paper/'rs-values.tex'
        path.write_bytes(b'User content')
        with self.assertRaises(ValueError):
            metrics.save_metrics(self.pr,{},read_text(self.pr.main))
        self.assertEqual(path.read_bytes(),b'User content')
        self.assertFalse((self.pr.base/'results.json').exists())

    def test_new_plot_escapes_inputs_and_stages_no_execution(self):
        pr=self.pr
        new_plot(pr,'Fig2','example.csv',0,1,"Time 's'","Test\nresponse","Gain & 3%")
        py=read_text(pr.base/'plots/Python/Fig2.py')
        mat=read_text(pr.base/'plots/MATLAB/Fig2.m')
        compile(py,'Fig2.py','exec')
        self.assertIn("Time ''s''",mat)
        self.assertIn("'Fig2.pdf'",mat)
        self.assertIn(r'\caption{Gain \& 3\%}',read_text(pr.main))
        self.assertIn(r'\label{fig:Fig2}',read_text(pr.main))
        self.assertFalse((pr.paper/'Fig2.pdf').exists())
        (pr.paper/'Fig2.pdf').write_bytes(b'PDF')
        self.assertIn('Fig2.pdf',dependencies(pr).names)
        with self.assertRaises(ValueError):
            new_plot(pr,'Fig2','example.csv',0,1,'x','y','Replacement')
        with self.assertRaises(ValueError):
            recipes(pr,'../../bad','example.csv',0,1,'x','y')
        with self.assertRaises(ValueError):
            recipes(pr,'Fig3','example.csv',0,22,'x','y')

    def test_changed_pdf_invalidates_map(self):
        raw=(self.pr.paper/'Fig1.pdf').read_bytes()
        curve={'count':1,'points':[[.3,.1,0,1,2]]}
        obj={'pdf':hashlib.sha256(raw).hexdigest(),'axes':[{'lines':[curve]}]}
        good=json.dumps(obj)
        self.assertEqual(mapping(raw,good),obj)
        self.assertFalse(mapping(raw+b'\n',good))
        curve['points'][0][2]=float('inf')
        self.assertFalse(mapping(raw,json.dumps(obj)))
        curve['points']=6
        self.assertFalse(mapping(raw,json.dumps(obj)))
        before=tree_stamp(self.pr)
        (self.pr.paper/'Fig1.pdf').write_bytes(raw+b'\n')
        self.assertNotEqual(before,tree_stamp(self.pr))

    def test_template_excludes_unrelated_siblings(self):
        root=self.base/'Templates'
        root.mkdir()
        template=root/'example.tex'
        template.write_text(r"""\documentclass{report-local}
\begin{document}
\title{RSSTUDIOTITLE}
% RS_STUDIO_BODY
\end{document}
""",'utf-8')
        (root/'report-local.cls').write_text(r'\LoadClass{article}\RequirePackage{included}','utf-8')
        (root/'included.sty').write_text('% test','utf-8')
        for name in ['other.pdf','other.tex','other.csv','other.bib','other.cls']:
            (root/name).write_text('UNRELATED','utf-8')
        self.assertEqual({name for p,name in template_assets(template)},{'report-local.cls','included.sty'})
        text=converted(self.pr,'general',layout='template',template=template)
        copy=clone_with(self.pr,self.base,'general',text,{},template)
        self.assertTrue((copy/'paper/report-local.cls').exists())
        self.assertTrue((copy/'paper/included.sty').exists())
        self.assertFalse(list((copy/'paper').glob('other.*')))
        self.assertNotIn('% RS_STUDIO_BODY',read_text(copy/'paper/main.tex'))

    def test_single_file_import_is_scoped_and_preserves_ordinary_plots(self):
        from project_io import import_latex
        raw=self.base/'Downloads'
        (raw/'plots').mkdir(parents=True)
        (raw/'report.tex').write_text(
            r'\documentclass{article}\input{part}\includegraphics{plots/graph}\bibliography{literature}','utf-8')
        (raw/'part.tex').write_text('Section','utf-8')
        (raw/'plots/graph.pdf').write_bytes(b'Example')
        (raw/'other.pdf').write_bytes(b'Unrelated')
        (raw/'main.tex').write_text('Other manuscript','utf-8')
        (raw/'literature.bib').write_text('@misc{x,title={Example}}','utf-8')
        copy=Project(import_latex(raw/'report.tex',self.base))
        self.assertEqual({name.as_posix() for p,name in copy.assets()},
                         {'main.tex','part.tex','plots/graph.pdf','literature.bib'})
        self.assertEqual(copy.last,(raw/'report.tex').read_bytes())

    def test_biber_error_hint(self):
        self.assertIn('Biber',diagnosis('','failed to run biber (os error 2)',True)[1])
        self.assertEqual(diagnosis('','error: main.tex:7: Undefined control sequence.',True)[0],7)


if __name__=='__main__':
    unittest.main()
