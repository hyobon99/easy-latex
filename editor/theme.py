from host import ROOT, MAC
from PySide6.QtCore import Qt,QEvent,QPointF,QRectF,QSize
from PySide6.QtGui import QPainter,QPen,QBrush,QPixmap,QIcon,QColor,QFont,QPainterPath,QPolygonF
from PySide6.QtWidgets import QPushButton,QFrame,QHBoxLayout,QVBoxLayout,QLabel,QSizePolicy,QWidget,QToolButton

def icon(key,ink='#314b5f',d=20):
    pix=QPixmap(d*3,d*3);pix.fill(Qt.transparent)
    p=QPainter(pix);p.setRenderHint(QPainter.Antialiasing);p.scale(d*3/24,d*3/24)
    p.setPen(QPen(QColor(ink),1.8,Qt.SolidLine,Qt.RoundCap,Qt.RoundJoin))
    def line(*coords):p.drawPolyline(QPolygonF([QPointF(x,y) for x,y in zip(coords[::2],coords[1::2])]))
    if key=='brand':
        p.setPen(Qt.NoPen)
        p.setBrush(QColor('#08786e'))
        p.drawRoundedRect(QRectF(0,0,24,24),5.5,5.5)
        # A lowercase e with a raised x. Use paths so the logo is font independent.
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor('white'),2.15,Qt.SolidLine,Qt.RoundCap,Qt.RoundJoin))
        curve=QPainterPath(QPointF(5,13.2))
        curve.cubicTo(8,13.1,13.3,12.25,12.55,9.6)
        curve.cubicTo(11.95,7.5,8.4,8.0,6.25,10.75)
        curve.cubicTo(3.65,14.1,4.25,18.6,8.35,18.5)
        curve.cubicTo(10.15,18.5,11.65,17.45,12.8,16.0)
        p.drawPath(curve)
        p.setPen(QPen(QColor('#b1f4db'),1.8,Qt.SolidLine,Qt.RoundCap,Qt.RoundJoin))
        line(16.2,5.1,19.6,9.5)
        line(20,5.1,15.8,9.5)
    elif key=='cloud':
        cloud=QPainterPath(QPointF(6.6,18.2))
        cloud.cubicTo(.4,18.2,.2,9.1,6,9.1)
        cloud.cubicTo(7.7,1.8,17.2,2.6,18.3,9.1)
        cloud.cubicTo(24.5,9.8,23.1,18.2,17.3,18.2)
        p.drawPath(cloud)
        line(12,20,12,10.2);line(8.8,13.4,12,10.2,15.2,13.4)
    elif key=='globe':
        p.setPen(QPen(QColor(ink),1.55,Qt.SolidLine,Qt.RoundCap,Qt.RoundJoin))
        p.drawEllipse(QRectF(2.6,2.6,18.8,18.8))
        p.drawEllipse(QRectF(8,2.6,8,18.8))
        line(3,12,21,12)
    elif key=='search':
        p.drawEllipse(QRectF(3,3,13.5,13.5));line(15,15,21,21)
    elif key=='history':
        p.drawArc(QRectF(3,3,18,18),-155*16,300*16);line(2,4,2,10,8,10);line(12,7,12,12,15,14)
    elif key=='export':
        line(4,15,4,20,20,20,20,15);line(12,3,12,15);line(7,10,12,15,17,10)
    elif key=='compile':
        line(19,8,15,8,19,8,19,3);p.drawArc(QRectF(4,4,16,16),38*16,298*16)
    elif key=='outline':
        for y in [6,12,18]:line(4,y,5,y);line(9,y,20,y)
    elif key=='graph':
        line(3,4,3,20,21,20);line(6,15,10,10,14,13,20,5)
    elif key=='cite':
        p.setBrush(QColor(ink));p.setPen(Qt.NoPen)
        for x in [4,13]:
            p.drawRoundedRect(QRectF(x,6,7,7),1.5,1.5)
            p.drawPolygon(QPolygonF([QPointF(x+7,10),QPointF(x+6,16),QPointF(x+1,19),QPointF(x+4,12)]))
    elif key=='prev':line(14,5,7,12,14,19)
    elif key=='next':line(10,5,17,12,10,19)
    elif key=='minus':line(5,12,19,12)
    elif key=='plus':line(5,12,19,12);line(12,5,12,19)
    elif key=='pdf':
        line(5,3,14,3,19,8,19,21,5,21,5,3);line(14,3,14,8,19,8);line(9,12,15,12);line(9,16,14,16)
    elif key=='folder':
        line(3,6,9,6,12,9,21,9,21,19,3,19,3,6);line(3,11,21,11)
    elif key=='help':
        p.drawEllipse(QRectF(3,3,18,18));line(12,11,12,16);line(12,7.5,12,7.7)
    elif key=='check':line(4,12,10,18,20,6)
    elif key=='cross':line(6,6,18,18);line(18,6,6,18)
    p.end();pix.setDevicePixelRatio(3)
    return QIcon(pix)

def button(text,fn=None,sym=None,role='plain',tip='',parent=None):
    b=QPushButton(text,parent)
    b.setObjectName(role)
    b.setAutoDefault(False)
    b.setCursor(Qt.PointingHandCursor)
    b.setFocusPolicy(Qt.NoFocus)
    if sym:
        b.setIcon(icon(sym,'white' if role=='primary' else '#354d60'))
        b.setIconSize(QSize(17,17))
    if fn:b.clicked.connect(fn)
    if tip:b.setToolTip(tip)
    if not text:b.setFixedWidth(31);b.setAccessibleName(tip)
    return b
def row(role,margin=14,gap=6,height=None):
    w=QFrame();w.setObjectName(role)
    h=QHBoxLayout(w);h.setContentsMargins(margin,0,margin,0);h.setSpacing(gap)
    if height:w.setFixedHeight(height)
    return w,h
def vbox(parent):
    lay=QVBoxLayout(parent);lay.setContentsMargins(0,0,0,0);lay.setSpacing(0)
    return lay
class FittingLabel(QLabel):
    """Give narrow status bars a readable fallback and expose the full text."""
    def __init__(self,text,role,hide_when_short=False):
        super().__init__()
        self.setTextFormat(Qt.PlainText)
        self.setObjectName(role)
        self.fullText=''
        self.hideWhenShort=hide_when_short
        self.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred)
        self.setText(text)

    def setText(self,value):
        self.fullText=value
        self.setAccessibleName(value)
        self.fitText()

    def fitText(self):
        width=max(self.contentsRect().width()-2,0)
        fm=self.fontMetrics()
        text=self.fullText
        if fm.horizontalAdvance(text)>width:
            text='' if self.hideWhenShort else fm.elidedText(text,Qt.ElideRight,width)
        if self.text()!=text:super().setText(text)
        self.setToolTip(self.fullText)

    def resizeEvent(self,event):
        super().resizeEvent(event)
        self.fitText()

    def changeEvent(self,event):
        super().changeEvent(event)
        if event.type() in (QEvent.FontChange,QEvent.StyleChange) and hasattr(self,'fullText'):
            self.fitText()


def lab(text,role='label'):
    t=QLabel(text);t.setTextFormat(Qt.PlainText);t.setObjectName(role);return t
def separator():
    w=QFrame();w.setFixedSize(1,19);w.setStyleSheet('background:#dce3e9;');return w

STYLE="""
QMainWindow,QDialog { background:#fff; color:#203344; }
QLabel,QCheckBox,QSpinBox,QComboBox,QLineEdit,QPushButton,QToolButton,QMenu,QListWidget,QToolTip {
    font-family:"Segoe UI","Malgun Gothic"; font-size:13px; color:#21374b; }
QLabel {background:transparent;border:0;}
QFrame#top,QFrame#strip,QFrame#findbar {background:#fff; border:none; border-bottom:1px solid #d9e1e6;}
QFrame#foot {background:#f9fbfc; border-top:1px solid #d9e1e6;}
QFrame#error {background:#fff5ec;border-bottom:1px solid #f1d3bd;}
QLabel#err {color:#96390f;}
QLabel#brand {font-size:17px; font-weight:650; color:#112f42;}
QLabel#path {color:#66798a;font-size:13px;}
QLabel#subtle {color:#65788b; font-size:12px;}
QLabel#strong {color:#243b50; font-size:14px; font-weight:600;}
QLabel#tip {color:#405d73;font-size:12px;}
QLabel#status {font-weight:600; font-size:12px; color:#0d7268;}
QLabel#counter {font-size:13px;color:#526a7a;}
QLabel#section {color:#163246; font-family:"Segoe UI";font-size:21px;font-weight:650;}
QLabel#sectionNo {color:#137871; font-size:17px;font-weight:650;padding-top:2px;}
QLabel#metaTag {color:#648092;font-size:12px;font-weight:600;padding-top:2px;}
QLabel#eyebrow {color:#127167;font-size:13px;font-weight:600;}
QLabel#bullet {color:#09776d; font-size:15px; font-weight:650; padding-top:1px;}
QLabel#sourceTag {font-size:13px; color:#175e63; font-weight:600;}
QLabel#sourceLink {font-size:12px;color:#53718a;}
QLabel#rawText {font-size:13px;color:#41576e;}
QPushButton, QToolButton {padding:6px 9px; background:transparent; border:1px solid transparent;
     border-radius:6px; font-weight:500; min-height:17px;}
QPushButton:hover,QToolButton:hover {background:#edf2f5;color:#0c5360;}
QPushButton:pressed,QToolButton:pressed {background:#dfeaec;}
QPushButton#languageButton {padding:4px 8px;color:#294c60;font-size:12px;min-height:16px;}
QPushButton#languageButton:focus {border:1px solid #128477;}
QPushButton#outline {border:1px solid #d5dfe5;background:#fff;padding:6px 12px;}
QPushButton#outline:hover{background:#f3f7fa;}
QPushButton#primary {border-color:#087568;background:#087568;color:white; font-weight:600;padding:7px 14px;}
QPushButton#primary:hover{background:#05625c;}
QPushButton#primary:pressed{background:#004e4b;}
QPushButton:disabled,QPushButton#primary:disabled {color:#98a5b0; background:#eef1f4; border-color:transparent;}
QPushButton#switch{min-height:18px;padding:4px 12px;color:#597083;background:transparent;border-radius:5px;font-weight:600;}
QPushButton#switch:hover{color:#076859;background:#e8eff3;}
QPushButton#switch:checked {background:white;border:1px solid #d4dee4;color:#006f67;}
QFrame#tabs {background:#edf2f5;border-radius:7px;}
QPushButton#inline {color:#36586b;padding:3px 7px;font-size:12px;min-height:15px;}
QPushButton#fragment {background:#f5f8fa; border:1px solid #e0e8ed; border-radius:6px; padding:0;}
QPushButton#fragment:hover {background:#e7f4f3;border-color:#8ebdb8;}
QPushButton::menu-indicator {image:none;width:0;}
QToolTip {background:#1f394d;color:#fff;border:0;padding:6px;}
QSplitter::handle {background:#d5dfe5;}
QSplitter::handle:hover {background:#409e96;}
QTextEdit,QPlainTextEdit,QLineEdit,QListWidget,QComboBox,QSpinBox {selection-background-color:#b2e2da;selection-color:#0a3642;}
QTextEdit,QPlainTextEdit {background:#fff;border:0;color:#213446;}
QTextEdit {background:transparent;}
QTextEdit#fieldtitle,QTextEdit#fieldheading,QTextEdit#fieldsubhead {color:#132f41;}
QTextEdit#fieldmeta {color:#3e5569;}
QTextEdit#fieldcaption {color:#334f63;}
QWidget#paper,QScrollArea#visual {background:white;}
QFrame#proseRow {border-radius:5px;background:#fff;border-left:3px solid transparent;}
QFrame#proseRow:hover {background:#f7fafa;}
QFrame#proseRow[editing="true"]{background:#f1f9f8;border-left:3px solid #17988a;}
QFrame#proseRow[editing="true"]:hover{background:#f1f9f8;}
QSpinBox QLineEdit {border:none;background:transparent;padding:0;min-height:14px;}
QLineEdit,QSpinBox,QComboBox {background:#fff;border:1px solid #d5dfe5;padding:4px 7px;
    border-radius:5px; min-height:20px;}
QLineEdit:focus,QSpinBox:focus,QComboBox:focus {border-color:#128879;}
QComboBox::drop-down{border:0;width:19px;}
QDoubleSpinBox {border-radius:5px;background:white;border:1px solid #cfdae1;padding:3px 5px;color:#234059;}
QDoubleSpinBox QLineEdit,QSpinBox QLineEdit {background:transparent;padding:0;border:0;min-height:12px;}
QPushButton#mode {border-radius:5px;padding:5px 8px;font-weight:600;color:#506679;}
QPushButton#mode:checked {color:#006e62;background:#e2f3ef;border:1px solid #c0e3dc;}
QListWidget#catalog::item {padding:0;border:0;}
QPlainTextEdit#script {color:#183549;background:white;border:0;padding:7px;}
QListWidget {background:#fff;border:1px solid #dce4ea;border-radius:6px;outline:0;}
QListWidget::item {padding:8px 7px;border-bottom:1px solid #eef1f4;}
QListWidget::item:selected {background:#e5f5f2;color:#155e5b;}
QListWidget::item:hover:!selected {background:#f3f7f9;}
QMenu {background:white;border:1px solid #d5dfe5;padding:5px;}
QMenu::item {padding:8px 20px 8px 10px;}
QMenu::item:selected {color:#095d57;background:#e5f5f2;}
QMenu::separator {height:1px;background:#e0e9ed;margin:4px;}
QScrollBar:vertical{background:#f4f6f8;width:12px;margin:0;}
QScrollBar:horizontal{background:#f4f6f8;height:12px;margin:0;}
QScrollBar::handle {border-radius:4px;background:#bcc9d2;min-height:34px;min-width:34px;margin:2px;}
QScrollBar::handle:hover {background:#8ca1b2;}
QScrollBar::add-line,QScrollBar::sub-line{height:0;width:0;}
QScrollBar::add-page,QScrollBar::sub-page{background:transparent;}
QCheckBox {spacing:5px;color:#476075;}
QCheckBox::indicator {width:14px;height:14px;}
"""

from pathlib import Path
STYLE+="""
QComboBox {padding-right:22px;}
QComboBox::down-arrow {image:url("ASSET/down.png");width:11px;height:11px;}
QComboBox::drop-down:hover {background:#e5f3f1;border-radius:4px;}
QSpinBox,QDoubleSpinBox {padding-right:18px;}
QSpinBox::up-button,QDoubleSpinBox::up-button,QSpinBox::down-button,QDoubleSpinBox::down-button {
    width:18px;subcontrol-origin:border;border:0;border-left:1px solid #d7e3e7;
}
QSpinBox::up-button,QDoubleSpinBox::up-button {subcontrol-position:top right;}
QSpinBox::down-button,QDoubleSpinBox::down-button {subcontrol-position:bottom right;}
QSpinBox::up-button:hover,QDoubleSpinBox::up-button:hover,QSpinBox::down-button:hover,QDoubleSpinBox::down-button:hover {background:#e2f3ef;}
QSpinBox::up-arrow,QDoubleSpinBox::up-arrow {image:url("ASSET/up.png");width:9px;height:9px;}
QSpinBox::down-arrow,QDoubleSpinBox::down-arrow {image:url("ASSET/down.png");width:9px;height:9px;}
QComboBox QAbstractItemView {background:white;color:#23445b;selection-background-color:#d9f0eb; selection-color:#006959;outline:0;}
QPlainTextEdit#script {padding:0;border:0;}
""".replace("ASSET",(ROOT/'editor').as_posix())

if MAC:
    STYLE=STYLE.replace('Segoe UI','Helvetica Neue').replace('Malgun Gothic','Apple SD Gothic Neo')

STYLE += '''
QTabWidget::pane {border:1px solid #dce5ea; background:white; top:-1px;}
QTabBar::tab {background:#eef3f6;border:1px solid #dce5ea;padding:8px 16px;color:#486273;}
QTabBar::tab:selected {background:white;color:#08766c;border-bottom:1px solid white;font-weight:600;}
QTableWidget,QTreeWidget {background:#fff;alternate-background-color:#f6f9fb; border:1px solid #d9e2e7;
    border-radius:5px;color:#19384b;selection-background-color:#d9f1ee;selection-color:#0e574f;}
QTableWidget::item,QTreeWidget::item {padding:3px 5px;}
QHeaderView::section {background:#eef4f6;color:#365166;border:0;border-bottom:1px solid #d8e2e7;
    padding:7px 6px;font-size:12px;font-weight:600;}
QTreeWidget#nav {border:0px;border-right:1px solid #d4e0e5;border-radius:0;background:#f7fafb;font-size:12px;}
QTreeWidget#nav::item {min-height:25px;}
QGroupBox {border:1px solid #d8e2e7;border-radius:6px;margin-top:10px;padding-top:13px;color:#174154;}
QGroupBox::title {subcontrol-origin:margin;left:12px;padding:0 5px;}
QLabel#warning {color:#995116;font-size:12px;font-weight:600;}
'''
