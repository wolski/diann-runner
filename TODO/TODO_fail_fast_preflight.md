# TODO: fail A386 workunits at the start, not after DIA-NN

Status 2026-12-02: options 2+3 implemented in `preflight.py`, called from `prepare.run_request()` after `prepare_work_dir()` and before Snakemake (not as a Snakemake rule: a rule would still let conversions start in parallel). The check runs `scripts/prolfqua_dataset_check.sh` in the configured prolfquapp image (2.9.0 unchanged), and that script calls the same `read_annotation(QC = TRUE, repeated = FALSE)` as `run_qc_preprocess`. Verified on r-038 with docker and apptainer: the WU355816 dataset fails in seconds, the fixed one passes. Open: `make_lock` + deploy; the prolfquapp upstream fix.

Goal: anything that will make a downstream step fail must be detected before DIA-NN starts. Today the input checks in `validate_request()` cover only raw files and FASTAs. Everything else surfaces after the expensive part has run.

## Trigger case: WU355816 (2026-12-02)

- 3 timsTOF files, project 44016, run by Tobias
- DIA-NN A+B, prozor and pmultiqc finished; job failed after 1 h 06 min at `prolfqua_qc` (prolfquapp 2.9.0)
- Error: `dplyr::select(): Selections can't have missing values` in `tidy_to_wide_config()`
- Cause: the autoQC row (`20261201_006_C44016_autoQC02dia_eoq.d.zip`) has an empty `Name`. prolfquapp uses `Name` as sample name, so one sample becomes NA
- prolfquapp fills empty names only on the shortening/duplicate path (`R6_AnnotationProcessor.R`, `set_sample_name`, line 363); here it returned early at line 349
- A large run would lose days, not an hour

## Known late failures to move forward

- Dataset annotation rejected by prolfquapp: empty `Name`, missing file or grouping column, `CONTROL` without both `C` and `T`
- prolfquapp image cannot read the DIA-NN version's output (2.2.8 vs DIA-NN 2.5+ parquet)
- Container image missing on the host ("pull access denied for diann", local-only images on r-038)
- pmultiqc environment crashes (`ps aux` decode, now fixed with `PYTHONUTF8=1`)

## Options

1. **Reimplement the dataset rules in Python** in `validate_request()` (`request.py`). Quick, no cross-repo change. Duplicates prolfquapp's rules, which will drift.
2. **Ask prolfquapp itself, first**: a Snakemake rule `prolfqua_dataset_check` that depends only on `dataset.csv` and runs `AnnotationProcessor$check_annotation()` + `read_annotation()` in the configured prolfquapp image; `run_diann_step_a` gets it as an input so DIA-NN cannot start before it passes. Needs a check-only entry point in prolfquapp (none of `prolfqua_dataset.sh`, `prolfqua_qc.sh` is one today). One source of truth, and it also checks that the image exists and starts.
3. **Snakemake dry-run plus image checks** in `run_request()` before the real run: `docker image inspect` for every image the DAG will use. Catches missing images only, not bad annotation.

Recommendation: 2 for annotation, plus the image check from 3. Option 1 only as a stopgap for the empty-`Name` case.

## Fix upstream regardless

- prolfquapp `set_sample_name()`: fill empty `Name` values (from `File`, or `"NA"` + `make.unique`) before the early return, or stop with "sample Name missing for: <files>"
- Then the pre-flight check reports a clear message instead of the dplyr error

## Open questions

- Should a QC-only failure still deliver the DIA-NN results (Snakemake `--keep-going`, workunit marked with a warning)? Separate from fail-fast, but it would have saved WU355816's results
- Pre-flight runs in the app-runner `process` step, after the `inputs` step has already copied the raws. Checking at dispatch time would also save the copy; is that worth a bfabric-app-runner change?

## Verification

- Unit test: `validate_request()` / check rule rejects a dataset with an empty `Name`
- Rerun WU355816's `dataset.csv` through the new check: fails in seconds with a readable message
- TEST instance: one workunit with a bad dataset fails before `run_diann_step_a` starts
