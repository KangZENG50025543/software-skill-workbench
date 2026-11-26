# Software Skill Workbench

Run a natural-language editing task on a layered PSD or a workbook. Compare what the same actor does with the original experience, a learned procedure, a revised procedure, or no experience. The workbench stores the editable output, the model's submission decision and the application readback.

## Start the workbench

Use Python 3.12, a Chromium browser for Photopea and an installation of LibreOffice Calc. Install the Python dependencies in a virtual environment. From the extracted directory on Windows PowerShell run

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -B workbench.py
```

On Linux use `python3.12 -m venv .venv`, then use `.venv/bin/python` for the install and launch commands. The browser opens a local page at `http://127.0.0.1:8849/`. Use the printed URL if launching with `--no-browser`. Set `--port` to change the port and `--workspace` to choose where jobs and uploaded files are saved.

## Inspect a recorded example

Open **Recorded examples** in the workbench and select the Photopea media proof or the Calc run-count sheet. Each view shows the saved file, task instruction, action sequence and validation recorded during that run. Open a Calc action to read its command and tool feedback. Download the original deliverable or its JSON receipt from the same panel. Viewing these records uses the files in `examples/` and requires no model account.

## Run a live task

Set the credentials for the application you wish to run in the launching environment. The provider may charge the account for live model calls.

| Application | Requires | Files and observations used |
| --- | --- | --- |
| Photopea | Edge, Chrome or Chromium, internet access to Photopea and DeepSeek, and `DEEPSEEK_API_KEY` | The official editor opens the PSD and replacement PNG. The actor sends instructions, layer observations and the selected experience to DeepSeek. Set `PHOTOPEA_BROWSER` to an executable path if needed. |
| LibreOffice Calc | A local LibreOffice installation, internet access to SiliconFlow CN, and `SILICONFLOW_API_KEY` | The actor sends instructions, the chosen experience and observed cells to SiliconFlow. Calc opens and recalculates the workbook locally. Set `SOFFICE_PATH` to the installed executable if it is outside the search path. |

1. Choose an application and a bundled task. Inspect the source file preview and task instruction.
2. Choose an experience condition. For Photopea, **Learn from source and feedback** runs a new learning session. When it finishes, select that session to use its initial or revised procedure on a different file.
3. Click **Run in Photopea** or **Run in Calc**. Open the run in **Live run history**. Inspect the saved preview, download the PSD or XLSX, and open **Validation and actions** for the receipt.
4. To use a different file, select **Use my own file**. Supply a natural-language instruction and an XLSX or a PSD with a matching-size replacement PNG. A custom task can produce an editable file even when its semantic correctness has no registered test. Verify its contents in the editor.

The two bundled Photopea exercises have explicit target and protection checks. Calc's bundled task writes a SUM formula in the supplied run-count sheet. The references in `examples/` are recorded outputs available before configuring any provider. Fresh execution uses the model, local adapters and installed editors.

## Inspect and reproduce

- `photopea/README.md` and `calc/README.md` describe CLI entry points, action limits, model inputs and outputs.
- `evidence/` contains the prospective family results, registration records and provenance. Family and condition are the units of comparison. Repeated decisions inside one document count as a single run.
- `examples/` contains outputs from the two live workbench acceptance runs. The distributed examples are development exercises. The separate prospective family results measure transfer.
- `THIRD_PARTY.md` records material-specific terms. The project-owned release code is under the MIT license in `LICENSE`.

[Download the fixed-version ZIP, demo video and captions](https://github.com/KangZENG50025543/software-skill-workbench/releases/tag/naacl2027-demo-rc3)
