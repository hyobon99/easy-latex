import io
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
import zipfile

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'editor'))
from home import new_project
from workspace import Project, Conflict, read_text
from project_io import write_archive, import_latex, import_zip
from provenance import figure_changes,remember_figure,set_inputs,inputs,is_trusted,set_trust
from metrics import compute,save_metrics,approve,restore_metrics,metrics,link,evaluate,locations,dataset


class Research(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder=Path(temp.name).resolve()
        self.pr=Project(new_project(self.folder/'실험 원고'))
        self.data=self.pr.base/'plots/data'
        self.measure=self.data/'rate.csv'
        self.measure.write_text('x,fps\n0,59.8\n1,60.2\n','utf8')
        self.rule={'file':'rate.csv','op':'mean','column':'fps','digits':2}

    def test_metric_and_selective_refresh(self):
        result=compute(self.pr,self.rule)
        self.assertEqual(result['value'],'60.00')
        text=read_text(self.pr.main)
        pos=text.index(r'\end{abstract}')
        new=link(text,'Rate',pos,pos)
        pos=new.index(r'\end{document}')
        new=link(new,'Rate',pos,pos)
        save_metrics(self.pr,{'Rate':self.rule|result,'Elsewhere':self.rule|result},new)
        self.assertEqual(len(locations(read_text(self.pr.main),'Rate')),2)
        self.measure.write_text('x,fps\n0,60.3\n1,60.1\n','utf8')
        review=evaluate(self.pr,True)
        self.assertTrue(review['Rate']['changed'])
        approve(self.pr,review,['Rate'])
        self.assertIn('60.20',read_text(self.pr.paper/'rs-values.tex'))
        self.assertEqual(metrics(self.pr)['Elsewhere']['value'],'60.00')
        self.assertTrue(evaluate(self.pr)['Elsewhere']['changed'])
        self.assertFalse(evaluate(self.pr)['Rate']['changed'])
        history=sorted((self.pr.state/'metric-history').glob('*.zip'))[-1]
        restore_metrics(self.pr,history)
        self.assertEqual(metrics(self.pr)['Rate']['value'],'60.00')

    def test_stale_review_is_rejected(self):
        result=compute(self.pr,self.rule)
        save_metrics(self.pr,{'Rate':self.rule|result},read_text(self.pr.main))
        pending=evaluate(self.pr,True)
        self.measure.write_text('x,fps\n0,12\n','utf8')
        with self.assertRaises(Conflict):
            approve(self.pr,pending,['Rate'])
        self.measure.write_text('x,fps\n0,nan\n','utf8')
        self.assertTrue(evaluate(self.pr)['Rate']['error'])
        with self.assertRaises(ValueError):
            compute(self.pr,self.rule|{'file':'../../settings.csv'})

    def test_spreadsheets_and_arrays(self):
        from openpyxl import Workbook
        import numpy as np
        ws=Workbook()
        ws.active.append(['seconds','fps'])
        ws.active.append([0,4])
        ws.active.append([1,6])
        ws.save(self.data/'book.xlsx')
        np.save(self.data/'vec.npy',np.array([4,6]))
        np.savez(self.data/'mat.npz',x=[1,2],fps=[4,6])
        for file,col in (('vec.npy','C1'),('book.xlsx','fps'),('mat.npz','fps')):
            self.assertEqual(compute(self.pr,self.rule|{'file':file,'column':col})['value'],'5.00')

    def test_figure_and_code_tracking(self):
        self.assertFalse(figure_changes(self.pr)['Fig1']['verified'])
        remember_figure(self.pr,'Fig1','Python')
        self.assertTrue(figure_changes(self.pr)['Fig1']['verified'])
        (self.data/'example.csv').write_text('a,b\n1,2','utf-8')
        self.assertIn('data/example.csv',figure_changes(self.pr,True)['Fig1']['changes'])
        set_inputs(self.pr,'Fig1',['rate.csv'])
        self.assertEqual(list(inputs(self.pr,'Fig1')),['rate.csv'])
        set_trust(self.pr,True)
        self.assertTrue(is_trusted(self.pr))
        (self.pr.base/'plots/Python/Fig1.py').write_text('print(1)','utf8')
        self.assertFalse(is_trusted(self.pr))
        set_trust(self.pr,False)

    def test_submission_and_research_roundtrip(self):
        for name in ('test.mat','test.npy','test.xlsx','raw.xyz'):
            (self.data/name).write_bytes(b'test')
        (self.pr.paper/'unused.csv').write_bytes(b'unrelated')
        (self.pr.paper/'old-figure.pdf').write_bytes(b'unrelated')
        submission=self.folder/'submit.zip'
        submission.write_bytes(self.pr.source_zip())
        with zipfile.ZipFile(submission) as z:
            self.assertIn('Fig1.pdf',z.namelist())
            self.assertNotIn('unused.csv',z.namelist())
            self.assertNotIn('old-figure.pdf',z.namelist())
        target=import_zip(submission,self.folder)
        self.assertEqual((target/'paper/main.tex').read_bytes(),self.pr.last)
        research=self.folder/'handoff.zip'
        write_archive(self.pr,research)
        dest=import_zip(research,self.folder)
        for name in ('test.mat','test.npy','test.xlsx','raw.xyz'):
            self.assertEqual((dest/'plots/data'/name).read_bytes(),b'test')
        self.assertFalse((dest/'.session').exists())

    def test_generic_project_preserves_includes(self):
        raw=self.folder/'plain'
        raw.mkdir()
        (raw/'images').mkdir()
        (raw/'report.tex').write_text(r'\documentclass{article}\input{part}\graphicspath{{images/}}\includegraphics{example}\bibliography{references}',encoding='utf8')
        (raw/'references.bib').write_text('@misc{a,title={A title}}','utf8')
        (raw/'part.tex').write_text('Hello','utf8')
        (raw/'images/example.pdf').write_bytes(b'Example')
        before={str(p):p.read_bytes() for p in raw.rglob('*') if p.is_file()}
        imported=Project(import_latex(raw,self.folder))
        self.assertEqual(imported.bib.name,'references.bib')
        creation=zipfile.ZipFile(io.BytesIO(imported.source_zip()))
        self.assertEqual(set(creation.namelist()),{'main.tex','part.tex','images/example.pdf','references.bib'})
        self.assertEqual(before,{str(p):p.read_bytes() for p in raw.rglob('*') if p.is_file()})

if __name__=='__main__':
    unittest.main()
