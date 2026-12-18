#!/usr/bin/env Rscript
# Independent base-R replication of the offline teaching lab.
# Run from the project root: Rscript scripts/replication.R
# This script does not execute JavaScript or Python and requires no packages.
# It loads the page's exported row partition and fold assignments exactly.

options(warn = 1)

assert <- function(condition, message) {
  if (!isTRUE(condition)) stop(message, call. = FALSE)
}

# Sequential double-precision sums preserve deterministic distance ties when
# discrete predictors are centered and scaled. Descriptive SD below is sample
# SD; model preprocessing always uses population SD.
ordered_mean <- function(x) {
  total <- 0
  for (v in x) total <- total + v
  total / length(x)
}
population_sd <- function(x) {
  center <- ordered_mean(x)
  sqrt(ordered_mean((x - center)^2))
}
ordered_matvec <- function(X, beta) {
  # BLAS can choose different accumulation paths across rows. This explicit
  # order ensures identical feature rows have exactly equal prediction scores,
  # which matters to AUC's exact-tie midrank definition.
  value <- numeric(nrow(X))
  for (j in seq_len(ncol(X))) value <- value + X[, j] * beta[j]
  value
}
quantile7 <- function(x, p) {
  x <- sort(x)
  h <- (length(x) - 1) * p
  lo <- floor(h)
  x[lo + 1L] + (h - lo) * (x[min(lo + 2L, length(x))] - x[lo + 1L])
}

configs <- list(
  f1 = list(target = "lap_duration", numeric = c("lap_number", "tyre_age")),
  cyber = list(target = "phishing", numeric = c(
    "host_length", "subdomains", "host_digit_count", "host_hyphen_count"))
)
lambda_grid <- c(0, 0.0001, 0.001, 0.01, 0.1, 1, 10)
k_grid <- c(3L, 5L, 9L, 15L, 25L, 41L)
knot_grid <- 1:5
data <- lapply(names(configs), function(task) {
  path <- file.path("data", "cleaned", paste0(task, ".csv"))
  assert(file.exists(path), paste("Missing cleaned data:", path))
  rows <- read.csv(path, stringsAsFactors = FALSE, check.names = FALSE)
  required <- c("row_id", configs[[task]]$numeric, configs[[task]]$target,
                if (task == "f1") c("compound", "team_name"))
  assert(all(required %in% names(rows)), paste("Missing columns in", path))
  assert(!anyNA(rows[required]), paste("Missing values in", path))
  assert(!anyDuplicated(rows$row_id), paste("Duplicate row_id in", path))
  rows[order(rows$row_id), , drop = FALSE]
})
names(data) <- names(configs)
assert(all(data$cyber$phishing %in% c(0, 1)), "Cyber outcome must be 0/1.")
teams <- sort(unique(data$f1$team_name), method = "radix")

partition_path <- file.path("verification", "partitions.csv")
assert(file.exists(partition_path),
       "Export the page partition to verification/partitions.csv first.")
partition_rows <- read.csv(partition_path, stringsAsFactors = FALSE)
assert(all(c("task", "row_id", "partition", "fold") %in% names(partition_rows)),
       "Partition must have task,row_id,partition,fold columns.")
partitions <- lapply(names(configs), function(task) {
  rows <- data[[task]]
  p <- partition_rows[partition_rows$task == task, , drop = FALSE]
  assert(nrow(p) == nrow(rows) && !anyDuplicated(p$row_id) &&
           setequal(p$row_id, rows$row_id), paste("Partition row mismatch:", task))
  p <- p[match(rows$row_id, p$row_id), , drop = FALSE]
  assert(all(p$partition %in% c("training", "holdout")),
         paste("Unknown partition label:", task))
  train <- which(p$partition == "training")
  test <- which(p$partition == "holdout")
  folds <- sort(unique(p$fold[train]))
  assert(length(train) > 0 && length(test) > 0 && !anyNA(folds),
         paste("Empty partition or missing training fold:", task))
  assert(identical(as.integer(folds), seq.int(0L, length(folds) - 1L)),
         paste("Training folds must be consecutive zero-based integers:", task))
  list(train = train, test = test, fold = p$fold, k = length(folds))
})
names(partitions) <- names(configs)

# Reconstruct the declared features, including the exact constrained cubic
# spline basis. Its boundaries and interior quantiles belong to training data.
raw_features <- function(rows, prep, task) {
  if (!is.null(prep$degree)) {
    z <- (rows$lap_number - prep$center) / prep$scale
    return(outer(z, seq_len(prep$degree), `^`))
  }
  if (prep$kind == "spline") {
    z <- (rows$lap_number - prep$center) / prep$scale
    knots <- prep$knots
    last <- tail(knots, 1L)
    reference <- knots[length(knots) - 1L]
    cubic_term <- function(a) {
      (pmax(0, z - a)^3 - pmax(0, z - last)^3) / (last - a)
    }
    reference_term <- cubic_term(reference)
    constrained <- vapply(knots[seq_len(length(knots) - 2L)],
                          function(a) cubic_term(a) - reference_term,
                          numeric(nrow(rows)))
    return(cbind(z, constrained))
  }
  raw <- as.matrix(rows[configs[[task]]$numeric])
  if (task == "f1") {
    indicators <- vapply(teams[-1L], function(team) as.numeric(rows$team_name == team),
                         numeric(nrow(rows)))
    raw <- cbind(raw, as.numeric(rows$compound == "SOFT"), indicators)
  }
  raw
}

preprocess <- function(rows, spec, task) {
  prep <- list(kind = spec$id, degree = spec$degree, center = 0, scale = 1,
               knots = numeric(0))
  if (!is.null(spec$degree) || spec$id == "spline") {
    x <- rows$lap_number
    prep$center <- ordered_mean(x)
    prep$scale <- population_sd(x)
    if (prep$scale == 0) prep$scale <- 1
    z <- (x - prep$center) / prep$scale
    if (spec$id == "spline") {
      prep$knots <- c(min(z), vapply(seq_len(spec$knots) / (spec$knots + 1),
                                    function(p) quantile7(z, p), numeric(1)), max(z))
      assert(all(diff(prep$knots) > 0), "Spline requires distinct ordered knots.")
    }
  }
  raw <- raw_features(rows, prep, task)
  prep$means <- apply(raw, 2, ordered_mean)
  prep$scales <- apply(raw, 2, population_sd)
  prep$scales[prep$scales == 0] <- 1
  prep
}

design <- function(rows, prep, task) {
  raw <- raw_features(rows, prep, task)
  cbind(1, sweep(sweep(raw, 2, prep$means, `-`), 2, prep$scales, `/`))
}

# The weighted quadratic has objective beta'A beta/2 - b'beta plus
# lambda*sum(beta[-1]^2) or lambda*sum(abs(beta[-1])). Intercept is exempt.
weighted_quadratic <- function(X, y, weights) {
  n <- nrow(X)
  list(A = crossprod(X, X * weights) / n,
       b = drop(crossprod(X, y * weights)) / n)
}
solve_quadratic <- function(A, b, penalty, lambda, start = NULL) {
  if (lambda == 0 || penalty == "none") return(drop(solve(A, b)))
  if (penalty == "ridge") {
    diag(A)[-1L] <- diag(A)[-1L] + 2 * lambda
    return(drop(solve(A, b)))
  }
  assert(penalty == "lasso", "Unknown coefficient penalty.")
  beta <- if (is.null(start)) numeric(length(b)) else start
  for (iteration in seq_len(20000L)) {
    change <- 0
    for (j in seq_along(beta)) {
      partial <- b[j] - sum(A[j, -j] * beta[-j])
      next_beta <- if (j == 1L) partial / A[j, j] else
        sign(partial) * max(0, abs(partial) - lambda) / A[j, j]
      change <- max(change, abs(next_beta - beta[j]))
      beta[j] <- next_beta
    }
    if (change < 1e-10) return(beta)
  }
  stop("Lasso coordinate descent did not converge.", call. = FALSE)
}

# Gaussian/LPM cost is MSE + lambda*penalty. Binary cost is mean Bernoulli
# negative log likelihood + lambda*penalty, using pnorm/dnorm for probit.
fit_model <- function(rows, spec, task) {
  prep <- preprocess(rows, spec, task)
  X <- design(rows, prep, task)
  y <- rows[[configs[[task]]$target]]
  model <- list(spec = spec, task = task, prep = prep)
  if (spec$id == "knn") {
    model$X <- X
    model$y <- y
    model$ids <- rows$row_id
    return(model)
  }
  lambda <- if (is.null(spec$lambda)) 0 else spec$lambda
  penalty <- if (is.null(spec$penalty)) "none" else spec$penalty
  if (!(spec$id %in% c("logit", "probit"))) {
    q <- weighted_quadratic(X, y, rep(2, length(y)))
    model$beta <- solve_quadratic(q$A, q$b, penalty, lambda)
    return(model)
  }
  probit <- spec$id == "probit"
  link <- if (probit) pnorm else plogis
  objective <- function(beta) {
    probability <- pmax(1e-15, pmin(1 - 1e-15, link(ordered_matvec(X, beta))))
    mean(-y * log(probability) - (1 - y) * log(1 - probability)) +
      lambda * sum(if (penalty == "lasso") abs(beta[-1L]) else beta[-1L]^2)
  }
  beta <- numeric(ncol(X))
  beta[1L] <- if (probit) 0 else qlogis(mean(y))
  cost <- objective(beta)
  converged <- FALSE
  for (iteration in seq_len(200L)) {
    eta <- ordered_matvec(X, beta)
    mu <- pmax(1e-12, pmin(1 - 1e-12, link(eta)))
    derivative <- if (probit) pmax(1e-12, dnorm(eta)) else mu * (1 - mu)
    weights <- pmax(1e-10, derivative^2 / (mu * (1 - mu)))
    adjusted <- eta + (y - mu) / derivative
    q <- weighted_quadratic(X, adjusted, weights)
    next_beta <- solve_quadratic(q$A, q$b, penalty, lambda, beta)
    alpha <- 1
    candidate <- next_beta
    next_cost <- objective(candidate)
    for (line_search in seq_len(30L)) {
      if (next_cost <= cost + 1e-12) break
      alpha <- alpha / 2
      candidate <- beta + alpha * (next_beta - beta)
      next_cost <- objective(candidate)
    }
    delta <- max(abs(beta - candidate))
    beta <- candidate
    cost <- next_cost
    if (delta < 1e-8) {
      converged <- TRUE
      break
    }
  }
  assert(converged, paste(spec$id, "failed to converge."))
  model$beta <- beta
  model
}

# Cache cumulative neighbor outcomes once per split; all six k values reuse
# these distances. Self is included for training predictions. Squared-distance
# differences below the declared 1e-10 resolution are tied by numeric row_id.
neighbor_cache <- new.env(parent = emptyenv())
neighbor_predictions <- function(model, rows, cache_key) {
  if (!exists(cache_key, envir = neighbor_cache, inherits = FALSE)) {
    query <- design(rows, model$prep, model$task)
    max_k <- min(max(k_grid), nrow(model$X))
    cumulative <- matrix(NA_real_, nrow(query), max_k)
    for (i in seq_len(nrow(query))) {
      distances <- numeric(nrow(model$X))
      for (j in seq.int(2L, ncol(query))) {
        distances <- distances + (query[i, j] - model$X[, j])^2
      }
      distances <- floor(distances * 1e10 + 0.5)
      nearest <- order(distances, model$ids, method = "radix")[seq_len(max_k)]
      # cumsum is not used because its extended precision can differ from
      # the page's sequential double sum; this also makes tie audits simple.
      total <- 0
      for (k in seq_len(max_k)) {
        total <- total + model$y[nearest[k]]
        cumulative[i, k] <- total / k
      }
    }
    assign(cache_key, cumulative, envir = neighbor_cache)
  }
  cached <- get(cache_key, envir = neighbor_cache, inherits = FALSE)
  cached[, min(model$spec$k, ncol(cached))]
}

predict_model <- function(model, rows, cache_key) {
  if (model$spec$id == "knn") return(neighbor_predictions(model, rows, cache_key))
  eta <- ordered_matvec(design(rows, model$prep, model$task), model$beta)
  if (model$spec$id == "logit") plogis(eta) else
    if (model$spec$id == "probit") pnorm(eta) else eta
}

# Benchmark accuracy uses >= 0.5. AUC uses unrounded scores with exact midranks for
# ties, including unbounded LPM scores. Fold errors are averaged equally.
auc <- function(y, scores) {
  positives <- sum(y == 1)
  negatives <- sum(y == 0)
  if (positives == 0 || negatives == 0) return(NaN)
  (sum(rank(scores, ties.method = "average")[y == 1]) -
     positives * (positives + 1) / 2) / (positives * negatives)
}
metrics <- function(rows, prediction, task, threshold = 0.5) {
  y <- rows[[configs[[task]]$target]]
  if (task == "f1") return(c(rmse = sqrt(mean((y - prediction)^2))))
  positive <- prediction >= threshold
  tn <- sum(y == 0 & !positive)
  fp <- sum(y == 0 & positive)
  fn <- sum(y == 1 & !positive)
  tp <- sum(y == 1 & positive)
  c(accuracy = (tp + tn) / length(y), auc = auc(y, prediction),
    tn = tn, fp = fp, fn = fn, tp = tp,
    sensitivity = tp / (tp + fn), specificity = tn / (tn + fp),
    outside = sum(prediction < 0 | prediction > 1))
}

evaluation_cache <- new.env(parent = emptyenv())
evaluate <- function(task, spec) {
  lambda <- if (is.null(spec$lambda)) 0 else spec$lambda
  penalty <- if (lambda == 0) "none" else spec$penalty
  key <- paste(task, spec$id, spec$degree, spec$knots, spec$k, penalty, lambda,
               sep = ":", collapse = "")
  if (exists(key, envir = evaluation_cache, inherits = FALSE)) {
    result <- get(key, envir = evaluation_cache, inherits = FALSE)
    result$spec <- spec
    return(result)
  }
  rows <- data[[task]]
  part <- partitions[[task]]
  training <- rows[part$train, , drop = FALSE]
  holdout <- rows[part$test, , drop = FALSE]
  model <- fit_model(training, spec, task)
  fold_metrics <- lapply(seq.int(0L, part$k - 1L), function(fold) {
    fit_rows <- rows[part$train[part$fold[part$train] != fold], , drop = FALSE]
    validation <- rows[part$train[part$fold[part$train] == fold], , drop = FALSE]
    fit <- fit_model(fit_rows, spec, task)
    prediction <- predict_model(fit, validation, paste(task, "fold", fold, sep = ":"))
    metrics(validation, prediction, task)
  })
  primary <- if (task == "f1") "rmse" else c("accuracy", "auc")
  cv <- vapply(primary, function(metric) mean(vapply(fold_metrics, `[[`,
                                                  numeric(1), metric)), numeric(1))
  result <- list(spec = spec, model = model,
                 train = metrics(training, predict_model(model, training,
                                 paste(task, "full:train", sep = ":")), task),
                 cv = cv,
                 test = metrics(holdout, predict_model(model, holdout,
                                paste(task, "full:test", sep = ":")), task))
  assign(key, result, envir = evaluation_cache)
  result
}

specifications <- function(task) {
  if (task == "f1") c(lapply(1:4, function(degree) list(
    id = paste0("poly", degree), degree = degree)),
    list(list(id = "spline", knots = 3L), list(id = "linear"), list(id = "knn", k = 15L)))
  else list(list(id = "lpm"), list(id = "logit"), list(id = "probit"), list(id = "knn", k = 15L))
}
best_result <- function(path, task) {
  best <- path[[1L]]
  for (candidate in path[-1L]) {
    better <- if (task == "f1") candidate$cv[["rmse"]] < best$cv[["rmse"]] - 1e-10 else
      candidate$cv[["accuracy"]] > best$cv[["accuracy"]] + 1e-10
    if (better) best <- candidate
  }
  best
}

# Use the same flat numeric report keys as the page, including every tuning
# grid point, selected tuning value, standardized coefficient, and raw knot.
report <- new.env(parent = emptyenv())
put <- function(key, value) {
  if (is.finite(value)) assign(key, as.numeric(value), envir = report)
}
add_result <- function(prefix, result) {
  for (split in c("train", "cv", "test")) {
    for (metric in names(result[[split]])) {
      put(paste(prefix, split, metric, sep = "."), result[[split]][[metric]])
    }
  }
  if (!is.null(result$model$beta)) {
    for (i in seq_along(result$model$beta))
      put(paste(prefix, "beta", i - 1L, sep = "."), result$model$beta[i])
  }
  prep <- result$model$prep
  for (i in seq_along(prep$knots))
    put(paste(prefix, "knot", i - 1L, sep = "."), prep$knots[i] * prep$scale + prep$center)
}

# Recreate the Parts 1 and 5 frequency tables and histogram counts from each CSV.
distribution_tables <- function(task, rows) {
  categories <- if (task == "f1") c("compound", "team_name") else "phishing"
  for (name in categories) {
    labels <- sort(unique(as.character(rows[[name]])), method = "radix")
    counts <- as.integer(table(factor(rows[[name]], levels = labels)))
    shares <- counts / nrow(rows)
    for (i in seq_along(labels)) {
      prefix <- paste(task, "frequency", name, gsub(" ", "_", labels[i], fixed = TRUE), sep = ".")
      put(paste0(prefix, ".count"), counts[i])
      put(paste0(prefix, ".share"), shares[i])
    }
    cat(sprintf("\n%s / %s\n", task, name))
    print(data.frame(category = labels, count = counts, share = sprintf("%.2f%%", 100 * shares)),
          row.names = FALSE)
  }

  variables <- configs[[task]]$numeric
  if (task == "f1") variables <- c(variables, configs[[task]]$target)
  for (name in variables) {
    x <- rows[[name]]
    low <- min(x)
    high <- max(x)
    n_bins <- min(14L, max(3L, length(unique(x))))
    width <- (if (low == high) 1 else high - low) / n_bins
    # Use left-closed bins, placing the largest value in the final bin.
    index <- 1L + pmin(n_bins - 1L, floor((x - low) / width))
    edges <- low + (0:n_bins) * width
    edges[n_bins + 1L] <- high
    bins <- data.frame(lower = head(edges, -1L), upper = tail(edges, -1L),
                       count = tabulate(index, nbins = n_bins))
    if (task == "cyber") {
      # Class-specific counts reuse the pooled edges, including zero-count bins.
      bins$legitimate <- tabulate(index[rows$phishing == 0], nbins = n_bins)
      bins$phishing <- tabulate(index[rows$phishing == 1], nbins = n_bins)
      assert(all(bins$legitimate + bins$phishing == bins$count), "Class totals differ.")
    }
    assert(sum(bins$count) == nrow(rows), "Histogram does not cover every row.")
    for (i in seq_len(n_bins)) for (field in names(bins)) {
      put(paste(task, "histogram", name, i - 1L, field, sep = "."), bins[[field]][i])
    }
    cat(sprintf("\n%s / %s  [lower, upper), maximum included in last bin\n", task, name))
    print(bins, row.names = FALSE, digits = 9)
  }
}

for (task in names(configs)) {
  distribution_tables(task, data[[task]])
  if (task == "cyber") {
    # Part 5 counts hostnames with both feature counts equal to zero.
    phish <- subset(data[[task]], phishing == 1)
    neither <- with(phish, host_digit_count == 0 & host_hyphen_count == 0)
    cat(sprintf("Phishing hostnames with neither digits nor hyphens: %d of %d (%.1f%%)\n",
                sum(neither), length(neither), 100 * mean(neither)))
  }
  cat(sprintf("%s: %d rows, %d training, %d holdout, %d folds\n", task,
              nrow(data[[task]]), length(partitions[[task]]$train),
              length(partitions[[task]]$test), partitions[[task]]$k))
  columns <- c(configs[[task]]$numeric, configs[[task]]$target)
  for (column in columns) {
    x <- data[[task]][[column]]
    descriptive <- c(mean = mean(x), median = quantile7(x, 0.5), sd = sd(x),
                     min = min(x), max = max(x))
    for (statistic in names(descriptive))
      put(paste(task, "describe", column, statistic, sep = "."), descriptive[[statistic]])
  }
  for (a in columns) for (b in columns)
    put(paste(task, "correlation", a, b, sep = "."), cor(data[[task]][[a]], data[[task]][[b]]))
  put(paste(task, "rows.train", sep = "."), length(partitions[[task]]$train))
  put(paste(task, "rows.test", sep = "."), length(partitions[[task]]$test))
  benchmark <- lapply(specifications(task), function(spec) evaluate(task, spec))
  for (result in benchmark)
    add_result(paste(task, "benchmark", result$spec$id, sep = "."), result)
  selected <- best_result(benchmark, task)
  cat(sprintf("  benchmark selected %s; CV %s = %.12g\n", selected$spec$id,
              if (task == "f1") "RMSE" else "accuracy", selected$cv[1L]))
  for (base in benchmark) {
    id <- base$spec$id
    if (task == "cyber" && id == "knn") {
      # Part 7 diagnostics only. Keep 50% for benchmark selection and tuning.
      holdout <- data[[task]][partitions[[task]]$test, , drop = FALSE]
      scores <- predict_model(base$model, holdout, paste(task, "full:test", sep = ":"))
      for (cutoff in c(0.5, 0.4)) {
        m <- metrics(holdout, scores, task, threshold = cutoff)
        cat(sprintf(paste0("KNN holdout at %.0f%%: TP %d, FP %d, FN %d, TN %d, ",
                           "sensitivity %.2f%%, specificity %.2f%%, accuracy %.2f%%\n"),
                    100 * cutoff, m["tp"], m["fp"], m["fn"], m["tn"],
                    100 * m["sensitivity"], 100 * m["specificity"], 100 * m["accuracy"]))
      }
    }
    tuning_names <- if (id %in% c("knn", "spline")) "complexity" else c("ridge", "lasso")
    for (tuning_name in tuning_names) {
      grid <- if (id == "knn") k_grid else if (id == "spline") knot_grid else lambda_grid
      path <- lapply(grid, function(value) {
        spec <- base$spec
        if (id == "knn") spec$k <- value else if (id == "spline") spec$knots <- value else {
          spec$penalty <- tuning_name
          spec$lambda <- value
        }
        result <- evaluate(task, spec)
        result$value <- value
        result
      })
      for (i in seq_along(path))
        add_result(paste(task, "tuning", id, tuning_name, i - 1L, sep = "."), path[[i]])
      selected <- best_result(path, task)
      prefix <- paste(task, "tuned", id, tuning_name, sep = ".")
      put(paste(prefix, "value", sep = "."), selected$value)
      add_result(prefix, selected)
    }
  }
  cat("  benchmark and all tuning paths completed\n")
}

keys <- sort(ls(report, all.names = TRUE))
values <- vapply(keys, get, numeric(1), envir = report, inherits = FALSE)
output <- data.frame(key = keys, value = unname(values), stringsAsFactors = FALSE)

# The zero-penalty path must reproduce every benchmark coefficient exactly.
zero_keys <- grep("[.]tuning[.][^.]+[.](ridge|lasso)[.]0[.]beta[.]",
                  output$key, value = TRUE)
base_keys <- vapply(strsplit(zero_keys, ".", fixed = TRUE), function(parts)
  paste(parts[1L], "benchmark", parts[3L], "beta", parts[7L], sep = "."), character(1))
assert(all(base_keys %in% output$key), "Missing lambda-zero benchmark coefficient.")
zero_difference <- output$value[match(zero_keys, output$key)] -
  output$value[match(base_keys, output$key)]
assert(all(zero_difference == 0), "Lambda zero changed an unregularized coefficient.")
cat(sprintf("Lambda-zero identity: %d coefficients; largest difference %.3g\n",
            length(zero_keys), max(abs(zero_difference))))

dir.create("verification", showWarnings = FALSE)
output_path <- file.path("verification", "r-values.csv")
write.table(output, output_path, sep = ",", row.names = FALSE, col.names = TRUE,
            quote = TRUE, na = "", fileEncoding = "UTF-8")
cat(sprintf("Wrote %d independent values to %s\n", nrow(output), output_path))

# Compare all exported values. A relative tolerance of 0.0005 is stricter
# than three significant digits throughout each decimal decade. Values near
# zero use a 1e-8 absolute floor so machine rounding is not a false failure.
page_path <- file.path("verification", "page-values.csv")
assert(file.exists(page_path), "Missing verification/page-values.csv for comparison.")
page <- read.csv(page_path, stringsAsFactors = FALSE)
assert(all(c("key", "value") %in% names(page)), "Invalid page-values.csv schema.")
missing_r <- setdiff(page$key, output$key)
missing_page <- setdiff(output$key, page$key)
comparison <- merge(page, output, by = "key", suffixes = c(".page", ".r"), sort = TRUE)
comparison$difference <- comparison$value.r - comparison$value.page
comparison$tolerance <- pmax(1e-8, 0.0005 * abs(comparison$value.page))
comparison$pass <- is.finite(comparison$difference) &
  abs(comparison$difference) <= comparison$tolerance
comparison$three_significant_digits <-
  signif(comparison$value.page, 3) == signif(comparison$value.r, 3)
write.csv(comparison, file.path("verification", "r-comparison.csv"), row.names = FALSE)
print(head(comparison[order(abs(comparison$difference), decreasing = TRUE), ], 10L),
      row.names = FALSE, digits = 10)
failed <- comparison[!comparison$pass, , drop = FALSE]
cat(sprintf("Comparison: %d/%d pass; %d missing R keys; %d extra R keys\n",
            sum(comparison$pass), nrow(comparison), length(missing_r), length(missing_page)))
cat(sprintf("Largest absolute difference: %.12g\n", max(abs(comparison$difference))))
cat(sprintf("Equal after rounding to three significant digits: %d/%d\n",
            sum(comparison$three_significant_digits), nrow(comparison)))
if (length(missing_r)) cat("Missing R keys:", paste(missing_r, collapse = ", "), "\n")
if (length(missing_page)) cat("Extra R keys:", paste(missing_page, collapse = ", "), "\n")
if (nrow(failed)) print(failed, row.names = FALSE, digits = 12)
assert(nrow(failed) == 0 && length(missing_r) == 0 && length(missing_page) == 0,
       "R replication failed comparison; inspect the differences above.")
assert(all(comparison$three_significant_digits),
       "Some values round differently to three significant digits.")
cat("PASS: all coefficients, errors, tuning results, and descriptive values agree.\n")
