"""Tests for the pre-flight checks that run before Snakemake."""

import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from diann_runner import preflight
from tests.test_prepare import _make_request

DEPLOY = {
    "container_runtime": "docker",
    "diann_images": {"2.3.2": "diann:2.3.2"},
    "prolfquapp_image": "ghcr.io/prolfqua/prolfquapp:2.9.0",
    "thermoraw_image": "thermorawfileparser:2.0.0",
    "msconvert_docker": "pwiz",
}


def _completed(returncode, stdout="", stderr=""):
    return subprocess.CompletedProcess([], returncode, stdout, stderr)


class TestRequiredImages(unittest.TestCase):
    def _images(self, converter):
        with tempfile.TemporaryDirectory() as t:
            tmp = Path(t)
            req = _make_request(tmp, raw_dir=tmp / "raw", work_dir=tmp / "work")
            req.params.pipeline.raw_converter = converter
            return preflight.required_images(req, DEPLOY)

    def test_raw_with_converter_needs_converter_image(self):
        self.assertEqual(
            self._images("thermoraw"),
            ["diann:2.3.2", DEPLOY["prolfquapp_image"], "thermorawfileparser:2.0.0"],
        )

    def test_native_raw_needs_no_converter_image(self):
        self.assertEqual(self._images("native"), ["diann:2.3.2", DEPLOY["prolfquapp_image"]])


class TestCheckImages(unittest.TestCase):
    def test_apptainer_missing_sif_fails(self):
        with self.assertRaisesRegex(RuntimeError, "SIF file not found: /nope.sif"):
            preflight.check_images(["/nope.sif"], "apptainer")

    @mock.patch("diann_runner.preflight.subprocess.run")
    def test_docker_present_locally_does_not_pull(self, run):
        run.return_value = _completed(0)
        preflight.check_images(["diann:2.3.2"], "docker")
        run.assert_called_once()

    @mock.patch("diann_runner.preflight.subprocess.run")
    def test_docker_pullable_image_passes(self, run):
        run.side_effect = [_completed(1), _completed(0)]
        preflight.check_images(["ghcr.io/x:1"], "docker")
        self.assertEqual(run.call_args_list[1].args[0], ["docker", "pull", "ghcr.io/x:1"])

    @mock.patch("diann_runner.preflight.subprocess.run")
    def test_docker_missing_local_only_image_fails(self, run):
        run.side_effect = [_completed(1), _completed(1, stderr="pull access denied for diann")]
        with self.assertRaisesRegex(RuntimeError, "diann:9.9.9: pull access denied"):
            preflight.check_images(["diann:9.9.9"], "docker")


class TestCheckProlfquaDataset(unittest.TestCase):
    @mock.patch("diann_runner.preflight.subprocess.run")
    def test_failure_reports_check_message_and_writes_log(self, run):
        run.return_value = _completed(
            1, stderr='WARN noise\ndataset check failed:\n  sample name column "Name" is empty in dataset row(s) 1\n'
        )
        with tempfile.TemporaryDirectory() as t:
            work = Path(t)
            with self.assertRaisesRegex(ValueError, r'"Name" is empty in dataset row\(s\) 1') as ctx:
                preflight.check_prolfqua_dataset(work, "img", "docker")
            self.assertNotIn("WARN noise", str(ctx.exception))
            script = work / preflight.DATASET_CHECK_SCRIPT
            self.assertTrue(os.access(script, os.X_OK))
            self.assertIn("dataset check failed", (work / preflight.DATASET_CHECK_LOG).read_text())
            cmd = run.call_args.args[0]
            self.assertEqual(cmd[-1], f"./{preflight.DATASET_CHECK_SCRIPT}")
            self.assertEqual(run.call_args.kwargs["cwd"], work)

    @mock.patch("diann_runner.preflight.subprocess.run")
    def test_success_passes(self, run):
        run.return_value = _completed(0, stderr="dataset check passed: 3 rows\n")
        with tempfile.TemporaryDirectory() as t:
            preflight.check_prolfqua_dataset(Path(t), "img", "docker")


if __name__ == "__main__":
    unittest.main()
