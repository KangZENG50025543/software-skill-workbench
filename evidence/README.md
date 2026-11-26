# Paired transfer results

Each row of `paired-results.tsv` represents one file under one condition. Four files were run under all four conditions, giving sixteen paired-condition runs. The editing applications, tasks, models and success criteria differ. Interpret each application separately.

| Strict deliveries | None | Raw | Initial | Updated |
| --- | ---: | ---: | ---: | ---: |
| Photopea, eventual delivery on two PSD families | 1/2 | 1/2 | 1/2 | 1/2 |
| Photopea, strict delivery within 360 seconds | 1/2 | 1/2 | 0/2 | 1/2 |
| Calc, strict delivery on two workbook families | 0/2 | 0/2 | 0/2 | 0/2 |
| Calc, explicit submission | 0/2 | 1/2 | 2/2 | 1/2 |

**Photopea.** All eight runs explicitly submitted, and the saved and reopened renders agreed with the scripted edit for each file. All four A4 outputs met the strict criteria eventually. The initial-skill A4 run took 1,042.766 seconds against a registered 360-second limit. The tablet failed the strict embedded-source and parent-protection checks even under the scripted positive control. Its four strict failures cannot be attributed to the model. Compare the detailed control outputs, source profiles and per-check results in the JSON. Family definitions, task instructions and artwork hashes were recorded before the model runs. The independent scoring implementation and its calibration are separately dated in the results.

**Calc.** All eight final files reopened in LibreOffice. Four actors explicitly submitted. In the transposition task all arms retained five existing correct cells out of 18. In the reference-expansion task the initial and revised conditions filled ten of twenty requested rows and changed a protected header. The other two filled zero. The primary score required correctness, preservation and explicit submission. Full counts, provider response totals and scorer details are in the Calc files.

**Interpretation.** The design supports observation of learning, revision, execution and delivery. It did not establish improved transfer for the revised skill on these four files. The tasks are purposefully selected, with one input and one run per condition per family. Reviewers can examine partial correctness, source sharing, protections, submission and deadline separately. Historical exercises and post-hoc probes have different exposure and are excluded from this table.

The public input inventory covers earlier project PSD/PSB files and the first level of project ZIP archives. It cannot establish absence of training exposure or visual similarity. The spreadsheet candidates were present in a prior programmatic public corpus inventory. Both selected workbooks were held out from the two development lessons and were new to the release actor runs. See the registration and selection files for the precise scope.
