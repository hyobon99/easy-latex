from pathlib import Path
import json, os
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

root=Path(__file__).resolve().parent.parent
data=Path(os.environ.get("RS_FIG_DATA",root/"data"))
out=Path(os.environ.get("RS_FIG_OUTPUT",root/"inbox"))
out.mkdir(exist_ok=True,parents=True)
settings=Path(os.environ.get("RS_FIG_STYLE",root/"settings"/"Fig1.json"))
opts=json.loads(settings.read_text('utf8')) if settings.exists() else {}
plt.rcParams.update({"font.size":opts.get("font",12),"pdf.fonttype":42})
x,y=np.loadtxt(data/"example.csv",delimiter=",",skiprows=1).T
fig=plt.figure(figsize=(8,3.8),layout="constrained")
ax=fig.subplots()
ax.plot(x,y,label="Signal",color=(0.000,0.447,0.741),lw=1.6*opts.get("scale",1))
ax.set(xlim=(0,1),ylim=(-1.2,1.5),xlabel="Time (s)",ylabel="Displacement (mm)")
places={"northwest":"upper left","northeast":"upper right","southwest":"lower left","southeast":"lower right","best":"best"}
ax.legend(loc=places.get(opts.get("legend"),"upper left"))
if opts.get("grid")=="off":
    ax.grid(False)
else:
    ax.grid(True,alpha=.3)
fig.savefig(out/"Fig1.pdf")
