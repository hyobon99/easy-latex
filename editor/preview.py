"""Virtual, continuous PDF page canvas. Only visible pages are rasterised."""
from i18n import tr
from collections import OrderedDict
import math
import pdf_engine
from PySide6.QtCore import Qt,Signal,QTimer,QRectF,QPointF,QPoint
from PySide6.QtGui import QPainter,QColor,QImage,QPen,QBrush
from PySide6.QtWidgets import QAbstractScrollArea,QFrame
from workspace import Sync
from host import shortcut_label

class Preview(QAbstractScrollArea):
    pageChanged=Signal(int,int)
    picked=Signal(int,str,int)
    zoomRequested=Signal(int)
    def __init__(self):
        super().__init__()
        self.setObjectName('preview')
        self.setFrameShape(QFrame.NoFrame)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOn)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.viewport().setCursor(Qt.IBeamCursor)
        self.viewport().setToolTip(shortcut_label(tr('Double-click a sentence to edit it on the left. Use Ctrl + wheel to zoom.')))
        self.verticalScrollBar().valueChanged.connect(self._page)
        self.zoom='width'
        self.scale=1.0
        self.doc=None
        self.sync=Sync()
        self.cache=OrderedDict()
        self.crop=0
        self.pad=14
        self.gap=17
        self.pw=595.28
        self.ph=841.89
        self.current=0
        self.last=-1
        self.mark=None
        self.fade=QTimer(self,interval=1650,singleShot=True)
        self.fade.timeout.connect(self.clearMark)
        self.raw=b''
        self.words={}
    def clearMark(self):
        self.mark=None
        self.viewport().update()
    def load(self,raw,sync):
        keep=self.anchor()
        doc=pdf_engine.Document(raw)
        if not len(doc) or doc.needs_pass:raise RuntimeError(tr('PDF has no pages.'))
        if self.doc:self.doc.close()
        self.doc=doc
        self.raw=raw
        self.sync=sync
        self.cache.clear()
        self.words.clear()
        self.pw=self.doc[0].rect.width
        self.ph=self.doc[0].rect.height
        self.last=-1
        self.mark=None
        self.layoutPages(keep)
    def step(self):return self.ph*self.scale+self.gap
    def anchor(self):return max(0,(self.verticalScrollBar().value()-self.pad)/self.step())
    def resizeEvent(self,event):
        a=self.anchor()
        super().resizeEvent(event)
        self.layoutPages(a)
    def layoutPages(self,anchor=None):
        if self.doc is None:return
        if anchor is None:anchor=self.anchor()
        v=self.viewport()
        w=max(120,v.width()-2*self.pad)
        h=max(100,v.height()-2*self.pad)
        self.crop=0
        if self.zoom=='width':scale=w/self.pw
        elif self.zoom=='page':scale=min(w/self.pw,h/self.ph)
        elif self.zoom=='text':
            self.crop=108
            scale=w/(self.pw-136)
        else:scale=float(self.zoom)*.01*96/72
        self.scale=max(.14,scale)
        xb=self.horizontalScrollBar();yb=self.verticalScrollBar()
        xb.setPageStep(v.width());yb.setPageStep(v.height())
        xb.setRange(0,max(0,round(self.pw*self.scale-w)) if self.zoom not in ('width','text','page') else 0)
        yb.setRange(0,max(0,math.ceil(len(self.doc)*self.step()-self.gap+2*self.pad-v.height())))
        yb.setSingleStep(34)
        yb.setValue(round(self.pad+anchor*self.step()) if anchor>.001 else 0)
        self._page()
        v.update()
    def zoomTo(self,value):
        old=self.anchor()
        self.zoom=value
        self.layoutPages(old)
    def leftOffset(self):
        return (self.pad-self.crop*self.scale if self.crop else max(self.pad,(self.viewport().width()-self.pw*self.scale)*.5))-self.horizontalScrollBar().value()
    def pageRect(self,i):
        return QRectF(self.leftOffset(),self.pad+i*self.step()-self.verticalScrollBar().value(),self.pw*self.scale,self.ph*self.scale)
    def _page(self,*a):
        if self.doc is None:return
        i=max(0,min(len(self.doc)-1,int((self.verticalScrollBar().value()+min(self.viewport().height()*.35,self.step()*.46))/self.step())))
        self.current=i
        if self.last!=i:
            self.last=i
            self.pageChanged.emit(i+1,len(self.doc))
    def go(self,i):
        if not self.doc:return
        self.verticalScrollBar().setValue(round(max(0,min(i,len(self.doc)-1))*self.step()))
    def follow(self,line,force=False,flash=True):
        if not self.doc:return
        anchor=self.sync.find(line)
        if not anchor:return
        k=anchor.page
        if not 0<=k<len(self.doc):return
        box=self.pageRect(k)
        v=self.viewport().height()
        t=anchor.y*self.scale+box.y()
        b=anchor.bottom*self.scale+box.y()
        if force or t<8 or (b>v-14 and (t>v*.45 or b-t<v*.87)):
            self.verticalScrollBar().setValue(round(k*self.step()+max(0,anchor.y*self.scale-min(v*.22,130))))
        if flash:
            self.mark=anchor;self.fade.start()
            self.viewport().update()
    def scrollContentsBy(self,dx,dy):
        self.viewport().update()
    def pageImage(self,k):
        density=max(1.8,min(2.5,self.devicePixelRatioF()*1.3))
        width=min(2940,max(240,round(self.pw*self.scale*density)))
        key=(k,width)
        if key not in self.cache:
            page=self.doc[k]
            z=width/page.rect.width
            img=page.image(z)
            self.cache[key]=img
            limit=max(2,min(6,int(67000000/img.sizeInBytes())))
            while len(self.cache)>limit:self.cache.popitem(last=False)
        else:self.cache.move_to_end(key)
        return self.cache[key]
    def paintEvent(self,e):
        p=QPainter(self.viewport())
        p.fillRect(e.rect(),QColor('#e6ebef'))
        if self.doc is None:
            p.setPen(QColor('#42586c'));p.drawText(self.viewport().rect(),Qt.AlignCenter,tr('Preparing PDF…'))
            p.end();return
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        first=max(0,int((self.verticalScrollBar().value()-self.pad)/self.step()))
        for idx in range(first,len(self.doc)):
            rect=self.pageRect(idx)
            if rect.top()>self.viewport().height()+2:break
            if rect.bottom()<-2:continue
            p.fillRect(rect.translated(0,2).adjusted(-2,-1,2,2),QColor(31,55,72,20))
            p.fillRect(rect.adjusted(-1,-1,1,1),QColor('#cbd5dc'))
            p.drawImage(rect,self.pageImage(idx))
            if self.mark and self.mark.page==idx:
                a=self.mark
                r=QRectF(rect.left()+118*self.scale,rect.top()+(a.y-2)*self.scale,
                           448*self.scale,max(12,(a.bottom-a.y+4)*self.scale))
                p.fillRect(r,QColor(35,143,146,17))
                p.fillRect(QRectF(r.left()-4,r.top(),3,r.height()),QColor('#13857e'))
        p.end()
    def wheelEvent(self,e):
        if e.modifiers()&Qt.ControlModifier:
            self.zoomRequested.emit(1 if e.angleDelta().y()>0 else -1)
            e.accept();return
        super().wheelEvent(e)
    def pick(self,pos):
        if self.doc is None:return
        k=int((pos.y()+self.verticalScrollBar().value()-self.pad)/self.step())
        if not 0<=k<len(self.doc):return
        box=self.pageRect(k)
        if not box.contains(pos):return
        x=(pos.x()-box.x())/self.scale
        y=(pos.y()-box.y())/self.scale
        line=self.sync.at(k,x,y)
        if not line:return
        if k not in self.words:self.words[k]=self.doc[k].get_text('words',sort=True)
        word='';occurrence=0
        best=1e9
        for x0,y0,x1,y1,w,*_ in self.words[k]:
            dist=max(0,x0-x,x-x1)**2+2*max(0,y0-y,y-y1)**2
            if dist<best and dist<150:
                best=dist;word=w.strip('()[]{},.?!:;"•').replace('ﬁ','fi').replace('ﬂ','fl')
                ix=x0;iy=y0
        if word:
            a=self.sync.find(line)
            if a:
                occurrence=sum(1 for x0,y0,x1,y1,w,*_ in self.words[k]
                    if (y0<iy-4 or (abs(y0-iy)<=4 and x0<ix-2)) and a.y-3<=y0<=a.bottom and
                    w.strip('()[]{},.?!:;"•').casefold()==word.casefold())
        self.mark=self.sync.find(line)
        self.fade.start()
        self.viewport().update()
        self.picked.emit(line,word,occurrence)
    def mouseDoubleClickEvent(self,e):
        if e.button()==Qt.LeftButton:self.pick(e.position());e.accept()
        else:super().mouseDoubleClickEvent(e)
    def keyPressEvent(self,e):
        if e.key()==Qt.Key_Home:self.go(0);return
        if e.key()==Qt.Key_End and self.doc:self.go(len(self.doc)-1);return
        super().keyPressEvent(e)
