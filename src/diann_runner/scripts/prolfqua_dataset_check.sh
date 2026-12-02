#!/bin/bash
# Pre-flight: read dataset.csv the way prolfqua_qc.sh does and fail if a file
# or sample name is empty. Written into the work dir by diann_runner.preflight.
exec Rscript --vanilla -e '
ann <- prolfquapp::read_annotation(
  prolfquapp::read_table_data("dataset.csv"), QC = TRUE, repeated = FALSE
)
cols <- c(file = ann$atable$file_name, sample = ann$atable$sample_name)
problems <- character()
for (role in names(cols)) {
  values <- ann$annot[[cols[[role]]]]
  empty <- is.na(values) | !nzchar(trimws(values))
  if (any(empty)) {
    problems <- c(problems, sprintf(
      "%s name column \"%s\" is empty in dataset row(s) %s",
      role, cols[[role]], paste(which(empty), collapse = ", ")
    ))
  }
}
if (length(problems) > 0) {
  message("dataset check failed:\n  ", paste(problems, collapse = "\n  "))
  quit(save = "no", status = 1)
}
message("dataset check passed: ", nrow(ann$annot), " rows")
'
