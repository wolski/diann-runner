"""Pre-flight checks that run before Snakemake, so a doomed run fails in
seconds instead of after DIA-NN.

- :func:`check_images`: every container image the run will use is present
  (docker: local or pullable; apptainer: the SIF file exists).
- :func:`check_prolfqua_dataset`: the prolfquapp image used by ``prolfqua_qc``
  reads ``dataset.csv`` exactly as the QC step will, and no file or sample
  name is empty (WU355816 failed after an hour on an empty ``Name``).
"""

from __future__ import annotations

import shutil
import stat
import subprocess
import sys
from pathlib import Path

from loguru import logger

from diann_runner.request import DiannRunRequest
from diann_runner.snakemake_helpers import (
    detect_input_files,
    load_deploy_config,
    resolve_diann_docker_image,
    resolve_raw_converter_image,
)

DATASET_CHECK_SCRIPT = "prolfqua_dataset_check.sh"
DATASET_CHECK_LOG = "logs/prolfqua_dataset_check.log"


def required_images(request: DiannRunRequest, deploy: dict) -> list[str]:
    """Images the Snakefile will start for this request."""
    pipeline = request.params.pipeline
    images = [
        resolve_diann_docker_image(pipeline.diann_version, deploy),
        deploy["prolfquapp_image"],
    ]
    _, input_type, _ = detect_input_files(request.raw_file_dir)
    if input_type == "raw" and pipeline.raw_converter != "native":
        images.append(resolve_raw_converter_image(pipeline.raw_converter, deploy))
    return images


def _image_problem(image: str, runtime: str) -> str | None:
    """Return why ``image`` is unusable, or None if it is available."""
    if runtime == "apptainer":
        return None if Path(image).is_file() else f"SIF file not found: {image}"
    inspect = subprocess.run(
        ["docker", "image", "inspect", image], capture_output=True, text=True
    )
    if inspect.returncode == 0:
        return None
    # Registry images (ghcr.io/...) may simply not be pulled yet; local-only
    # tags (diann:X.Y.Z) fail here with "pull access denied".
    pull = subprocess.run(["docker", "pull", image], capture_output=True, text=True)
    if pull.returncode == 0:
        return None
    return f"docker image not available: {image}: {pull.stderr.strip()}"


def check_images(images: list[str], runtime: str) -> None:
    problems = [p for image in images if (p := _image_problem(image, runtime))]
    if problems:
        raise RuntimeError(
            "Pre-flight image check failed:\n  - " + "\n  - ".join(problems)
        )
    logger.info(f"Pre-flight: {len(images)} {runtime} images available")


def check_prolfqua_dataset(work_dir: Path, image: str, runtime: str) -> None:
    """Run the dataset check in the prolfquapp image; raise on failure.

    The script reads ``work_dir/dataset.csv`` and its output goes to
    ``work_dir/logs/prolfqua_dataset_check.log``.
    """
    script = work_dir / DATASET_CHECK_SCRIPT
    shutil.copyfile(Path(__file__).parent / "scripts" / DATASET_CHECK_SCRIPT, script)
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    log_path = work_dir / DATASET_CHECK_LOG
    log_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        sys.executable, "-m", "diann_runner.prolfquapp_docker",
        "--runtime", runtime, "--image", image, "--", f"./{DATASET_CHECK_SCRIPT}",
    ]
    result = subprocess.run(
        cmd, cwd=work_dir, capture_output=True, text=True
    )
    log_path.write_text(result.stdout + result.stderr)
    if result.returncode != 0:
        output = (result.stdout + result.stderr).strip()
        marker = output.find("dataset check failed")
        detail = output[marker:] if marker >= 0 else output[-2000:]
        raise ValueError(f"Pre-flight dataset check failed ({log_path}):\n{detail}")
    logger.info("Pre-flight: prolfquapp accepts dataset.csv")


def run_preflight(request: DiannRunRequest) -> None:
    """Check images, then the dataset; expects ``prepare_work_dir`` to have run."""
    deploy = load_deploy_config(request.work_dir, runtime_override=request.container_runtime)
    runtime = deploy["container_runtime"]
    check_images(required_images(request, deploy), runtime)
    check_prolfqua_dataset(request.work_dir, deploy["prolfquapp_image"], runtime)
