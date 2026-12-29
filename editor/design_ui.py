"""Per-panel plot controls, point inspection, new plots and batch styling."""
from __future__ import annotations
from i18n import tr, localized

import copy
import hashlib
import json
import math
import re
import shutil
import time
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, Signal, QRectF
from PySide6.QtGui import QColor,QPainter,QPen
from PySide6.QtWidgets import (QAbstractItemView,QCheckBox,QColorDialog,QComboBox,QDialog,QDoubleSpinBox,
    QFileDialog,QFormLayout,QHeaderView,QGroupBox,QHBoxLayout,QInputDialog,QLineEdit,QMessageBox,QScrollArea,
    QSpinBox,QSplitter,QTableWidgetItem,QVBoxLayout,QWidget)

from panels import Panel,line,hint,item,selected,current,table,warn,confirm,combo
from theme import button,lab
from figtools import Artwork,catalog,checked,file_bytes,DEFAULTS,matlab_path
from workspace import atomic,read_text
from provenance import remember_figure,confirm_run,data_files,input_names,set_inputs,load,dump,store
from project_io import inside,write_archive
import metrics

WIDTHS=localized(lambda: [(0,tr('Original width')),(85,tr('1 column · 85 mm')),(90,tr('1 column · 90 mm')),(170,tr('2 columns · 170 mm')),(180,tr('2 columns · 180 mm'))])
LEGENDS=localized(lambda: [('keep',tr('From code')),('northwest',tr('Top left')),('northeast',tr('Top right')),('southwest',tr('Bottom left')),
         ('southeast',tr('Bottom right')),('best',tr('Auto'))])
COLORS=['#0072BD','#D95319','#EDB120','#7E2F8E','#77AC30','#4DBEEE','#A2142F']
FORMATS=localized(lambda: [('',tr('From code')),('plain',tr('Decimal')),('sci',tr('Scientific'))])
MARKERS=localized(lambda: [('',tr('From code')),('None',tr('None')),('o',tr('Circle')),('s',tr('Square')),('^',tr('Triangle')),('d',tr('Diamond')),('+','+'),('x','×'),('*',tr('Star'))])
STYLES=localized(lambda: [('',tr('From code')),('-',tr('Solid')),('--',tr('Dashed')),('-.',tr('Dash-dot')),(':',tr('Dotted'))])


def spin(a,b,start=0,step=1,digits=None):
    w=QSpinBox() if digits is None else QDoubleSpinBox()
    if digits is not None:
        w.setDecimals(digits)
    w.setRange(a,b)
    w.setValue(start)
    w.setSingleStep(step)
    return w


def set_combo(w,data):
    w.setCurrentIndex(max(0,w.findData(data)))


def mapping(raw,meta):
    if not raw or not meta or len(meta)>16*1024*1024:return {}
    def valid(row,n):
        return isinstance(row,list) and len(row)==n and all(isinstance(x,(int,float)) and math.isfinite(x) for x in row)
    try:
        obj=json.loads(meta)
        if obj['pdf']!=hashlib.sha256(raw).hexdigest():return {}
        if not isinstance(obj['axes'],list) or len(obj['axes'])>128:return {}
        for ax in obj['axes']:
            if not isinstance(ax,dict) or not isinstance(ax.get('lines'),list):return {}
            if ax.get('legend') and not valid(ax['legend'],4):return {}
            for curve in ax['lines']:
                if not isinstance(curve,dict) or not isinstance(curve.get('count'),int):return {}
                if not isinstance(curve.get('stride',1),int) or not isinstance(curve.get('points',[]),list):return {}
                if any(not valid(r,5) for r in curve.get('points',[])):return {}
        return obj
    except (KeyError,TypeError,ValueError,OverflowError,RecursionError):
        return {}


class Properties(QScrollArea):
    def __init__(self,dialog):
        super().__init__()
        self.dialog=dialog
        self.setWidgetResizable(True)
        self.setFrameShape(QScrollArea.NoFrame)
        self.setMinimumWidth(338)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.updating=True
        self.design={}
        self.meta={}
        self.point=None
        w=QWidget()
        w.setStyleSheet('QWidget#propertySheet{background:#f7fafb;}')
        w.setObjectName('propertySheet')
        self.setWidget(w)
        root=QVBoxLayout(w)
        root.setContentsMargins(14,12,14,14)
        root.setSpacing(9)
        self.note=hint(tr('Run a preview to select lines and data points.'))
        root.addWidget(self.note)
        self.sizePreset=combo(WIDTHS)
        self.w=spin(0,480)
        self.h=spin(0,650)
        for control in (self.w,self.h):
            control.setSpecialValueText(tr('Auto'))
            control.setSuffix(' mm')
        self.sizePreset.currentIndexChanged.connect(lambda *_:self.w.setValue(self.sizePreset.currentData() or 0))
        self.dpi=combo([(0,tr('Original settings')),(150,'150 dpi'),(300,'300 dpi'),(600,'600 dpi')])
        self.dpi.setToolTip(tr('Rendering resolution for raster elements. This does not add detail to the original photo.'))
        self.layoutBox=combo([('keep',tr('Original layout')),('stack',tr('Stack vertically')),('side',tr('Stack horizontally'))])
        self.mono=QCheckBox(tr('Monochrome lines'))
        self.letters=QCheckBox(tr('Label (a), (b)'))
        self.pointFont=QCheckBox(tr('Match sizes'))
        form=self.group(root,tr('Output size and panels'))
        form.addRow(tr('Width'),self.sizePreset)
        form.addRow(tr('Width × height'),line(self.w,self.h))
        form.addRow(tr('Layout'),line(self.layoutBox,self.dpi))
        form.addRow(line(self.mono,self.letters,self.pointFont))
        self.axis=spin(1,64,1)
        self.series=spin(1,120,1)
        self.axis.valueChanged.connect(self.choose)
        self.series.valueChanged.connect(self.choose)
        self.selectedLabel=hint(tr('Apply only to this line'))
        form=self.group(root,tr('Plot and lines'))
        form.addRow(line(tr('Panel'),self.axis,tr('Curve'),self.series,None))
        form.addRow(self.selectedLabel)
        self.name=QLineEdit()
        self.name.setPlaceholderText(tr('Name in legend'))
        form.addRow(tr('Name'),self.name)
        self.col=QLineEdit()
        self.col.setPlaceholderText('#0072BD')
        self.colorBtn=button(tr('Pick color'),self.pickColor,role='outline')
        form.addRow(tr('Color'),line(self.col,self.colorBtn))
        swatches=[]
        for n,c in enumerate(COLORS,1):
            b=button('',lambda checked=False,color=c:self.color(color))
            b.setFixedSize(24,20)
            b.setToolTip(f'MATLAB {n}   {c}')
            b.setAccessibleName(tr('Color ')+str(n)+' '+c)
            b.setStyleSheet('QPushButton{background:'+c+';border:1px solid #b6c3cb;border-radius:3px;} QPushButton:hover{border:2px solid #1d333e;}')
            swatches.append(b)
        form.addRow('',line(*swatches,None))
        self.lw=spin(0,12,0,.1,1)
        self.lw.setSpecialValueText(tr('Auto'))
        self.lw.setSuffix(' pt')
        self.ls=combo(STYLES)
        self.marker=combo(MARKERS)
        form.addRow(tr('Line width'),self.lw)
        form.addRow(tr('Style'),line(self.ls,self.marker))
        self.sample=hint(tr('Select a point'))
        self.lookup=button(tr('Find source row'),self.findPoint,role='outline')
        self.lookup.setEnabled(False)
        form.addRow(line(self.sample,self.lookup))
        form=self.group(root,tr('Axes and legend'))
        self.title=QLineEdit()
        self.x=QLineEdit()
        self.y=QLineEdit()
        self.xlim=QLineEdit()
        self.ylim=QLineEdit()
        self.dx=QLineEdit()
        self.dy=QLineEdit()
        self.xstyle=combo(FORMATS)
        self.ystyle=combo(FORMATS)
        for c in (self.xlim,self.ylim):
            c.setPlaceholderText(tr('min, max'))
        for c in (self.dx,self.dy):
            c.setPlaceholderText(tr('Tick interval'))
        self.cols=spin(0,32)
        self.cols.setSpecialValueText(tr('Auto'))
        self.order=QLineEdit()
        self.order.setPlaceholderText(tr('Order   2, 1, 3'))
        self.hideLegend=QCheckBox(tr('Hide legend'))
        self.move=button(tr('Reset position'),self.clearDrag,role='inline')
        form.addRow(tr('Title'),self.title)
        form.addRow(tr('X axis'),self.x)
        form.addRow(tr('Range'),line(self.xlim,self.dx))
        form.addRow(tr('Format'),self.xstyle)
        form.addRow(tr('Y axis'),self.y)
        form.addRow(tr('Range'),line(self.ylim,self.dy))
        form.addRow(tr('Format'),self.ystyle)
        form.addRow(tr('Legend columns'),line(self.cols,self.order))
        form.addRow(line(self.hideLegend,None,self.move))
        root.addStretch()
        for c in (self.col,self.name,self.title,self.x,self.y,self.xlim,self.ylim,self.dx,self.dy,self.order):
            c.textEdited.connect(self.updateSpec)
        for c in (self.w,self.h,self.lw,self.cols):
            c.valueChanged.connect(self.updateSpec)
        for c in (self.ls,self.marker,self.xstyle,self.ystyle,self.layoutBox,self.dpi):
            c.currentIndexChanged.connect(self.updateSpec)
        for c in (self.letters,self.mono,self.pointFont,self.hideLegend):
            c.toggled.connect(self.updateSpec)
        self.error=''
        self.updating=False

    def group(self,parent,title):
        box=QGroupBox(title)
        form=QFormLayout(box)
        form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        form.setVerticalSpacing(7)
        parent.addWidget(box)
        return form

    def getPanel(self):
        return self.design.get('panels',{}).get('a'+str(self.axis.value()),{})

    def color(self,value):
        self.col.setText(value)
        self.updateSpec()

    def pickColor(self):
        color=QColorDialog.getColor(QColor(self.col.text() or COLORS[(self.series.value()-1)%7]),self)
        if color.isValid():
            self.col.setText(color.name())
            self.updateSpec()

    def setDesign(self,spec):
        self.updating=True
        self.design=copy.deepcopy(spec or {})
        self.error=''
        self.point=None
        self.lookup.setEnabled(False)
        self.sample.setText(tr('Select a point'))
        self.axis.setValue(1)
        self.series.setValue(1)
        for key,w in [('mono',self.mono),('letters',self.letters),('pointFont',self.pointFont)]:
            w.setChecked(bool(self.design.get(key)))
        set_combo(self.layoutBox,self.design.get('layout','keep'))
        set_combo(self.dpi,self.design.get('dpi',0))
        set_combo(self.sizePreset,self.design.get('width',0))
        self.w.setValue(int(self.design.get('width',0)))
        self.h.setValue(int(self.design.get('height',0)))
        self.updating=False
        self.choose()

    def metadata(self,meta):
        self.meta=meta
        if meta:
            self.note.setText(tr('Click a line to inspect a point. Drag the legend to move it.'))
        else:
            self.note.setText(tr('Run a preview to select lines and data points.'))
        self.descriptions()

    def descriptions(self):
        axes=self.meta.get('axes',[])
        a,b=self.axis.value()-1,self.series.value()-1
        ax=axes[a] if a<len(axes) else {}
        lines=ax.get('lines',[])
        series=lines[b] if b<len(lines) else {}
        stride=series.get('stride',1)
        self.selectedLabel.setText((tr('{0}   ·   {1} points', str(series.get('label',''))[:34], format(series.get('count',0), ','))+
                        (tr('  ·  Step: {0} points', stride) if stride>1 else '')) if series else tr('Applied by line order when regenerated'))
        for control,k in ((self.title,'title'),(self.x,'xlabel'),(self.y,'ylabel')):
            control.setPlaceholderText(str(ax.get(k,tr('From code')))[:70])
        self.name.setPlaceholderText(str(series.get('label',tr('Name in legend'))))
        self.col.setPlaceholderText(str(series.get('color','#0072BD')))

    def choose(self,*_):
        if self.updating:
            return
        self.updating=True
        panel=self.getPanel()
        line=panel.get('lines',{}).get('s'+str(self.series.value()),{})
        self.name.setText(line.get('label',''))
        self.lw.setValue(float(line.get('width',0)))
        self.col.setText(str(line.get('color','')))
        set_combo(self.ls,line.get('style',''))
        set_combo(self.marker,line.get('marker',''))
        for c,k in [(self.x,'xlabel'),(self.y,'ylabel'),(self.title,'title'),
                    (self.xlim,'xlim'),(self.ylim,'ylim'),(self.dx,'xstep'),(self.dy,'ystep'),(self.order,'order')]:
            value=panel.get(k,'')
            c.setText(', '.join(map(str,value)) if isinstance(value,list) else str(value))
        set_combo(self.xstyle,panel.get('xformat',''))
        set_combo(self.ystyle,panel.get('yformat',''))
        self.cols.setValue(int(panel.get('columns',0)))
        self.hideLegend.setChecked(bool(panel.get('hideLegend')))
        self.move.setEnabled('legendPos' in panel)
        self.descriptions()
        self.updating=False
        self.error=''

    def clearDrag(self):
        self.getPanel().pop('legendPos',None)
        self.move.setEnabled(False)
        self.updateSpec()

    def dropLegend(self,index,x,y):
        self.axis.setValue(index+1)
        self.design.setdefault('panels',{}).setdefault('a'+str(index+1),{})['legendPos']=[round(x,5),round(y,5)]
        self.move.setEnabled(True)
        self.updateSpec()
        self.dialog.say(tr('Legend moved. Run a preview to check its position.'))

    def inspectPoint(self,a,b,values):
        self.axis.setValue(a+1)
        self.series.setValue(b+1)
        self.dialog.tabs.setCurrentIndex(0)
        self.point=values
        self.sample.setText(tr('Point {0}  ·  x {1}\ny {2}', int(values[2])+1, format(values[3], '.7g'), format(values[4], '.7g')))
        self.lookup.setEnabled(True)
        self.ensureWidgetVisible(self.sample)

    def findPoint(self):
        if self.point is None:
            return
        try:
            files=[f for f in input_names(self.dialog.pr,self.dialog.art.key) if Path(f).suffix.lower() in metrics.SUPPORTED]
            if not files:
                raise ValueError(tr('No linked tabular data found.'))
            file=files[0]
            if len(files)>1:
                file,ok=QInputDialog.getItem(self,tr('Source data'),tr('File'),files,0,False)
                if not ok:return
            path=inside(self.dialog.pr.base,'plots/data/'+file)
            labels=metrics.columns(path)
            key,ok=QInputDialog.getItem(self,tr('Find source row'),tr('Column to compare with the plotted x value'),labels,0,False)
            if not ok:return
            cut=labels.index(key)
            x=self.point[3]
            dlg=Panel(self,file,tr('Rows matching {0} = {1} · Derived results may have several rows with the same x value.', key, format(x, '.8g')),(870,420))
            t=table([tr('Data rows')]+labels[:40],None)
            t.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
            rows=metrics.dataset(path)
            next(rows)
            try:
                for i,record in enumerate(rows,1):
                    try:equal=math.isclose(float(record[cut]),x,rel_tol=1e-7,abs_tol=1e-10)
                    except (ValueError,IndexError,TypeError):equal=False
                    if equal:
                        item(t,i,*record[:40])
                    if t.rowCount()>=100:break
            finally:rows.close()
            dlg.box.addWidget(t)
            dlg.notice.setText(tr('Showing {0} rows · Limit 100', t.rowCount()) if t.rowCount() else tr('No matching x value · Check whether the data was transformed.'))
            dlg.exec()
        except Exception as exc:warn(self,exc)

    def updateSpec(self,*_):
        if self.updating:return
        try:
            if (0<self.w.value()<30) or (0<self.h.value()<18):
                raise ValueError(tr('Minimum size is 30 mm wide and 18 mm high.'))
            series={'width':self.lw.value(),'label':self.name.text().strip(),'color':self.col.text().strip(),
                    'marker':self.marker.currentData(),'style':self.ls.currentData()}
            if series['color'] and not re.fullmatch(r'#[0-9a-fA-F]{6}',series['color']):
                raise ValueError(tr('Enter a color such as #0072BD.'))
            rm=lambda d:{k:v for k,v in d.items() if v}
            p=copy.deepcopy(self.getPanel())
            curves=p.setdefault('lines',{})
            s='s'+str(self.series.value())
            curves[s]=rm(series)
            p.update(lines=rm(curves),title=self.title.text(),xlabel=self.x.text(),ylabel=self.y.text(),
                     xformat=self.xstyle.currentData(),yformat=self.ystyle.currentData(),
                     columns=self.cols.value(),hideLegend=self.hideLegend.isChecked())
            for c,name in [(self.xlim,'xlim'),(self.ylim,'ylim')]:
                bounds=[float(n) for n in c.text().split(',')] if c.text().strip() else []
                if bounds and (len(bounds)!=2 or not all(map(math.isfinite,bounds)) or bounds[0]>=bounds[1]):
                    raise ValueError(tr('Enter the range as min, max.'))
                p[name]=bounds
            for c,name in [(self.dx,'xstep'),(self.dy,'ystep')]:
                step=float(c.text()) if c.text().strip() else None
                if step is not None and (not math.isfinite(step) or step<=0):
                    raise ValueError(tr('The tick interval must be positive.'))
                p[name]=step
            order=[int(x) for x in self.order.text().split(',')] if self.order.text().strip() else []
            if sorted(order)!=list(range(1,len(order)+1)):
                raise ValueError(tr('Legend order has missing or repeated numbers.'))
            p['order']=order
            panels=copy.deepcopy(self.design.get('panels',{}))
            panels['a'+str(self.axis.value())]=rm(p)
            self.design=rm(dict(width=self.w.value(),height=self.h.value(),dpi=self.dpi.currentData(),mono=self.mono.isChecked(),
                        layout=None if self.layoutBox.currentData()=='keep' else self.layoutBox.currentData(),
                        letters=self.letters.isChecked(),pointFont=self.pointFont.isChecked(),panels=rm(panels)))
            self.error=''
        except Exception as exc:
            self.error=str(exc)
        self.dialog.invalidate()
        if self.error:
            self.dialog.say(self.error,True)


class NewPlot(Panel):
    def __init__(self,studio):
        super().__init__(studio,tr('Create a figure'),tr('Select two source columns. Code runs only when you choose Run preview.'),(660,480))
        self.studio=studio
        self.pr=studio.pr
        self.pick=None
        self.file=combo([(n,n) for n,p in data_files(self.pr).items() if p.suffix.lower() in metrics.SUPPORTED])
        self.x=QComboBox()
        self.y=QComboBox()
        self.xname=QLineEdit()
        self.yname=QLineEdit()
        self.name=QLineEdit()
        self.caption=QLineEdit()
        self.use=QCheckBox(tr('Insert a figure at the end of the manuscript'))
        self.use.setChecked(True)
        seen=catalog(self.pr)
        i=1
        while f'Fig{i}' in seen or (self.pr.paper/f'Fig{i}.pdf').exists():i+=1
        self.name.setText(f'Fig{i}')
        form=QFormLayout()
        form.setVerticalSpacing(11)
        form.addRow(tr('Data'),self.file)
        form.addRow(tr('Figure ID'),self.name)
        form.addRow(tr('X column and label'),line(self.x,self.xname))
        form.addRow(tr('Y column and label'),line(self.y,self.yname))
        form.addRow(tr('Figure caption'),self.caption)
        form.addRow(self.use)
        self.box.addLayout(form)
        self.box.addStretch()
        self.x.currentTextChanged.connect(self.xname.setText)
        self.y.currentTextChanged.connect(self.yname.setText)
        self.file.currentIndexChanged.connect(self.loadCols)
        self.run=self.action(tr('Create and open code'),self.create,True)
        self.loadCols()

    def loadCols(self,*_):
        self.x.clear()
        self.y.clear()
        self.run.setEnabled(False)
        name=self.file.currentData()
        if not name:
            self.notice.setText(tr('Add a file in Data review first.'))
            return
        try:
            cols=metrics.columns(inside(self.pr.base,'plots/data/'+name))
            for field in (self.x,self.y):field.addItems(cols)
            self.y.setCurrentIndex(min(1,len(cols)-1))
            self.run.setEnabled(bool(cols))
            self.notice.setText(tr('Python script') if Path(name).suffix.lower() in ('.npy','.npz')
                                else tr('Python and MATLAB scripts  ·  Running .m files requires MATLAB'))
        except Exception as exc:self.notice.setText(str(exc))

    def create(self):
        from plot_recipes import new_plot
        from research_ui import notify_manuscript
        try:
            key=self.name.text().strip()
            new_plot(self.pr,key,self.file.currentData(),self.x.currentIndex(),self.y.currentIndex(),
                     self.xname.text(),self.yname.text(),self.caption.text(),self.use.isChecked())
            notify_manuscript(self.studio)
            self.pick=('figure',key)
            self.accept()
        except Exception as exc:warn(self,exc)


class Batch(Panel):
    def __init__(self,studio):
        from figure_ui import ArtworkPreview
        super().__init__(studio,tr('Apply styles to multiple figures'),tr('Select a figure to see its current PDF. After generating previews, select each figure to review the changes.'),(1110,700))
        self.pr=studio.pr
        self.studio=studio
        self.list=table([tr('Figures'),tr('Caption'),tr('Engine')],1)
        self.list.setMinimumWidth(286)
        self.preview=ArtworkPreview()
        self.arts={k:Artwork(self.pr,k) for k in catalog(self.pr)}
        self.mat=matlab_path()
        self.engine=combo([('auto',tr("Keep each figure's settings")),('Python','Python')]+([('MATLAB','MATLAB')] if self.mat else []))
        self.outputWidth=combo(WIDTHS)
        self.fontsize=spin(7,24,11)
        self.fontsize.setSuffix(' pt')
        self.scale=spin(.35,3,1,.1,2)
        self.scale.setSuffix(' ×')
        self.legend=combo(LEGENDS)
        self.grid=combo([('keep',tr('From code')),('on',tr('Show')),('off',tr('Hide'))])
        self.mono=QCheckBox(tr('Monochrome lines'))
        self.letters=QCheckBox(tr('Panel labels'))
        self.box.addLayout(line(tr('Engine'),self.engine,tr('Width'),self.outputWidth,tr('Text'),self.fontsize,tr('Curve'),self.scale,None))
        self.box.addLayout(line(tr('Legend'),self.legend,tr('Grid'),self.grid,self.mono,self.letters,None))
        split=QSplitter(Qt.Horizontal)
        split.addWidget(self.list)
        split.addWidget(self.preview)
        split.setSizes([380,680])
        self.box.addWidget(split,1)
        self.currentView=combo([(True,tr('Proposed')),(False,tr('Current manuscript'))])
        self.top.addWidget(self.currentView)
        self.tables={}
        self.job=None
        self.queue=[]
        self.ready={}
        self.drafts={}
        self.tick=QTimer(self,interval=200)
        self.tick.timeout.connect(self.poll)
        self.startBtn=self.action(tr('Generate previews'),self.start)
        self.take=self.action(tr('Apply selected'),self.apply,True)
        self.take.setEnabled(False)
        for k,(title,_) in catalog(self.pr).items():
            lang=self.backend(self.arts[k])
            self.tables[k]=item(self.list,k,title,lang or tr('Installation required'),data=k,checked=bool(lang))
        self.fields=[self.engine,self.outputWidth,self.fontsize,self.scale,self.legend,self.grid,self.mono,self.letters]
        for field in self.fields:
            signal=field.toggled if isinstance(field,QCheckBox) else field.currentIndexChanged if isinstance(field,QComboBox) else field.valueChanged
            signal.connect(self.invalidate)
        self.list.currentCellChanged.connect(self.showPlot)
        self.list.itemChanged.connect(self.refresh)
        self.currentView.currentIndexChanged.connect(self.showPlot)
        if self.tables:self.list.selectRow(0)
        self.refresh()

    def backend(self,art):
        mode=self.engine.currentData()
        if mode=='auto':
            desired=art.settings.get('engine','Python')
            if desired=='MATLAB' and self.mat and art.paths['MATLAB'].is_file():return 'MATLAB'
            if art.paths['Python'].is_file():return 'Python'
            return 'MATLAB' if self.mat and art.paths['MATLAB'].is_file() else None
        return mode if art.paths[mode].is_file() and (mode!='MATLAB' or self.mat) else None

    def refresh(self,*_):
        keys=selected(self.list)
        self.startBtn.setEnabled(bool(keys) and not self.job)
        self.take.setEnabled(bool(keys) and self.ready.keys()>=set(keys) and not self.job)
        if not self.job:
            self.notice.setText(tr('{0} selected  ·  {1} previews', len(keys), len(self.ready)))

    def invalidate(self,*_):
        self.ready.clear()
        self.list.blockSignals(True)
        for k,i in self.tables.items():
            self.list.item(i,2).setText(self.backend(self.arts[k]) or tr('Unavailable'))
        self.list.blockSignals(False)
        self.refresh()
        self.showPlot()

    def showPlot(self,*_):
        k=current(self.list)
        if k in self.arts:
            try:
                change=self.ready.get(k)
                self.preview.setPdf(change['pdf'] if change and self.currentView.currentData() else file_bytes(self.arts[k].paths['pdf']))
            except Exception as exc:self.notice.setText(str(exc))

    def controls(self,enabled):
        for widget in self.fields+[self.list]:widget.setEnabled(enabled)
        self.startBtn.setEnabled(enabled)
        if not enabled:self.take.setEnabled(False)
        else:self.refresh()

    def start(self):
        if self.job:return
        keys=selected(self.list)
        if not keys:return
        try:
            q=[]
            for k in keys:
                art=self.arts[k]
                lang=self.backend(art)
                if not lang:raise ValueError(tr('{0} is missing code or an executable.',k))
                opts=art.settings.copy()
                design=copy.deepcopy(opts.get('design',{}))
                if self.outputWidth.currentData():design['width']=self.outputWidth.currentData()
                if self.letters.isChecked():design['letters']=True
                if self.mono.isChecked():design['mono']=True
                design['pointFont']=True
                opts.update(font=self.fontsize.value(),scale=self.scale.value(),legend=self.legend.currentData(),
                            grid=self.grid.currentData(),design=design)
                if self.legend.currentData()!='keep':
                    for panel in design.get('panels',{}).values():panel.pop('legendPos',None)
                q.append((k,lang,art.script(lang),opts,art.state()))
            if not confirm_run(self,self.pr,'  ·  '.join(k+' ('+lang+')' for k,lang,*_ in q)):return
            self.queue=q
            self.drafts={r[0]:r for r in q}
            self.ready.clear()
            self.controls(False)
            self.nextJob()
        except Exception as exc:self.fail(exc)

    def nextJob(self):
        if not self.queue:
            self.controls(True)
            self.showPlot()
            return
        k,lang,code,opts,snapshot=self.queue.pop(0)
        self.active=k
        art=self.arts[k]
        if art.state()!=snapshot:raise RuntimeError(tr('{0} was changed externally.',k))
        self.work,self.job=art.start(lang,code,opts)
        self.notice.setText(tr('{0} / {1}   ·   {2}   Running {3}', len(self.ready)+1, len(self.drafts), k, lang))
        self.tick.start()

    def poll(self):
        if not self.job or self.job.poll() is None:return
        self.tick.stop()
        job,self.job=self.job,None
        k,lang,code,opts,snapshot=self.drafts[self.active]
        art=self.arts[k]
        try:
            if job.returncode:
                raise RuntimeError(k+tr(' failed to run\n')+read_text(self.work/'render.log')[-640:]+'\n'+read_text(self.work/'worker.log')[-640:])
            if art.state()!=snapshot:raise RuntimeError(tr('Inputs for {0} changed.',k))
            self.ready[k]=art.fetch(self.work,lang,code,opts)
            self.list.selectRow(self.tables[k])
            self.showPlot()
            if self.work.resolve().parent==art.tmp.resolve():shutil.rmtree(self.work,ignore_errors=True)
            self.nextJob()
        except Exception as exc:self.fail(exc)

    def fail(self,exc):
        self.queue=[]
        self.ready.clear()
        self.tick.stop()
        self.controls(True)
        self.showPlot()
        warn(self,exc)

    def apply(self):
        from changes import update,raw
        from research_ui import notify_manuscript
        keys=selected(self.list)
        if self.job or not keys or not self.ready.keys()>=set(keys):return
        try:
            if not confirm(self,tr('Apply figures'),', '.join(keys)+tr(' Apply these changes together? The current figures will be kept in History.')):return
            updates={}
            for k in keys:
                art=self.arts[k]
                if art.state()!=self.drafts[k][-1]:
                    raise ValueError(tr('Inputs for {0} changed. Regenerate the preview.',k))
                art.save_state()
                updates.update({art.paths[n]:value for n,value in self.ready[k].items()})
            expected={p:raw(p) for p in updates}
            for k in keys:
                if self.arts[k].state()!=self.drafts[k][-1]:
                    raise ValueError(tr('{0} was changed externally.',k))
            update(self.pr,updates,expected,'batch')
            for k in keys:remember_figure(self.pr,k,self.drafts[k][1])
            notify_manuscript(self.studio)
            self.accept()
        except Exception as exc:warn(self,exc)

    def reject(self):
        if self.job:
            if not confirm(self,tr('Stop task'),tr('Stop generating previews and close? The manuscript figures will stay as they are.')):return
            self.tick.stop()
            if self.drafts[self.active][1]=='Python' and self.job.poll() is None:self.job.terminate()
            self.job=None
        super().reject()
