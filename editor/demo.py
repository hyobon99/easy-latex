"""Create a disposable example of a measurement update. No user data or scripts are read."""
from __future__ import annotations
from i18n import tr
import csv
from pathlib import Path
import tempfile

from home import new_project
from metrics import compute,save_metrics
from provenance import remember_figure
from workspace import Project,atomic


SOURCE = r"""\documentclass[11pt,a4paper]{article}
\usepackage[margin=21mm]{geometry}
\usepackage{graphicx,amsmath,booktabs,kotex}
\usepackage{hyperref}
\begin{document}
\title{Amplitude of a synthetic sinusoid}
\author{easy latex tutorial}
\date{}
\maketitle

\begin{abstract}
The peak displacement is \RSvalue{Peak}~mm. This example uses simulated data only.
\end{abstract}

\section{Sampling}
We sampled one cycle at \RSvalue{Samples} equally spaced points, including both endpoints.
The displacement is $x(t)=A\sin(2\pi t)$, with time in seconds.

\begin{figure}[htbp]
\centering
\includegraphics[width=.73\linewidth]{Fig1.pdf}
\caption{Displacement over one cycle of a synthetic signal.}
\label{fig:cycle}
\end{figure}

\section{Results}
Figure~\ref{fig:cycle} shows the time series. Table~\ref{tab:results} reports the peak and the root mean square over all samples.
\begin{table}[htbp]
\centering
\caption{Displacement statistics for the sampled signal.}
\label{tab:results}
\begin{tabular}{lr}
\toprule
Quantity & Value \\
\midrule
Peak (mm) & \RSvalue{Peak} \\
Root mean square (mm) & \RSvalue{Rms} \\
\bottomrule
\end{tabular}
\end{table}
\end{document}
"""

INSTRUCTIONS="""# easy latex tutorial

This copy intentionally starts with an updated data file. The manuscript and
figure still show the first amplitude, 1.00 mm. The new signal peaks at 0.80 mm.
There are no experimental measurements.

1. Open the data review panel and inspect the changes in example.csv.
2. Preview Fig1 with Python. Apply the new figure after checking the line.
3. Review the linked numbers. Approve Peak to update the abstract and table
   together. You can then approve the RMS and confirm the unchanged sample count.
4. Inspect the refreshed PDF. Save a named project version or restore one to a copy.

The data, scripts and manuscript in this folder are editable. Running the
example again creates a separate copy and does not overwrite this one.
"""


def create_demo(target):
    target=Path(target).resolve()
    if target.exists():
        raise ValueError(tr('Choose a new folder name for the tutorial.'))
    with tempfile.TemporaryDirectory(dir=target.parent,prefix='.rs-tutorial-') as tmp:
        pr=Project(new_project(Path(tmp)/'project'))
        data=pr.base/'plots/data/example.csv'
        records={}
        for key,op,digits,column in [('Peak','absmax',2,'signal'),('Rms','rms',3,'signal'),('Samples','count',0,'time')]:
            rule={'file':'example.csv','column':column,'op':op,'digits':digits}
            records[key]=rule|compute(pr,rule)
        save_metrics(pr,records,SOURCE)
        remember_figure(pr,'Fig1','manual')
        # Save the first version before simulating an external data update.
        atomic(pr.base/'README.md',INSTRUCTIONS.encode('utf8'))
        from revisions import snapshot
        snapshot(pr,'1.00 mm')
        with data.open(encoding='utf-8-sig',newline='') as stream:
            samples=list(csv.DictReader(stream))
        changed='time,signal\n'+''.join(f"{s['time']},{float(s['signal'])*.8:.14g}\n" for s in samples)
        atomic(data,changed.encode('utf8'))
        pr.base.rename(target)
    return target
