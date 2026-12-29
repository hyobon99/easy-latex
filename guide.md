# easy latex user guide

## Choose a display language

The first launch uses English. Open the globe menu at the top right of the start screen or the bottom right of the editor. Choose **English**, **日本語**, **简体中文** (Simplified Chinese) or **한국어**. The project menu also has a **Language** submenu.

The change applies immediately to this window and is saved for new windows on this computer. Other open windows keep their language until you change it there. Switching languages works offline. It leaves the manuscript, citations, plot labels, PDF and target for selection translation unchanged.

## 1. Open a manuscript

- **Open folder** edits a project containing `paper/main.tex` in place. Open the project menu at the top left and choose **Duplicate project** to make a working copy.
- **Import TeX** copies your main file and the dependencies the app can identify. Open a dedicated manuscript folder to include all supported files in it.
- **Open ZIP** extracts a project or an Overleaf archive into a new folder. You can also drag a folder, a TeX file or a ZIP onto the start screen.
- **New project** sets the title and journal preset. Clear the sine wave option to start without the sample. If the journal provides a template, you can import that file directly.

Changes save automatically. The first compilation prepares a local TeX cache. Wait for **Saved · PDF up to date** before exporting. If compilation fails, you may still see the last successful PDF. Choose **Export → View compile log** and go to the indicated line.

## 2. Try an example

**Try tutorial** creates a disposable project. The simulated signal amplitude has changed from 1.00 to 0.80 mm while the initial PDF still shows the last approved result.

1. Choose **Review results** in the bottom bar. One figure and three calculations use the updated input.
2. Open Fig1, check the sample code, select Python and click **Run preview**. Choose **Run once** when prompted.
3. Click near the peak. Point 26 should have x = 0.25 and y = 0.8. Choose **Apply to manuscript**.
4. Open **Research tools → Link values in text and tables**. Select `Peak` and choose **Approve selected values**. Check both the abstract and the table. Other values stay unchanged until approved.
5. Review `Rms` and `Samples`. RMS changes from 0.704 to 0.563 mm. The count is still 101. **Inputs only** means the input file changed while the result stayed the same.
6. Use **Project versions and reviewer responses** to restore the 1.00 mm copy to a new folder.

## 3. Write, cite and review

Use **Visual** for paragraphs and captions, and **LaTeX** for commands or complex markup. Double-click text or a figure in the PDF to jump to the source. SyncTeX may point to a nearby line. **Navigate** lists headings, figures, tables, references, data and included files.

| Action | Windows | Mac |
| --- | --- | --- |
| Save and compile | Ctrl + S or Ctrl + Enter | ⌘ + S or ⌘ + Return |
| Switch editor | Ctrl + E | ⌘ + E |
| Track changes | Insert or Ctrl + Shift + E | ⌘ + Shift + E |
| Find or show outline | Ctrl + F or Ctrl + G | ⌘ + F or ⌘ + G |
| Figures | Ctrl + Shift + F | ⌘ + Shift + F |
| Cite | Ctrl + Shift + C | ⌘ + Shift + C |
| Follow position in PDF | Ctrl + Shift + L | ⌘ + Shift + L |

### Insert math

Type `\` in **Visual** or click **∑ Math**. Keep typing to narrow the list of 138 commands. Use the arrow keys, then Enter or Tab, or click a suggestion. Esc closes the list. Commands are case sensitive.

Typing `2 \times 3` converts the command to × on Space. The source contains `2 $\times$ 3`. Commands such as `\frac` and `\sqrt` open fields for the arguments. Enter each expression without dollar signs. Double-click an inline formula to change the LaTeX. Use the equation editor for larger expressions.

### Open a cited paper

- Click a citation to request the attachment in Zotero. Without an attachment, the item opens instead. For grouped citations, select the paper.
- Alt-click on Windows or Option-click on Mac to open a downloaded or linked PDF in a separate easy latex window. If no local PDF is available, the app can request the item in Zotero. Zotero's own tab preferences stay unchanged.
- Double-click to edit the citation command. Right-click for the available actions.
- Manual links take precedence over automatic matches. If the result is ambiguous, check **Cite** or choose **Link full text** to attach a local file.

### Track changes

1. Turn on **Track changes** in Visual. Pick a color with the dot and enter a reason for future edits. The initial color is red.
2. Deleted text appears struck through. Insertions appear in the selected color. Hover over the sentence to read the reason.
3. Click **Changes** to review edits, colors and reasons. **Accept** keeps the new wording and clears the markup. **Reject** restores the previous wording. Right-click a change to act on it directly.
4. Turning tracking off leaves existing marks for review. Tracking starts off when you reopen the manuscript.

The clean wording goes to LaTeX and PDF. Deleted text and reasons are stored in `tracked-edits.json` in the project. Research archives and project versions include this file. Submission archives omit it. If source edits break a link, inspect **Detached** records before discarding them.

### Translate a selection

Translation starts off. This optional service uses your Google Cloud Translation Basic (v2) API key. Check [authentication](https://cloud.google.com/translate/docs/authentication) and [pricing](https://cloud.google.com/translate/pricing) before use.

Open **Translate off**, select a target or enter its code, enter your key and choose **Enable translation**. The initial target is Korean, independent of the interface language. Drag over up to 5,000 characters in a paragraph. The selected text goes to Google. Struck-out text and reasons are excluded. Copy the translation or dismiss it with Esc. The manuscript stays unchanged.

Select only text you have permission to transmit. The key and up to 20 recent results are held in memory. Disabling translation or closing the editor clears them. Sent requests and clipboard copies cannot be recalled.

## 4. Connect data and values

1. Import the data under **Research tools → Review data and figure changes** or copy it to `plots/data`.
2. Select a number or insertion point in LaTeX. In **Link values in text and tables → New link**, choose a key, file, column, calculation, multiplier and decimal places. Type units separately in your manuscript.
3. Check the result, save the link and insert it at the selection. For **Link matching values**, compare the source, units and conditions before selecting occurrences.
4. Values use commands such as `\RSvalue{Peak}`. Approve updates to change the manuscript. Unlinking leaves the approved number. **Restore history** can restore both the entire text and the links, so save your current version first.

Use CSV, TSV, tabular TXT or DAT, the first sheet of an XLSX file, or numeric NPY and NPZ arrays. Provide distinct column names in the first row. The first data row is row 1. Excel formulas need saved results. Missing or nonfinite values stop calculation.

## 5. Update figures

Choose **Create a figure**, select x and y columns and label the axes with units. Existing projects link `paper/Fig1.pdf` to `plots/Python/Fig1.py` or `plots/MATLAB/Fig1.m`. Use **Figure properties** for dimensions, legends, line styles, markers and panels. DPI applies to raster elements.

- Compare the preview with the current figure. In supported plots, click a line to inspect a sample or drag the legend. Verify source rows if data were sorted, filtered or interpolated.
- **Apply to manuscript** replaces the figure. You can also import a single-page PDF. A PDF alone cannot recover the code or data points.
- Batch processing generates previews before applying changes. Review all selected figures. For unverified inputs, regenerate the figure or compare the files before recording a manual baseline.
- User scripts can access files and the network. Check the code before running it. **Trust current code** applies on this computer to this folder. Automatic previews require trusted Python code. A code change triggers a new permission check. Revoke trust under **Code execution permissions**.

## 6. Connect MATLAB and Zotero

Choose **External apps** to detect, select or disable an installation. Pick the executable on Windows or the application on Mac.

- Running `.m` files and editing `.fig` objects require a working local MATLAB installation. Without it, use a linked Python script or import a PDF.
- Sign in and sync in Zotero. Click **Cite → Refresh**. Use **Reference tools** to select a Zotero data file if needed. The app reads Zotero without editing its database. You can still work with manuscript references and BibTeX on their own.
- In **Evidence and PDFs**, associate an excerpt, page or note with a citation. Export a literature map. Local PDF paths stay on this computer. Reconnect the documents on a different computer.

### Move between computers with Zotero

1. Start Zotero desktop on both computers. Use the same account and enable **file syncing** on each with the same Zotero Storage or WebDAV setup. Downloading at sync time makes files available right away. [Zotero sync guide](https://www.zotero.org/support/sync)
2. In Zotero select **My Library** or a personal collection. In the editor choose **Zotero → Save to Zotero…** (the cloud icon on small screens). Review the files, ZIP size and destination, then save. Wait until Zotero finishes syncing.
3. On the other computer sync Zotero, then choose **Open from Zotero → Open a new copy**. Pick a folder outside the Zotero data directory. If a file is missing, click **Show in Zotero**, download the attachment and click **Refresh**. To return edits, save another version and sync.

**Continue local edits** opens a matching recent folder. **Show earlier versions** lets you recover an older copy. If two computers have different edits, review both versions. Saving separately preserves both. Each changed version uses space for a full ZIP. Local autosave stays on this computer. Linked copies can remind you before closing.

The ZIP includes supported manuscript files, figures, code, data, bibliography, notes and tracked edits including deleted text and reasons. Review the contents for private information. Personal settings, script trust and external PDFs stay on this computer. The main PDF is rebuilt. Only run code you trust.

## 7. Edit tables, equations and text

Place the cursor in a table or math environment and choose its editor from **Research tools**. Preview it in the manuscript before applying. Use the LaTeX tab for nested structures.

**Manuscript checks and AI assistant** checks terminology, units, citations and numbers locally. To request model suggestions, specify a model and a server such as `http://127.0.0.1:11434/api/generate` or an endpoint ending in `/v1/chat/completions`. External HTTPS requires explicit permission. Check the exact selection and context before sending. Review evidence, numbers, citations, commands and code before applying. No model or key is bundled.

## 8. Versions and review

**History** recovers manuscript text. Use **Project versions and reviewer responses** for named copies of the manuscript, code, data, figures and reviews. Compare versions, verify a ZIP and restore to a new folder. Keep a separate backup. If another editor changes the same file, compare the saved copies before choosing one.

Record each reviewer's comment, location, assignee, response and status. Merge review files from coauthors and save a response letter separately. Check private notes before sharing.

## 9. Prepare a submission

Use **Journal settings and submission checks**. Compare the preset with the journal's instructions. Inspect missing references, files, updated data, figure resolution, text size and grayscale contrast. Some measurements are estimates.

**Change journal format** creates a copy. Check front matter, journal commands and the bibliography. For custom templates, put `% RS_STUDIO_BODY` alone at the insertion point. Optional title and abstract markers are `RSSTUDIOTITLE` and `RSSTUDIOABSTRACT`.

Review files before exporting. Anonymous drafts need a manual check of self-citations, figures, PDF metadata, affiliations and acknowledgments. Fill in and verify the cover letter separately.

| Export | Contents |
| --- | --- |
| Current PDF | Latest successful output |
| Submission ZIP | Reviewed submission files |
| LaTeX ZIP | Manuscript and identified dependencies |
| Research ZIP | May include source data, scripts, excerpts, responses, deleted text and editing reasons |
| Copy of main.tex | Main source only |

Extract and compile the submission copy in a fresh folder before sending it to the journal.

## 10. Troubleshooting

- For missing TeX files, use **Manage TeX packages → Get missing packages**. With your approval, Tectonic compiles a temporary copy and requests missing resources. Supply journal classes, styles or fonts that the bundle lacks.
- Biber is external. If switching to BibTeX, check citation and sorting changes in the preview.
- If a plot fails, check its output filename, `RS_FIG_OUTPUT`, data locations and log. Run the preview and apply it.
- Prefer UTF-8, relative paths and portable filenames. Avoid symlinks and names differing only in case.
- Find licenses under **Research tools → About easy latex and licenses**. Keep personal manuscripts, PDFs, logs, databases and keys out of public reports.
