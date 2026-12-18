# Data sources and cleaning record

The student reported approval of these two dataset scopes on December 9, 2026. Raw source retrieval timestamps, exact URLs, sizes and SHA-256 hashes are preserved in `data/raw/download_manifest.json`. The current retrieval occurred December 10 UTC / December 9 Pacific, 2026. Dataset sampling seed 381 is fixed during preparation; it is separate from the page's editable partition seed (default 10).

## F1 regression

**Question:** predict eligible dry-race lap duration from lap number, tyre age, compound and team to compare expected race pace and identify unusually slow laps.

**Source:** [OpenF1 documentation and variable dictionary](https://openf1.org/docs/), timing/session data for the 2024 Bahrain Grand Prix race, March 2, 2024, `session_key=9472`. OpenF1 provides structured access to F1 timing, tyre-stint, pit, driver, weather and race-control feeds. The seven exact API requests appear in the download manifest. This is an observational timing feed, not an experiment. License: [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/); the project is educational/noncommercial.

**Unit:** one eligible driver-lap. Cleaned file `data/cleaned/f1.csv`: 1,006 rows, 7 columns, 20 drivers, 10 teams. HARD: 729 laps; SOFT: 277.

| Column | Type / unit | Role and definition |
|---|---|---|
| row_id | Integer identifier | Stable 1-based ID after sorting by driver number and lap number; never a predictor. |
| driver_number | Integer identifier | Source racing number, retained for audit; never a predictor. |
| lap_number | Numeric / lap index | Race lap number, available before the lap begins. |
| tyre_age | Numeric / completed laps | Tyre age before this lap = stint's `tyre_age_at_start + lap_number - lap_start`. |
| compound | Categorical | HARD or SOFT; a SOFT indicator enters the model, with HARD as reference. |
| team_name | Categorical | Team/constructor. Ten levels; nine indicators relative to the alphabetically first level, Alpine. |
| lap_duration | Continuous / seconds | Prediction target: elapsed duration of the completed lap. |

Cleaning (`scripts/check_dataset_eligibility.py`, called by `prepare_data.py`):

| Sequential rule | Rows removed | Rows remaining |
|---|---:|---:|
| Original lap records | 0 | 1,129 |
| Require positive nonmissing duration and a lap-start timestamp | 0 | 1,129 |
| Remove standing-start lap 1 | 20 | 1,109 |
| Remove pit-entry laps matched by driver/lap and source-marked pit-out laps | 85 | 1,024 |
| Remove laps overlapping any yellow-flag interval | 18 | 1,006 |
| Require known nonnegative tyre age, known compound and team | 0 | 1,006 |

Driver/lap keys and driver-table keys are unique. UTC start timestamps plus duration identify lap intervals solely for eligibility screening. Race-control flags are paired by scope/sector from YELLOW/DOUBLE YELLOW/RED to CLEAR/GREEN. Any overlapping lap is excluded conservatively, even if the driver may already have passed that sector. The three observed intervals are 15:03:59–15:04:03, 15:04:29–15:04:36 and 15:19:07–15:19:58 UTC on March 2. No safety-car/virtual-safety-car message occurs and all weather-feed rainfall indicators are zero. No time threshold, winsorization or target-dependent outlier trimming is applied.

Tyre features use the latest stint that has already started for that driver. The future stint end is not a feature. Team is joined many-to-one by driver number. No missing values are imputed. The target spans 92.608–101.470 seconds. Lap number is the key input: Pearson r = −0.653299, versus 0.007804 for tyre age.

**Prediction scope:** the outcome is conditional on an eligible normal dry lap; pit/yellow exclusions use completed-lap information to define that scope, so the model does not forecast whether a future lap will be disrupted. Lap number proxies race progression (including unobserved fuel and track changes). Repeated driver-laps are dependent, and random row validation allows the same drivers on both sides. This is within-race interpolation, not a demonstrated prediction system for a future Grand Prix, unseen driver or causal tyre effect. A stronger deployment study would use time/group/event holdouts and more races.

## Phishing classification

**Question:** predict phishing versus legitimate URLs from hostname structure to prioritize suspicious links for review.

**Source:** Prasad, A. & Chandra, S., [PhiUSIIL Phishing URL Dataset, UCI 967](https://archive.ics.uci.edu/dataset/967/phiusiil+phishing+url+dataset). Original CSV has 235,795 rows. Original label 1 means legitimate (134,850); label 0 means phishing (100,945). The authors' [Mendeley release v2](https://data.mendeley.com/datasets/shwpxscxy2/2) is dated November 15, 2023; UCI lists donation on March 3, 2024. [Associated paper](https://doi.org/10.1016/j.cose.2023.103545), Section 3.1: legitimate URLs come from Open PageRank, while phishing pages were gathered from PhishTank, OpenPhish and MalwareWorld during October 2022–May 2023. This period is not asserted for the legitimate collection. Source variable dictionary: the UCI variable table. License: [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).

Each observation represents one labeled URL by its recorded hostname features. The cleaned file `data/cleaned/cyber.csv` has 2,000 rows and 7 columns. There are 775 phishing rows (38.75%) and 1,225 legitimate rows (61.25%). The public files omit the UCI hostname and URL strings. The private course ZIP preserves the original archive and CSV for audit. The scripts never visit the recorded addresses.

| Column | Type / unit | Role and definition |
|---|---|---|
| row_id | Integer identifier | Stable 1-based row ID in source-row order; never a predictor. |
| source_row | Integer identifier | 1-based original CSV data-row position (excluding header); permits exact audit, never a predictor. |
| host_length | Numeric / characters | Length of normalized source `Domain`. |
| subdomains | Numeric / count | Source `NoOfSubDomain`, renamed without recalculation; this is the author's feature definition, not a newly computed public-suffix count. |
| host_digit_count | Numeric / characters | Number of ASCII characters 0–9 in the normalized hostname. |
| host_hyphen_count | Numeric / characters | Number of `-` characters in the normalized hostname. |
| phishing | Binary categorical / 0–1 | Target = `1 - label`: 1 phishing, 0 legitimate. |

### Public source file before cleaning

The [numeric source](data/raw/phiusiil_public.csv) contains 235,795 rows in their original order. The [conversion script](scripts/phiusiil_source.py) assigns group numbers in order of first appearance. These numbers preserve duplicates without a lookup table of addresses. The original row positions are still traceable to a separately obtained copy of the UCI dataset. See the [source record](data/raw/phiusiil_public.json) for attribution, changes and checksums.

| Field | Meaning |
|---|---|
| `url_group` | Equal numbers indicate identical URL strings. Used to check label conflicts and remove duplicates. |
| `domain_group` | Equal numbers indicate identical recorded domains after normalization. Used to keep the first row per domain. |
| `has_domain` | 1 for a nonempty normalized domain and 0 otherwise. |
| `host_length`, `host_digit_count`, `host_hyphen_count` | Measurements of the normalized recorded domain as defined above. |
| `NoOfSubDomain` | Original subdomain count, renamed `subdomains` in the cleaned file. |
| `label` | UCI coding of 1 for legitimate and 0 for phishing, reversed in the cleaned file. |

Only the four hostname measurements enter the models. The group numbers and presence flag serve only to reproduce the cleaning steps.

Cleaning:

| Sequential rule | Rows removed | Rows remaining |
|---|---:|---:|
| Original source | 0 | 235,795 |
| Exclude exact URLs with conflicting labels | 0 | 235,795 |
| Keep first record for each exact URL | 425 | 235,370 |
| Require a recorded nonempty domain | 0 | 235,370 |
| Keep first record per normalized recorded domain | 15,284 | 220,086 |
| Require valid binary label and four complete nonnegative predictors | 0 | 220,086 |
| Proportionally stratified sample without replacement | 218,086 not sampled | 2,000 |

Normalize the recorded domain by stripping surrounding whitespace, converting to lowercase and removing trailing dots. Do not strip `www`, collapse to registrable domains or infer public suffixes. Keep-first operations follow original source order. Derive length/digit/hyphen counts, reverse the target coding, and determine phishing sample size by rounding `2000 * eligible_phishing / eligible_total`. Use NumPy `default_rng(381)`, draw legitimate then phishing indexes without replacement, sort selected source indexes, and assign stable project IDs. `proposal/eligibility.json` preserves the 2,000 exact original row IDs. There is no imputation, oversampling or outcome thresholding.

Excluded predictors: HTTPS, full URL/path length, similarity/reputation scores, webpage content and features with unclear prediction-time provenance. During screening, all legitimate sample URLs used HTTPS; retaining that variable would primarily exploit a collection artifact. The four retained predictors use recorded hostname structure. Their prevalence can still reflect the source-collection mechanism.

**Limits:** one record per recorded hostname prevents identical recorded hosts appearing in both partitions. Related subdomains can still share a parent domain. Keep-first deduplication does not resolve possible different labels on different URLs from one host. Class shares describe this curated historical sample, not live-web phishing prevalence; accuracy and positive predictive value will change under other populations. This exercise is about phishing, not DDoS prediction.

## Modeling transformations

Only the four declared inputs enter each multivariate task. No identifier enters fitting. All means, scales, polynomial powers and spline knots are estimated on the fitting subset: within each CV iteration, preprocessing is re-estimated on that fold's training rows. The final model learns its preprocessing from the full training partition. Full-sample descriptive statistics/correlations are exploratory and separate from model fitting. See `methods.md` for the exact basis, penalties, seeded folds, neighbor ties and metric definitions.
