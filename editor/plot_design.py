"""Matplotlib styling and coordinate capture in the one-use plot subprocess."""
from __future__ import annotations
from i18n import tr
from contextlib import contextmanager
import json
import math
import os
from pathlib import Path

LOCATIONS={'northwest':'upper left','northeast':'upper right','southwest':'lower left',
           'southeast':'lower right','best':'best'}
LINE_STYLES=['-','--','-.',':']
MARKERS=['o','s','^','d','v','+','x','*','.']


def limits(value):
    if not isinstance(value,list) or len(value)!=2:
        return None
    a,b=map(float,value)
    if a==b or not all(map(math.isfinite,(a,b))):
        raise ValueError(tr('Use two distinct values for the axis limits.'))
    return [a,b]


def _style_axis(fig, ax, panel, style, design):
    from matplotlib.ticker import MultipleLocator
    from matplotlib.text import Text
    font=float(style.get('font',12))
    for key,fn in [('title',ax.set_title),('xlabel',ax.set_xlabel),('ylabel',ax.set_ylabel)]:
        if key in panel:
            fn(str(panel[key]))
    for axis_name,axis in (('x',ax.xaxis),('y',ax.yaxis)):
        bounds=limits(panel.get(axis_name+'lim'))
        if bounds:
            getattr(ax,'set_'+axis_name+'lim')(bounds)
        step=panel.get(axis_name+'step')
        if step:
            step=float(step)
            lower,upper=axis.get_view_interval()
            if step<=0 or abs(upper-lower)/step>250 or not math.isfinite(step):
                raise ValueError(tr('Limit ticks to 250 per axis.'))
            axis.set_major_locator(MultipleLocator(step))
        numeric=panel.get(axis_name+'format')
        if numeric in ('sci','plain') and axis.get_scale()=='linear':
            ax.ticklabel_format(axis=axis_name,style=numeric,scilimits=(0,0),useOffset=False)
    if style.get('grid') in ('on','off'):
        ax.grid(style['grid']=='on')
    if design.get('pointFont'):
        for obj in ax.findobj(Text):
            obj.set_fontsize(font)
    for index,line in enumerate(ax.lines):
        cfg=panel.get('lines',{}).get('s'+str(index+1),{})
        if cfg.get('color'):
            line.set_color(cfg['color'])
        if cfg.get('style'):
            line.set_linestyle(cfg['style'])
        if 'marker' in cfg:
            line.set_marker(cfg['marker'] or 'None')
        if 'width' in cfg:
            line.set_linewidth(max(.1,min(12,float(cfg['width']))))
        if 'label' in cfg:
            line.set_label(cfg['label'])
        if design.get('mono'):
            line.set_color('#202020')
            line.set_linestyle(LINE_STYLES[index%4])
            if len(ax.lines)>4:
                line.set_marker(MARKERS[index%len(MARKERS)])
                line.set_markevery(max(1,len(line.get_xdata())//12))
    legend=ax.get_legend()
    handles,labels=ax.get_legend_handles_labels()
    if legend and not handles and len(ax.lines)==len(legend.texts):
        handles=list(ax.lines)
        labels=[v.get_text() for v in legend.texts]
    if panel.get('hideLegend') and legend:
        legend.remove()
        return
    place=style.get('legend','keep')
    position=panel.get('legendPos')
    order=panel.get('order',[])
    if handles and (legend or place in LOCATIONS or position or order):
        if not order or sorted(order)!=list(range(1,len(labels)+1)):
            order=list(range(1,len(labels)+1))
        loc=LOCATIONS.get(place, getattr(legend,'_loc','best'))
        if isinstance(loc,list):
            loc=tuple(loc)
        opts={'loc':loc,'ncols':int(panel.get('columns',getattr(legend,'_ncols',1))),
              'fontsize':font if design.get('pointFont') else (legend.texts[0].get_fontsize() if legend and legend.texts else max(7,font-1)),
              'frameon':legend.get_frame_on() if legend else True}
        if position:
            opts.update(loc='upper left',bbox_to_anchor=(float(position[0]),1-float(position[1])),
                        bbox_transform=fig.transFigure,borderaxespad=0)
        if order or position or any(key in panel for key in ('lines','columns')):
            ax.legend([handles[n-1] for n in order],[labels[n-1] for n in order],**opts)


def apply(fig,style):
    design=style.get('design',{})
    axes=list(fig.axes)
    width=design.get('width')
    height=design.get('height')
    if width or height:
        a,b=fig.get_size_inches()
        w=max(30,min(480,float(width or 25.4*a)))
        h=float(height) if height else w*b/a
        fig.set_size_inches(w/25.4,max(18,min(650,h))/25.4,forward=False)
    layout=design.get('layout','keep')
    if layout in ('stack','side') and len(axes)>1:
        rows,cols=(len(axes),1) if layout=='stack' else (1,len(axes))
        grid=fig.add_gridspec(rows,cols)
        for i,ax in enumerate(axes):
            ax.set_subplotspec(grid[i])
        fig.set_layout_engine('constrained')
    for i,ax in enumerate(axes):
        panel=design.get('panels',{}).get('a'+str(i+1),{})
        _style_axis(fig,ax,panel,style,design)
        if design.get('letters') and i<26:
            ax.text(.01,.98,'('+chr(97+i)+')',transform=ax.transAxes,ha='left',va='top',
                    fontsize=float(style.get('font',10)),fontweight='bold',zorder=30)
    fig.canvas.draw()


def describe(fig, kwargs):
    """Normalized paper coordinates with top-left origin, plus plotted data."""
    import numpy as np
    from matplotlib.colors import to_hex
    fig.canvas.draw()
    canvas=fig.canvas.get_renderer()
    bounds=fig.bbox
    if kwargs.get('bbox_inches')=='tight':
        pad=kwargs.get('pad_inches',.1)
        if isinstance(pad,(float,int)):
            bounds=fig.get_tightbbox(canvas).padded(pad).transformed(fig.dpi_scale_trans)
    w,h=bounds.width,bounds.height
    def box(extent):
        return [round((extent.x0-bounds.x0)/w,6),round((bounds.y1-extent.y1)/h,6),
                round(extent.width/w,6),round(extent.height/h,6)]
    output=[]
    for i,ax in enumerate(fig.axes[:64]):
        legend=ax.get_legend()
        rec=dict(title=ax.get_title(),xlabel=ax.get_xlabel(),ylabel=ax.get_ylabel(),
                 xlim=list(map(float,ax.get_xlim())),ylim=list(map(float,ax.get_ylim())),
                 box=box(ax.get_window_extent()),lines=[],
                 legend=box(legend.get_window_extent(canvas)) if legend else None,
                 labels=[s.get_text() for s in legend.texts] if legend else [])
        for j,line in enumerate(ax.lines[:120]):
            pts=np.asarray(line.get_xydata(),dtype=float)
            step=max(1,math.ceil(len(pts)/max(300,min(12000,60000//max(1,len(ax.lines))))))
            ids=np.arange(0,len(pts),step)
            pos=line.get_transform().transform(pts[ids])
            samples=[]
            for idx,xy in zip(ids,pos):
                x,y=(xy[0]-bounds.x0)/w,(bounds.y1-xy[1])/h
                if not (0<=x<=1 and 0<=y<=1 and np.isfinite(pts[idx]).all()):
                    continue
                samples.append([round(float(x),6),round(float(y),6),int(idx),float(pts[idx,0]),float(pts[idx,1])])
            label=str(line.get_label())
            if label.startswith('_'):
                label=rec['labels'][j] if j<len(rec['labels']) else ''
            rec['lines'].append(dict(label=label,points=samples,color=to_hex(line.get_color()),
                                    width=float(line.get_linewidth()),style=str(line.get_linestyle()),
                                    marker=str(line.get_marker()),count=len(pts),stride=step))
        output.append(rec)
    return {'engine':'Python','axes':output,'width':round(w/fig.dpi*25.4,2),
            'height':round(h/fig.dpi*25.4,2)}


@contextmanager
def capture(work):
    import matplotlib.figure as figure
    original=figure.Figure.savefig
    options=json.loads((work/'style.json').read_text('utf8'))
    def save(fig,filename,*args,**kwargs):
        intended=isinstance(filename,(str,os.PathLike)) and Path(filename).suffix.lower()=='.pdf' and Path(filename).resolve().parent==work
        if not intended:
            return original(fig,filename,*args,**kwargs)
        if options.get('design'):
            apply(fig,options)
            resolution=options['design'].get('dpi')
            if resolution in (150,300,600):kwargs['dpi']=resolution
        result=original(fig,filename,*args,**kwargs)
        try:
            metadata=describe(fig,kwargs)
            target=work/(Path(filename).stem+'.map.json')
            target.write_text(json.dumps(metadata,ensure_ascii=False,allow_nan=False),'utf-8')
        except Exception as exc:
            print('Point mapping unavailable',exc)
        return result
    figure.Figure.savefig=save
    try:
        yield
    finally:
        figure.Figure.savefig=original
