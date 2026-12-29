function rs_open(folder,name)
% Open a working copy. The easy latex menu sends a preview to the project.
inbox = fullfile(folder,'inbox');
if ~isfolder(inbox), mkdir(inbox); end
src = fullfile(folder,'MATLAB',[name '.fig']);
copyfile(src,fullfile(inbox,[name '_working.fig']),'f')
fig = openfig(fullfile(inbox,[name '_working.fig']),'new','visible');
fig.Name = ['easy latex  -  ' name];
fig.NumberTitle = 'off';
m = uimenu(fig,'Text','easy latex','Tag','RStransfer');
uimenu(m,'Text','Send preview to easy latex','MenuSelectedFcn',@(~,~)publish(fig,folder,name));
disp('Edit the plot, then choose easy latex > Send preview to easy latex.')
end
function publish(fig,folder,name)
inbox = fullfile(folder,'inbox');
pdf = fullfile(inbox,[name '.pdf']);
fpath = fullfile(inbox,[name '.fig']);
out = tempname(inbox);
copy = copyobj(fig,groot);
copy.Visible='off';
cleanup=onCleanup(@()close(copy));
delete(findall(copy,'Tag','RStransfer'))
savefig(copy,[out '.fig'])
exportgraphics(fig,[out '.pdf'],'ContentType','vector','BackgroundColor','white')
movefile([out '.fig'],fpath,'f')
movefile([out '.pdf'],pdf,'f')
disp(['Preview sent: ' name])
end
