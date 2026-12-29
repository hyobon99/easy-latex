%% Synthetic sinusoid
% Editable script for easy latex. Original measurements are kept in data.
% Running this file directly exports to plots/inbox without changing the paper.
base = fileparts(mfilename('fullpath'));
data = getenv('RS_FIG_DATA');
out = getenv('RS_FIG_OUTPUT');
if isempty(data), data = fullfile(base,'..','data'); end
if isempty(out), out = fullfile(base,'..','inbox'); end
if ~isfolder(out), mkdir(out); end
T = readtable(fullfile(data,'example.csv'));
f1 = figure('Position',[60 60 800 380]);
plot(T.time,T.signal,'-','LineWidth',1.6)
xlim([0 1])
ylim([-1.2 1.5])
xlabel('Time (s)')
ylabel('Displacement (mm)')
legend('Signal','Location','northwest')
grid on

%% Appearance and export
fig = f1;
style = struct('font',12,'scale',1,'grid','keep','legend','keep');
styleFile = getenv('RS_FIG_STYLE');
if isempty(styleFile), styleFile = fullfile(base,'..','settings','Fig1.json'); end
if isfile(styleFile), style = jsondecode(fileread(styleFile)); end
fontsize(fig,style.font,'points')
for ax = reshape(findall(fig,'Type','axes'),1,[])
    if ~strcmp(style.grid,'keep') && strcmp(ax.Visible,'on')
        grid(ax,style.grid)
    end
    if style.scale ~= 1
        for ln = reshape(findall(ax,'Type','line'),1,[])
            ln.LineWidth = max(0.1,ln.LineWidth * style.scale);
        end
    end
end
if ~strcmp(style.legend,'keep')
    for lg = reshape(findall(fig,'Type','Legend'),1,[])
        lg.Location = style.legend;
    end
end
drawnow
savefig(fig,fullfile(out,'Fig1.fig'))
exportgraphics(fig,fullfile(out,'Fig1.pdf'),'ContentType','vector','BackgroundColor','white')

