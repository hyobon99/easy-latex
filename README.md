# easy latex

**A desktop LaTeX editor for research manuscripts** · Windows x64 · macOS Apple Silicon and Intel · MIT

Write next to a live PDF, update plots with Python or MATLAB, connect results to data and manage citations with Zotero. The desktop app works with local files and needs no easy latex account.

[English](guide.md) · [日本語](docs/guide-ja.md) · [简体中文](docs/guide-zh-CN.md) · [한국어](docs/guide-ko.md)

![The visual editor with tracked changes beside the clean PDF of a synthetic signal experiment](docs/editor.png)

## Start here

1. On Windows, extract the entire Windows ZIP. Open `easy latex/easy latex.exe` and keep `_internal` beside it. On a Mac, [build the native app](docs/MACOS.md) and open `easy latex.app`.
2. English is the default. Use the globe at the **top right of the start screen** or **bottom right of the editor**. The project menu also offers **Language**. Select English, 日本語, 简体中文 or 한국어. The change is immediate and remembered on this computer.
3. Click **Try tutorial** to work on synthetic data. Use **Open folder** for an existing project, **Import TeX** for a main file or **Open ZIP** for an Overleaf export.

![The easy latex start screen with its four language choices](docs/languages.png)

The interface and help work offline. Switching languages leaves manuscript text, formulas, citation keys, review status and PDF content alone. Other open windows retain their current language. The optional Google translation tool has a separate target language.

## Edit a paper

| Task | How |
| --- | --- |
| Insert a formula | In **Visual**, type `\` to browse 138 commands. Type `\times` and Space for ×. Commands such as `\frac` prompt for arguments. |
| Read a citation | Click to open the item in Zotero. Alt-click on Windows or Option-click on Mac opens an available local PDF in a separate reader. |
| Review text | Turn on **Track changes** with the button, Insert or Ctrl/⌘ + Shift + E. Set a color and reason. Hover to inspect or use **Changes** to accept or reject. |
| Translate a selection | Optional, off by default. **Translate off** lets you enter your Google Cloud Translation Basic key and choose a target. Selected text goes to Google when enabled. Charges may apply. |
| Navigate | Use the outline and PDF double-clicks to find text, figures and references. Switch between Visual and LaTeX with Ctrl/⌘ + E. |

[Math picker](docs/math.png) · [Change review](docs/changes.png)

## Continue a project on another computer

1. Run easy latex 3.1 or later on both computers. Sign in to the same Zotero desktop account and enable **file syncing** on both. Use the same Zotero Storage or WebDAV configuration. [Zotero sync guide](https://www.zotero.org/support/sync)
2. On the first computer, select **My Library** or a personal collection in Zotero. A dedicated collection such as *Manuscripts* keeps project files together. In the editor choose **Zotero → Save to Zotero…**. Check the file list and size, then save. Wait for Zotero to finish syncing.
3. On the other computer, sync Zotero. Choose **Open from Zotero** on the start screen, select a version and click **Open a new copy**. Pick a folder outside Zotero's data directory. To send edits back, save a new version and let Zotero sync again.

![Reviewing a synthetic project's files, destination and ZIP size before saving](docs/zotero.png)

Each changed version adds a full stored ZIP in your personal library. Normal editing and autosave stay local. The optional close reminder helps you remember the last transfer. The app checks the local copy. Verify completion and available space in Zotero. If the ZIP is missing, use **Show in Zotero**, download the attachment there and **Refresh** in easy latex.

**Continue local edits** resumes a matching recent folder. **Show earlier versions** reveals older saves. Separate edits on two computers are kept as different versions. Review them before choosing which copy to continue. [Storage and conflict details](docs/PROJECTS.md)

## Try a reproducible update

The tutorial changes a simulated amplitude from 1.00 to 0.80 mm. Open **Review results**, select Fig1 and run the Python preview. Point 26 shows 0.80 mm at 0.25 s. Apply the figure, then choose **Research tools → Link values in text and tables** and approve `Peak`. The abstract and table update together. RMS stays at 0.704 mm until you approve its new value of 0.563 mm.

![Comparing approved numbers with new calculations](docs/review.png)

Use the figure editor to set dimensions, adjust curves and axes, move legends, inspect points or preview a batch of figures. **Project versions and reviewer responses** lets you restore a named version, including code and data, to a fresh folder.

![Selecting a sample in a plot rendered by the bundled Python runtime](docs/design.png)

## What is included

- The packaged app includes Tectonic, a local TeX cache, a PDF reader, Python, Matplotlib, NumPy and openpyxl. Automatic compilation uses local resources. Download extra TeX packages explicitly when needed.
- MATLAB and Zotero are optional local installations. Configure them in **External apps**. Zotero handles sign-in and synchronization. Citation tools read library data. An explicit project save asks the running Zotero desktop application to add a stored attachment. easy latex never writes directly to the Zotero database.
- Local checks cover terminology, units, references, cross-references and figure quality. An optional assistant can use your own compatible model server after you review the request.
- The submission tool previews files, creates journal-specific working copies and checks for common issues. Inspect anonymous drafts manually. Check the target journal's template and requirements.

## Build from source

Extract the source archive into a dedicated directory. Use standard 64-bit CPython 3.13 or 3.14 with the GIL enabled. Build on the target operating system and CPU. The first build fetches pinned wheels, Tectonic and the TeX cache.

**Windows x64**

```powershell
.\windows\build.cmd
```

**macOS 13 or later**

```bash
bash macos/build.command
```

The builder prepares an isolated environment in `.build`, runs the tests and checks the source and packaged applications using a disposable project. Look in `dist/<architecture>-<timestamp>/` for the native app, ZIP, SHA-256 checksums and diagnostic reports. The default Windows build is unsigned. The Mac build has a local ad hoc signature.

| Option | Purpose |
| --- | --- |
| `--prepare-only` | Prepare dependencies and show the command for running from source |
| `--test-only` | Prepare dependencies and run the test suite |
| `--source-only` | Run the tests and source self-check |
| `--project "path to project"` | Compile an isolated copy of an existing project. Only the synthetic example's plot code runs during the check. |
| `--output "path"` | Put the new build under a chosen directory |

You can also run `python tools/build.py` with these options. To package only the public sources, use `python tools/source_archive.py`. Its file inventory is in `tools/public-files.txt`.

## Compatibility and privacy

- Existing RS Studio projects with `paper/main.tex` remain usable. The app retains `rsstudio.json`, `\RSvalue` commands, legacy settings paths and the `RS_STUDIO_*` environment variables. [Project layout and migration](docs/PROJECTS.md)
- Review plot code before running it. Scripts run with your permissions. Research and Zotero ZIPs can contain data, code, excerpts, reviews, deleted text and change reasons. Inspect the submission ZIP separately.
- The interface language preference lives in `display.json` in your per-user settings directory. No manuscript upload, sign-in or translation key is needed to change the interface.
- The application code and original documentation use the [MIT license](LICENSE). Dependencies, fonts, TeX resources, templates and research materials have separate terms. See [third-party notices](THIRD_PARTY.md) and the [release checklist](docs/RELEASE.md).

[Contributing](CONTRIBUTING.md) · [Security and privacy](SECURITY.md) · [Changes](CHANGELOG.md)
