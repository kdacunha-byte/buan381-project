# Race pace and phishing risk

BUAN / ECON 381 final project. An offline, interactive activity compares seven regression candidates for F1 lap duration and four classification candidates for phishing URLs. Dataset approval was reported by the student in the project chat on December 9, 2026.

The activity contains Parts 0–9. The [one-page proposal](output/pdf/dataset-proposal-f1-cybersecurity.pdf), [codebook](codebook.md), [numerical methods](methods.md), [prompt log](prompt-log.md) and [acceptance report](verification/acceptance-report.json) accompany it. The prompt log records the use of OpenAI Codex and distinguishes the student's writing from editing and technical help.

## Project links

**[Open the interactive activity](https://kdacunha-byte.github.io/buan381-project/)** · [View the GitHub repository](https://github.com/kdacunha-byte/buan381-project)

## What the public copy contains

The [numeric PhiUSIIL file](data/raw/phiusiil_public.csv) preserves all 235,795 source rows in order, before duplicate removal and sampling. It replaces URL and hostname text with duplicate group numbers, a domain presence flag, four hostname measurements and the original label. This lets anyone reproduce the 2,000-row sample offline. The [codebook](codebook.md) explains each field and the [source record](data/raw/phiusiil_public.json) lists the changes and file checksums.

This file adapts Prasad and Chandra’s [PhiUSIIL dataset at UCI](https://archive.ics.uci.edu/dataset/967/phiusiil+phishing+url+dataset) under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The original archive and CSV stay out of Git because some URL strings contain email-like text. The numeric file preserves source row order, so anyone with the original dataset can still match records.

To verify the conversion from the original, optionally run `python3 scripts/download_proposal_sources.py` with internet access and curl, then `python3 scripts/prepare_data.py`. The download script checks the UCI archive against the recorded SHA-256 checksum. The preparation script checks the original CSV and regenerates the numeric file without visiting any address in the data. Neither step requires uploading the originals.

## Open the activity

Double-click `index.html`. It contains all data, CSS, JavaScript, charts and replication source. No server, account, package installation or internet connection is needed to use it. The models are fitted inside the browser. A web worker keeps controls responsive; an ordinary script fallback supports environments that do not permit blob workers.

Default settings: seed **10**, training share **70%**, **5** folds, spline **3** interior knots, KNN **15** neighbors. Lock seed starts unchecked. Each task has its own partition controls. Changes to tuning sliders display fits calculated in that browser from the current training rows; no precomputed model results are embedded.

## Reproduce the default results

From the project directory, with Python 3 + NumPy and R installed:

```sh
python3 scripts/replication.py
Rscript scripts/replication.R
python3 scripts/verify_results.py
```

Both scripts use `data/cleaned/*.csv`, `verification/partitions.csv` and `verification/page-values.csv`. The browser export in `verification/browser-partitions.csv` matches the seeded reference manifest byte for byte. Both scripts use those same rows and folds. The Python implementation uses NumPy linear algebra and an independent Newton likelihood optimizer; R uses its own base-R numerical implementation. Neither replication invokes the JavaScript engine.

The scripts compare all **2,734** numeric report entries, including descriptives, correlations, coefficients, benchmark errors, all tuning-grid errors, tuned values and classification diagnostics. Both scripts also print the Part 7 KNN results at 50% and 40% using the same holdout scores. Full comparison files are in `verification/`. `verify_results.py` also directly compares R with Python and checks equality after rounding to three significant digits.

Both scripts print the frequency tables and histogram counts from the cleaned CSVs. The verifier checks every count against the underlying rows. The [category table](verification/category-frequencies.csv) contains 14 levels with counts and shares. The [histogram table](verification/histogram-counts.csv) contains 85 bins, including the separate legitimate and phishing counts for the 43 hostname bins. The original 2,365 model and descriptive entries plus 369 frequency and histogram entries give 2,734 values.

In Parts 4 and 8, each model has one row. Read the ridge line and the lasso line against the same baseline. For KNN and the spline the row shows the original and tuned values of the complexity control. In Part 8, each pair gives accuracy first and AUC second.

To reproduce a fresh default browser export, restore defaults for both tasks, download **current numeric results** and **both partitions** in Part 9, and place them at the two verification paths above. The supplied replication model defaults remain 3 knots and k=15; restore those controls before exporting. Threshold diagnostics do not change benchmark selection, which always uses 50%.

## Rebuild and check the entire project

Both ZIPs include the seven OpenF1 snapshots and the full numeric PhiUSIIL file needed to rebuild offline. A full rebuild uses Python 3 with NumPy and pandas 2 or newer, base R, Node.js, Playwright and Google Chrome. To install the additional Python and Node packages in an isolated environment, use `python3 -m pip install numpy "pandas>=2"` and `npm install --no-save playwright`. Only the browser test needs Playwright and Chrome.

```sh
python3 scripts/prepare_data.py
node scripts/compute_reference.cjs
python3 scripts/build_page.py
node scripts/test_page.cjs
python3 scripts/replication.py
Rscript scripts/replication.R
python3 scripts/verify_results.py
python3 scripts/package_project.py
```

`test_page.cjs` requires Playwright and an installed Google Chrome. It uses an isolated browser profile, opens the HTML by `file://` with the browser offline, tests controls and reload reproducibility, and captures desktop/mobile screenshots. The optional `--preview` flag also checks a local HTTP server on port 3810. The test saves the activity hash so the verifier can detect stale results. After editing the page or scripts, repeat the build and tests before packaging.

The default builder creates `output/buan381-project-public.zip`. For GitHub, extract it and put the contents of the `buan381-project` folder at the repository root, including `index.html` and `.gitignore`.

Only the local workspace with both original UCI files can build the private course copy. Run `python3 scripts/package_project.py --private-course` there to create `output/buan381-project.zip`. Keep that ZIP off GitHub. It includes the unchanged UCI archive and CSV for the course submission. Treat the addresses as data and avoid opening them.

## Default findings to examine

- F1: the unregularized multivariate linear model has CV RMSE **0.478165 s**, holdout **0.498252 s**. The best tuned candidate is multivariate linear with lasso λ=0.001: CV **0.478153 s**, holdout **0.498941 s**. This tiny CV improvement does **not** improve holdout RMSE. KNN k=5 has lower holdout RMSE (0.488576 s) but slightly worse CV RMSE (0.478889 s); it must not be selected using that holdout advantage.
- Phishing: baseline KNN k=15 has CV accuracy **77.50%** and holdout **78.17%**. Tuning selects k=25: CV **78.07%**, holdout **78.67%**, holdout AUC **0.793896**. At a 50% threshold the tuned model catches only **131 of 242** phishing cases, despite high specificity. At k=15, lowering the threshold from 50% to 40% catches 34 more phishing URLs and flags 70 more legitimate URLs. The latter rule is a proposed policy for review. Its performance should be tested on fresh data.

F1 data describes eligible laps within **one race**, with repeated drivers. Random row splits estimate within-race interpolation and can be optimistic. Coefficients represent predictive associations, not causal variable importance. PhiUSIIL is a historical curated sample; one row per recorded hostname reduces exact-host repetition but does not eliminate related-domain or collection bias.

## Files and attribution

- `index.html`: required single-file activity.
- `data/raw/` contains the original OpenF1 responses, their CSV copies, the numeric PhiUSIIL file and the source records. The private course ZIP also includes the original UCI download and CSV.
- `data/cleaned/`: modeling files, embedded-data source and cleaning audit.
- `scripts/`: cleaning, bundling, independent replications and verification.
- `codebook.md`: sources, licenses, variable definitions and every cleaning step.
- `methods.md`: exact numerical conventions shared by all implementations.
- `prompt-log.md`: actual user prompts and an explicitly labeled account of AI-assisted implementation.
- `verification/`: numeric outputs, exported row assignments and test reports.
- `output/pdf/dataset-proposal-f1-cybersecurity.pdf`: approved-scope one-page proposal.

OpenF1 data: [documentation](https://openf1.org/docs/), CC BY-NC-SA 4.0. PhiUSIIL: [Prasad & Chandra / UCI dataset 967](https://archive.ics.uci.edu/dataset/967/phiusiil+phishing+url+dataset), CC BY 4.0. Source data retains its respective license. The derived OpenF1 data and embedded copy are shared for noncommercial educational use under CC BY-NC-SA 4.0; the PhiUSIIL sample is attributed under CC BY 4.0. Source attribution and transformation details appear in the codebook.
