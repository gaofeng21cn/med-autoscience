from __future__ import annotations

import json
import os
from pathlib import Path
import stat
import subprocess
import sys

import pytest

from med_autoscience.env_runner import (
    EnvironmentPreparationError,
    _PYTHON_DEP_CHECK_SCRIPT,
    prepare_environment,
)


def _run_dep_check(spec: str, installed_version: str) -> subprocess.CompletedProcess[str]:
    wrapper = (
        "import importlib.metadata, sys\n"
        "class _BlockPackaging:\n"
        "    def find_spec(self, fullname, path, target=None):\n"
        "        if fullname == 'packaging' or fullname.startswith('packaging.'):\n"
        "            raise ModuleNotFoundError('No module named packaging')\n"
        "sys.meta_path.insert(0, _BlockPackaging())\n"
        "installed = sys.argv[1]\n"
        "specs = sys.argv[2:]\n"
        "importlib.metadata.version = lambda name: installed\n"
        "sys.argv = ['check', *specs]\n"
        f"exec({repr(_PYTHON_DEP_CHECK_SCRIPT)}, {{'__name__': '__main__'}})\n"
    )
    return subprocess.run(
        [sys.executable, "-c", wrapper, installed_version, spec],
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.mark.parametrize(
    "spec,installed",
    [
        ("demo-pkg", "1.0.0"),
        ("demo-pkg[extra]", "1.0.0"),
        ("demo-pkg>=1.0", "1.0.0"),
        ("demo-pkg>=1.0,<2.0", "1.4.2"),
        ("demo-pkg==1.0", "1.0.0"),
        ("demo-pkg==1.2.*", "1.2.9"),
        ("demo-pkg!=2.0", "1.0.0"),
        ("demo-pkg>0.9", "1.0.0"),
        ("demo-pkg<=1.0", "1.0.0"),
        ("demo-pkg~=1.4", "1.9.3"),
        ("demo-pkg~=1.4.2", "1.4.9"),
    ],
)
def test_stdlib_fallback_accepts_satisfied_specifiers_without_packaging(spec: str, installed: str) -> None:
    proc = _run_dep_check(spec, installed)
    assert proc.returncode == 0, proc.stderr


@pytest.mark.parametrize(
    "spec,installed,expected_msg",
    [
        ("demo-pkg>=2.0", "1.0.0", "Unsatisfied dependency"),
        ("demo-pkg>=1.0,<2.0", "2.0.0", "Unsatisfied dependency"),
        ("demo-pkg==1.2.*", "1.3.0", "Unsatisfied dependency"),
        ("demo-pkg!=1.0", "1.0.0", "Unsatisfied dependency"),
        ("demo-pkg>1.0", "1.0.0", "Unsatisfied dependency"),
        ("demo-pkg<1.0", "1.0.0", "Unsatisfied dependency"),
        ("demo-pkg~=1.4", "2.0.0", "Unsatisfied dependency"),
        ("demo-pkg~=1.4.2", "1.5.0", "Unsatisfied dependency"),
        ("demo-pkg===1.0.0", "1.0.0", "packaging is required"),
        ("demo-pkg>=1.0; python_version >= '3.8'", "1.0.0", "packaging is required"),
        ("demo-pkg>=2.0rc1", "2.0.0", "packaging is required"),
        ("demo-pkg~=1", "1.0.0", "packaging is required"),
    ],
)
def test_stdlib_fallback_rejects_unsatisfied_or_complex_specifiers_without_packaging(
    spec: str, installed: str, expected_msg: str
) -> None:
    proc = _run_dep_check(spec, installed)
    assert proc.returncode != 0
    assert expected_msg in (proc.stderr + proc.stdout)


def test_prepare_environment_fails_when_packaging_missing_and_version_unsatisfied(tmp_path: Path) -> None:
    venv_bin = tmp_path / ".venv" / "bin"
    venv_bin.mkdir(parents=True)
    shim = venv_bin / "python"
    shim.write_text(
        f"#!{sys.executable}\n"
        "import importlib.metadata, sys\n"
        "if sys.argv[1:] == ['--version']:\n"
        "    print('Python 3.12.0')\n"
        "    raise SystemExit(0)\n"
        "class _BlockPackaging:\n"
        "    def find_spec(self, fullname, path, target=None):\n"
        "        if fullname == 'packaging' or fullname.startswith('packaging.'):\n"
        "            raise ModuleNotFoundError('No module named packaging')\n"
        "sys.meta_path.insert(0, _BlockPackaging())\n"
        "importlib.metadata.version = lambda name: '1.0.0'\n"
        "code = sys.argv[2]\n"
        "sys.argv = ['-c', *sys.argv[3:]]\n"
        "exec(code, {'__name__': '__main__'})\n",
        encoding="utf-8",
    )
    shim.chmod(shim.stat().st_mode | stat.S_IXUSR)

    req_file = tmp_path / "requirements.json"
    req_file.write_text(
        json.dumps(
            {
                "domain_id": "mas",
                "profile_id": "test-profile",
                "profiles": [
                    {
                        "profile_id": "test-profile",
                        "runtime_binaries": ["python"],
                        "language_packages": {"python": ["demo-pkg>=2.0"], "r": []},
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    with pytest.raises(EnvironmentPreparationError) as exc_info:
        prepare_environment(
            artifact_root=tmp_path,
            requirement_profile=req_file,
            profile="test-profile",
        )
    assert exc_info.value.code == "dependency_unavailable"
    assert "Unsatisfied dependency demo-pkg>=2.0" in str(exc_info.value)
