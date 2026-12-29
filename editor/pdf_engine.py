"""PDFium adapter shared by the preview, figure designer and reference tools.

Keep PDFium on the GUI thread (or inside a dedicated CLI process). Returned
QImages own a copy of their pixels and do not keep page handles alive.
"""
from __future__ import annotations
from i18n import tr
from dataclasses import dataclass
import math
import re
from pathlib import Path

import pypdfium2 as pdf
from pypdfium2 import raw
from PySide6.QtGui import QImage

VERSION = str(pdf.version.PYPDFIUM_INFO)


@dataclass(frozen=True)
class Size:
    width: float
    height: float


class Document:
    def __init__(self, data):
        if isinstance(data, Path):
            data = str(data)
        self.handle = pdf.PdfDocument(data)
        self.needs_pass = False
        self._length = len(self.handle)

    def __len__(self):
        return self._length

    def __getitem__(self, index):
        if index < 0:
            index += len(self)
        if not 0 <= index < len(self):
            raise IndexError(index)
        return Page(self, index)

    def close(self):
        if self.handle is not None:
            self.handle.close()
            self.handle = None

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()


class Page:
    def __init__(self, doc, index):
        self.doc = doc
        self.index = index
        w, h = doc.handle.get_page_size(index)
        if not all(math.isfinite(x) and x > 0 for x in (w, h)):
            raise ValueError(tr('Invalid PDF page size.'))
        self.rect = Size(w, h)

    def image(self, scale):
        scale = min(scale, 6400 / max(self.rect.width, self.rect.height),
                    math.sqrt(16_000_000 / (self.rect.width * self.rect.height)))
        page = self.doc.handle[self.index]
        try:
            bmp = page.render(scale=scale, rev_byteorder=True, force_bitmap_format=raw.FPDFBitmap_BGR)
            try:
                return QImage(bytes(bmp.buffer), bmp.width, bmp.height, bmp.stride,
                              QImage.Format_RGB888).copy()
            finally:
                bmp.close()
        finally:
            page.close()

    def inspect(self):
        """Page-level vector content, text point sizes and placed image resolution."""
        page = self.doc.handle[self.index]
        sizes, dpis, vectors, text_count = [], [], 0, 0
        try:
            for item in page.get_objects(max_depth=8):
                if item.type == raw.FPDF_PAGEOBJ_PATH:
                    vectors += 1
                elif item.type == raw.FPDF_PAGEOBJ_TEXT:
                    text_count += 1
                    try:
                        size = item.get_font_size()
                        if size > 0:
                            sizes.append(size)
                    except (AttributeError, ValueError, pdf.PdfiumError):
                        pass
                elif item.type == raw.FPDF_PAGEOBJ_IMAGE:
                    try:
                        w, h = item.get_px_size()
                        x0, y0, x1, y1 = item.get_bounds()
                        if x1>x0 and y1>y0:
                            dpis.append(min(72*w/(x1-x0), 72*h/(y1-y0)))
                    except (ValueError, pdf.PdfiumError):
                        pass
            return dict(vectors=vectors, text_objects=text_count, images=len(dpis),
                        dpi=round(min(dpis)) if dpis else None,
                        font=round(min(sizes), 2) if sizes else None,
                        width_mm=round(self.rect.width*25.4/72,2))
        finally:
            page.close()

    def has_content(self):
        page = self.doc.handle[self.index]
        try:
            return raw.FPDFPage_CountObjects(page) > 0
        finally:
            page.close()

    def _runs(self, words):
        page = self.doc.handle[self.index]
        try:
            text = page.get_textpage()
            try:
                result = []
                token, boxes = [], []
                def flush():
                    value = ''.join(token).strip()
                    if value and boxes:
                        left,top,right,bottom = zip(*boxes)
                        result.append((min(left), min(top), max(right), max(bottom), value))
                    boxes.clear()
                    token.clear()
                for i in range(min(text.count_chars(), 300000)):
                    point = int(raw.FPDFText_GetUnicode(text, i))
                    if not 0 < point <= 0x10ffff or 0xd800 <= point <= 0xdfff:
                        continue
                    char = chr(point)
                    if char in '\n\r' or (words and char.isspace()):
                        flush()
                        continue
                    if char.isspace():
                        token.append(' ')
                        continue
                    try:
                        left, low, right, high = text.get_charbox(i)
                    except pdf.PdfiumError:
                        continue
                    x, y = left, self.rect.height-high
                    if boxes and not words:
                        last = boxes[-1]
                        gap = max(0, x-last[2], last[0]-right, y-last[3],
                                  last[1]-(self.rect.height-low))
                        if gap > 16:
                            flush()
                    boxes.append((x,y,right,self.rect.height-low))
                    token.append(char)
                flush()
                if words:
                    result.sort(key=lambda b:(round(b[1]/4), b[0]))
                return result
            finally:
                text.close()
        finally:
            page.close()

    def lines(self):
        return self._runs(False)

    def get_text(self, mode='text', sort=False):
        if mode == 'words':
            return self._runs(True)
        page = self.doc.handle[self.index]
        try:
            text = page.get_textpage()
            try:
                return text.get_text_bounded().replace('\r\n','\n')
            finally:
                text.close()
        finally:
            page.close()
