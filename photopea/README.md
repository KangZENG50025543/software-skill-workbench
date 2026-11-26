# Photopea station

This station opens an editable PSD in the official Photopea web application. The model can inspect the native layer tree, replace the contents of an embedded PSD or PSB smart object, and submit its work. The replacement PNG must have exactly the dimensions of the embedded source. An opaque PNG fully covers the source; existing child layers stay editable underneath. One model decision runs at a time, with a five-decision limit. The saved PSD is reopened in Photopea to render the delivered preview.

## Setup

Install Python 3.11 or newer and Edge, Chrome or Chromium. Python 3.12.7 and Edge 158.0.4370.33 were used on Windows 11. From the release directory run:

```shell
python -m pip install -r photopea/requirements.txt
```

Set `DEEPSEEK_API_KEY` in the environment, or set `FUNG_MODEL_CONFIG` to the path of your own env file containing that single setting. The actor and learner call DeepSeek's `deepseek-flash` API. They send the instruction, layer names, layer metadata and the selected knowledge to the provider. The local worker loads the PSD and PNG into the official Photopea iframe. Internet access to both services is needed. The isolated browser runs on a loopback port. Optionally set `PHOTOPEA_BROWSER` to a Chromium browser executable. A local browser-managed cache can be provided via `PHOTOPEA_CACHE` if the editor connection is intermittent. Only its HTTP cache and service-worker cache are copied to the disposable profile. The package contains no browser profile or Photopea code. Node is not required.

## Run a task

```shell
python -B photopea/run.py --example transfer --condition updated --output work/catalogue
python -B photopea/run.py --input my-file.psd --replacement my-art.png --instruction "Update the publication badges and preserve the archive." --condition updated --output work/my-task
```

Choose `none` for the unassisted baseline, `raw` for the source tutorial/trajectory plus recorded practice/feedback, `initial` for the first learned procedure, or `updated` for the revised procedure. Two existing regression targets are provided as `transfer` and `current`. Each run writes `delivery.psd`, `preview.png`, `result.json`, and a `trace/` directory with the decision requests, responses, actions, scores if available, and submission hashes. Each output directory belongs to one input, instruction and condition. Use fresh directories for independent attempts.

The provided examples check target pixels, protected content, source-sharing, editability, and saved/reopened renders. A changed instruction or uploaded file receives a delivery receipt and preview. Its semantic success remains ungraded unless a reviewer specifies an appropriate oracle.

## Learn and revise a skill

```shell
python -B photopea/learn.py --output work/learning
python -B photopea/run.py --example transfer --condition updated --knowledge work/learning --output work/new-application
```

The learner reads the tutorial, acts in Photopea on the source document, and calls the model to draft v1. It runs v1 on a separate practice PSD, records the editor's registered correction and the native checks, then asks the model to draft v2. The output includes the original tutorial, source/practice executions, both model-produced skills, their differences and provider receipts. `--tutorial PATH` selects a user-supplied tutorial. The packaged frozen skills in `prepared/` were learned on November 24, 2026. Their text and matching request/response identifiers were retained. Receipt paths in the two skill JSONs are relative to `prepared/`.

## Materials

The four proof sheets, layer names and editing requests were authored for this project. The illustrations in those sheets come from public-domain artwork by Mariana Ruiz LadyofHats, Fastfission, and LadyofHats. A credit record in each material pack identifies the artist, original URL, source SHA-1 and adaptation. The four original SVGs are included under `materials/upstream/`. The tutorial is a project-authored summary of [Photopea's Smart Objects guide](https://www.photopea.com/learn/smart-objects). The example documents and frozen procedures are demonstration/development material. The runnable release includes no study participant documents or externally sourced evaluation templates.

