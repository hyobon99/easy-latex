function rs_designer(key)
% Apply optional per-series overrides to the working figure only.
out = getenv('RS_FIG_OUTPUT');
s = jsondecode(fileread(getenv('RS_FIG_STYLE')));
fpath = fullfile(out,[key '.fig']);
f = get(groot,'CurrentFigure');
if isempty(f) && isfile(fpath), f = openfig(fpath,'new','invisible'); end
if isempty(f), return; end
d = opt(s,'design',struct());
use = ~isempty(fieldnames(d));
if use && (opt(d,'width',0)>0 || opt(d,'height',0)>0)
    set(f,'Units','centimeters');
    p = get(f,'Position');
    w = opt(d,'width',10*p(3))/10;
    h = opt(d,'height',0)/10;
    if h<=0, h=w*p(4)/p(3); end
    p(3:4)=[w,h]; set(f,'Position',p);
end
aa=flipud(findall(f,'Type','axes'));
aa=aa(:);
layout = opt(d,'layout','keep');
if use && numel(aa)>1 && ~strcmp(layout,'keep')
    gg=findall(f,'Type','tiledlayout');
    if ~isempty(gg)
        if strcmp(layout,'side'), gs=[1 numel(aa)]; else, gs=[numel(aa) 1]; end
        if ~isequal(gg(1).GridSize,gs)
            % A new layout retains original axes in a temporary figure.
            old=f;
            f=figure('Visible','off','Units',old.Units,'Position',old.Position,'Color',old.Color);
            g=tiledlayout(f,gs(1),gs(2),'TileSpacing','compact','Padding','compact');
            for k=1:numel(aa)
                ax=aa(k);
                lg=ax.Legend;
                ax.Parent=g;
                ax.Layout.Tile=k;
                if ~isempty(lg) && isvalid(lg), lg.Parent=g; end
            end
        end
    else
        for k=1:numel(aa)
            aa(k).Units='normalized';
            if strcmp(layout,'side')
                aa(k).Position=[(k-1+.18)/numel(aa) .18 .74/numel(aa) .72];
            else
                aa(k).Position=[.15 (numel(aa)-k+.2)/numel(aa) .79 .67/numel(aa)];
            end
        end
    end
end
if use && opt(d,'pointFont',false), fontsize(f,s.font,'points'); end
panels=opt(d,'panels',struct());
for k=1:numel(aa)
    ax=aa(k); c=opt(panels,sprintf('a%d',k),struct());
    if isfield(c,'xlabel'), xlabel(ax,c.xlabel,'Interpreter','none'); end
    if isfield(c,'ylabel'), ylabel(ax,c.ylabel,'Interpreter','none'); end
    if isfield(c,'title'), title(ax,c.title,'Interpreter','none'); end
    if isfield(c,'xlim'), xlim(ax,c.xlim(:)'); end
    if isfield(c,'ylim'), ylim(ax,c.ylim(:)'); end
    if isfield(c,'xstep'), xticks(ax,tickvals(xlim(ax),c.xstep)); end
    if isfield(c,'ystep'), yticks(ax,tickvals(ylim(ax),c.ystep)); end
    if strcmp(opt(c,'xformat',''),'plain'), ax.XAxis.Exponent=0; end
    if strcmp(opt(c,'yformat',''),'plain'), ax.YAxis.Exponent=0; end
    if strcmp(opt(c,'xformat',''),'sci'), xtickformat(ax,'%.2e'); end
    if strcmp(opt(c,'yformat',''),'sci'), ytickformat(ax,'%.2e'); end
    if opt(d,'letters',false) && k<27
        text(ax,.01,.98,['(' char(96+k) ')'],'Units','normalized','VerticalAlignment','top','FontWeight','bold');
    end
    lines=flipud(findall(ax,'Type','line'));
    choices=opt(c,'lines',struct());
    styles={'-','--','-.',':'};
    for j=1:numel(lines)
        ln=lines(j); q=opt(choices,sprintf('s%d',j),struct());
        if isfield(q,'color'), ln.Color=q.color; end
        if isfield(q,'style'), ln.LineStyle=q.style; end
        if isfield(q,'width'), ln.LineWidth=q.width; end
        if isfield(q,'label'), ln.DisplayName=q.label; end
        if isfield(q,'marker')
            marker=q.marker;
            if isempty(marker) || strcmpi(marker,'None'), marker='none'; end
            ln.Marker=marker;
        end
        if opt(d,'mono',false)
            ln.Color=[.1 .1 .1];
            ln.LineStyle=styles{mod(j-1,4)+1};
        end
    end
    lg=ax.Legend;
    if opt(c,'hideLegend',false)
        legend(ax,'off');
    elseif ~isempty(lg)
        if isfield(c,'order') && numel(c.order)==numel(lines) && isequal(sort(c.order(:))',(1:numel(lines)))
            lg=legend(ax,lines(c.order));
        end
        if isfield(c,'columns'), lg.NumColumns=c.columns; end
        if isfield(c,'legendPos')
            lg.Units='normalized'; pos=lg.Position;
            pos(1:2)=[c.legendPos(1) 1-c.legendPos(2)-pos(4)];
            lg.Position=pos;
        end
    end
end
drawnow
if use
    f.Units='centimeters'; sz=f.Position(3:4);
    f.PaperUnits='centimeters'; f.PaperSize=sz; f.PaperPosition=[0 0 sz];
    savefig(f,fpath);
    dpi=opt(d,'dpi',0);
    if any(dpi==[150 300 600])
        print(f,fullfile(out,[key '.pdf']),'-dpdf','-painters',sprintf('-r%d',dpi));
    else
        print(f,fullfile(out,[key '.pdf']),'-dpdf','-painters');
    end
end
% Coordinates are normalized to the printed canvas; the origin is top left.
f.Units='pixels'; fp=f.Position;
record=struct('engine','MATLAB','axes',{{}});
for k=1:numel(aa)
    ax=aa(k); pos=getpixelposition(ax,true);
    x0=pos(1)/fp(3); y0=1-(pos(2)+pos(4))/fp(4); w=pos(3)/fp(3); h=pos(4)/fp(4);
    a=struct('box',[x0 y0 w h],'xlim',ax.XLim,'ylim',ax.YLim,'lines',{{}},'legend',[],'labels',{{}});
    a.title=char(join(string(ax.Title.String),' '));
    a.xlabel=char(join(string(ax.XLabel.String),' '));
    a.ylabel=char(join(string(ax.YLabel.String),' '));
    if ~isempty(ax.Legend)
        lg=ax.Legend; lg.Units='normalized'; b=lg.Position;
        a.legend=[b(1),1-b(2)-b(4),b(3),b(4)];
        a.labels=cellstr(string(lg.String));
    end
    lines=flipud(findall(ax,'Type','line'));
    for j=1:min(120,numel(lines))
        ln=lines(j); x=ln.XData(:); y=ln.YData(:);
        if ~isnumeric(x) || ~isnumeric(y) || numel(x)~=numel(y), continue; end
        step=max(1,ceil(numel(x)/max(300,min(12000,60000/max(1,numel(lines))))));
        idx=(1:step:numel(x))'; x=x(idx); y=y(idx);
        xx=unit(x,ax.XLim,ax.XScale,ax.XDir); yy=unit(y,ax.YLim,ax.YScale,ax.YDir);
        pts=[x0+w*xx y0+h*(1-yy) idx-1 x y];
        pts=pts(all(isfinite(pts),2) & xx>=0 & xx<=1 & yy>=0 & yy<=1,:);
        q=struct('label',ln.DisplayName,'color',sprintf('#%02X%02X%02X',round(ln.Color(1:3)*255)),...
          'marker',ln.Marker,'style',ln.LineStyle,'width',ln.LineWidth,'count',numel(ln.XData),'stride',step);
        q.points=num2cell(pts,2);
        a.lines{end+1}=q;
    end
    record.axes{end+1}=a;
end
fid=fopen(fullfile(out,[key '.map.json']),'w','n','UTF-8');
if fid>0, cleaner=onCleanup(@()fclose(fid)); fprintf(fid,'%s',jsonencode(record)); end
end

function v=opt(s,k,default)
if isstruct(s) && isfield(s,k), v=s.(k); else, v=default; end
end

function out=unit(x,lim,scale,direction)
if strcmp(scale,'log')
    x(x<=0)=NaN;
    x=log10(x); lim=log10(lim);
end
out=(x-lim(1))/diff(lim);
if strcmp(direction,'reverse'), out=1-out; end
end

function v=tickvals(bounds,step)
if step<=0 || diff(bounds)/step>250, error('Tick count must be at most 250.'); end
v=ceil(bounds(1)/step)*step:step:bounds(2);
end
