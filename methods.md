# Numerical protocol

All three implementations use the following explicit conventions. The independent R/Python code reproduces the fitted results rather than calling or translating JavaScript outputs into answers.

## Partitions and transformations

- Default seed 10, share 0.70, K=5. Use xorshift32, unsigned 32-bit state, with zero remapped to one. Fisher–Yates shuffles original row indexes. The first floor(n × share) indexes form training; the rest are holdout. In shuffled training order, assign fold `position % K`. Fit/score rows in original row order. The exported manifest has `task,row_id,partition,fold`, with fold −1 for holdout and 0…K−1 for training.
- Sampling the 2,000 URLs was a prior, separate preparation step using NumPy seed 381. The page does not resample that dataset.
- Center and scale all nonintercept design columns with fitting-subset means and **population** standard deviations (ddof=0). Zero scales become 1. Reported descriptive SDs use the **sample** definition (ddof=1).
- Categories use a fixed documented vocabulary: compound SOFT against HARD; alphabetical team indicators against Alpine. Each fitting subset learns the indicator-column mean/scale. The category names themselves do not use the outcome.
- No holdout value contributes to preprocessing, knots, coefficients or tuning. CV uses training rows only. Descriptive full-sample correlations choose the coursework's key input, lap number; this is exploratory feature specification, not a claim of fully nested feature selection.

## Candidate models

F1: degrees 1–4 in standardized lap number; natural cubic regression spline; multivariate linear regression; Euclidean KNN regression. Multivariate inputs are lap number, tyre age, compound and team. KNN averages neighboring durations.

Cyber: LPM, logit and probit on the same intercept + four standardized features; Euclidean KNN classification uses their same four inputs and averages neighboring binary labels. Predict phishing when score ≥ 0.5. LPM raw scores remain unclipped for thresholding and AUC, with counts outside [0,1] reported.

Polynomial design: standardize lap number to z; form z¹…zᵈ; center/scale each resulting power column again. This final basis explains the reported coefficient units. There are d+1 parameters.

Natural spline: standardize lap number to z. With m interior knots, use training type-7 quantiles at j/(m+1), j=1…m, plus boundary knots at training minimum/maximum. Let ordered knots be a₀…aₘ₊₁, final knot L and penultimate knot R. Define

`d(z,a) = ((z-a)_+^3 - (z-L)_+^3) / (L-a)`.

The raw nonintercept columns are `z` and `d(z,a)-d(z,R)` for each knot before R. Center/scale each column and add an intercept. There are m+2 parameters (5 at default m=3). This spans the natural cubic regression-spline space, twice continuously differentiable with linear tails. Knots and both layers of scaling are recomputed inside every training fold.

KNN default k=15; search grid 3, 5, 9, 15, 25, 41. Rank squared standardized Euclidean distances using integer buckets `floor(distance * 1e10 + 0.5)`, then row_id ascending. This explicit 10⁻¹⁰ precision rule prevents floating-point differences from choosing different tied neighbors. Training predictions include the query observation as an eligible neighbor, using the same tie rule; at k>1 a duplicate feature vector can precede it. No randomness is involved after the partition.

## Fitting and tuning

Squared-loss estimators minimize `C(β)=mean((y−Xβ)²)`. Logit/probit minimize mean binary negative log likelihood. The page uses small-system linear algebra, coordinate descent for lasso and Fisher-scoring/IRLS with objective backtracking for logit/probit. It reports convergence and throws an error on nonconvergence instead of displaying an unfinished result. Python uses NumPy least squares and an independent observed-Hessian Newton approach for likelihood models; R fits independently. See the commented source for numerical tolerances.

Ridge adds `λ Σ(j>0) βj²`; lasso adds `λ Σ(j>0) |βj|`. **The intercept is never penalized.** Grid: 0, 0.0001, 0.001, 0.01, 0.1, 1, 10. λ=0 calls the exact unregularized routine. Each polynomial degree and each applicable linear/likelihood model is regularized. The spline instead tunes 1–5 interior knots; KNN tunes k. Each setting uses the benchmark's identical partition/folds, with preprocessing refit inside each fold.

F1 selects the **arithmetic mean of fold RMSEs** (not the square root of pooled validation MSE). Classification selects mean fold accuracy at 50%; mean fold AUC is a separate reported criterion. Within a path, settings are listed ascending and numerical ties (≤10⁻¹⁰) retain the earlier setting. Across baseline candidates, the listed simpler model wins such ties. Ridge precedes lasso only to break an exact cross-variant tie. Holdout never selects a model or setting. CV selection over many candidates can itself be optimistic; an external future dataset would provide a stronger check.

## Metrics and displays

- RMSE = sqrt(mean((actual − prediction)²)), in seconds.
- Accuracy = (TP + TN) / n. Sensitivity = TP / (TP + FN). Specificity = TN / (TN + FP).
- AUC uses the Mann–Whitney/midrank formula; exactly tied scores receive the average rank. ROC curves advance all equal-score observations together, from (0,0) to (1,1). Threshold markers correspond to the same ≥ rule as the confusion matrix.
- Coefficient-search diagrams show the actual training-MSE quadratic in two chosen coordinates, holding all other coefficients fixed. The green point is the least-squares minimum of that slice. The red path takes gradient steps from the displayed start using the chosen learning rate. Large rates can diverge.
- For regularization geometry, hold other coefficients at the current regularized fit. In two penalized slopes, the L2 circle or L1 diamond has the radius of that fitted pair (the rest of the constraint budget is fixed). The purple point is the penalized fit. In an intercept/slope plot the correct constraint is a horizontal strip, because the intercept is unpenalized. At λ=0 the radius through the unregularized fit is illustrative; the penalty is inactive.
- Decision regions vary two features across a grid, holding other features at training medians. Points can disagree with that projected surface because their omitted inputs are not at those medians. The surface is a slice, not a claim that only two features were fitted.

## Distribution tables in Parts 1 and 5

Each script reads the cleaned rows before partitioning. For a categorical level, its share equals its count divided by the full task size. The F1 categories are compound and team. The URL categories are legitimate (0) and phishing (1). The response in the URL task is also included as a 0/1 variable for numeric summaries and correlations.

Numeric histograms cover lap number, tyre age, lap duration and the four hostname inputs. For each variable the bin count is the number of distinct values capped at 14 with a minimum of 3. Equally spaced edges extend from the overall minimum to the overall maximum. Bins include the lower edge and exclude the upper edge, except that the last bin includes the maximum. The two class-specific distributions use the same edges as the pooled distribution. A zero count is retained.

The report keys use `task.frequency.variable.level.count` and `.share` for category rows. Spaces become underscores in level keys. Numeric bins use `task.histogram.variable.index` with zero-based indices and fields `lower`, `upper`, `count`, plus `legitimate` and `phishing` for the four classifier inputs. Across the three implementations there are 28 frequency values, 170 bin edges, 85 pooled counts and 86 class-specific counts per export. The verifier compares counts exactly and checks edges and shares within a tolerance of 1e-12.

## Interpreting the comparisons

The before-and-after tables rank models by mean fold RMSE for F1 and by mean fold accuracy at 50% for phishing. The summary has one row per benchmark model, seven for regression and four for classification. Each penalty has its own CV-selected λ and its own comparison against the same unregularized fit. Only the model’s best cross-validated method contributes to the after-tuning ranking. The holdout comparison reports the direction of change separately for accuracy and AUC. A small change does not imply a statistically meaningful difference.

With the default share, folds, knots and neighbor count, seeds 10, 42 and 381 all select multivariate linear regression for F1. The classification winner is KNN, logit and KNN respectively. The separate proposal to use 15 neighbors at a 40% threshold reflects the cost of missing a phishing URL. The student considered the holdout diagnostics when proposing this policy, so estimating its performance requires a fresh sample.

## Verification scope

`page-values.csv` and the real browser export contain 2,734 numeric values. Independent outputs include the same keys. `verify_results.py` checks every pairing, exact key sets and agreement to three significant digits; it separately checks all 84 λ=0 coefficients against their baseline values. Browser checks cover offline loading, no console errors, seed repeatability, lock/unlock, reset, threshold updates, every tuning-model option and mobile overflow. The verifier checks the numerical claims in the explanations and recommendations against the cleaned data, benchmark results and holdout scores. It also checks the activity hash and the row assignments used for replication. Raw-source metadata claims are checked against the codebook and audit rather than treated as fitted-model outputs.
