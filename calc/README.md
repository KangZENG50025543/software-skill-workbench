# Calc working-file adapter

Install Python 3.10 or later, LibreOffice Calc and the two Python packages with `python -m pip install -r calc/requirements.txt`. Set `SILICONFLOW_API_KEY` to the user's SiliconFlow key. To choose an installed LibreOffice executable, set `SOFFICE_PATH` to its complete path. The adapter calls the SiliconFlow CN chat-completions endpoint with Qwen/Qwen3-VL-32B-Instruct and transmits the task, chosen experience and inspected workbook cells. Only use data authorized for that endpoint.

```shell
python -B calc/run.py --example --condition updated --output run-example
python -B calc/run.py --input worksheet.xlsx --instruction "Enter =SUM(B2:B5) in B6 on Runs and submit the workbook." --condition none --output run-own-file
```

Use a new output directory. An optional `--config /path/to/file.env` reads the `SILICONFLOW_API_KEY` assignment from that file. The four condition names are `none`, `raw`, `initial`, and `updated`. The actor can inspect rectangular cell ranges, write discrete values, fill relative formulas, copy literal cells, obtain real LibreOffice readback and submit. Each job receives eight model decisions and an upper bound of 1,500 generated tokens per decision. The native format for this adapter is XLSX. It supports ordinary cell workbooks; macros, linked or signed packages, Excel tables, worksheet protection and structural row/column edits are outside its supported editing scope.

The bundled original example uses response counts from the project's S66 trial. The source-update stage used one model response, the fresh-target pair used twelve, the error-feedback continuations used seven, and the residual-branch continuations used five. The actor must enter a sum formula at B6. The example grader checks the existing labels and numbers, the presence of a formula and its actual Calc value, and submission. On a user-supplied file, business-task assessment is left open. The receipt records the native readback and whether the actor submitted.

A submitted run creates `submitted.xlsx` and `result.json`. Runs that reach their limit without submission retain `working.xlsx` and a draft readback. The per-turn folders contain model requests, responses and provider IDs and can contain user workbook data. They are intended for local review. The input file remains available at its original path. A separate Open XML overlay preserves untouched package entries, while the actual Calc conversion writes a separate readback and supplies formula cache values.

The initial and revised texts were generated in earlier project S22 source-learning runs. The raw source trace contains both genuine developer workbooks' demonstration records. See `materials/provenance.json` for their identifiers and hashes. Updated adds a second source demonstration and its observed feedback, so the initial–updated contrast combines evidence count and revision. The bundled XLSX was authored for this demo from the project's own counts. The separate paired feasibility study uses public SpreadsheetBench first inputs and is not a software prerequisite.

`example-evidence/submitted.xlsx` and `example-evidence/result.json` contain the real completed sample and a reviewer-safe action record. `materials/feedback.json` exposes the second developer example’s observed before/after feedback. Dataset-derived demonstration text and its excerpts are provided with attribution and the source’s CC BY-SA 4.0 license in `materials/provenance.json`. The SUM example and its native view contain only original project data.
