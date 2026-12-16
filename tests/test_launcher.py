import ensurepip
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from zipfile import ZipFile

import pytest


@pytest.fixture
def installation(tmp_path):
    plugin = tmp_path / "installed plugin"
    project = tmp_path / "data project"
    home = tmp_path / "user"
    plugin.mkdir()
    project.mkdir()
    home.mkdir()
    shutil.copy(Path(__file__).resolve().parents[1] / "plugins" / "medallion" / "run.py", plugin)
    # Exercise real venv and pip offline with a standard-library-only compiler.
    (plugin / "requirements.txt").write_text("", encoding="utf-8")
    (plugin / "builder.py").write_text(
        "import json, sys, os, src\n"
        "print(json.dumps([sys.prefix, os.getcwd(), src.name, sys.argv[1:]]))\n"
        "sys.exit(3)\n", encoding="utf-8")
    (plugin / "src.py").write_text("name = 'installed'\n", encoding="utf-8")
    for name in ("builder.py", "src.py", "sitecustomize.py", "subprocess.py", "pip.py"):
        (project / name).write_text("raise SystemExit('executed a project module')\n", encoding="utf-8")
    extra = project / "requirements.txt"
    extra.write_text("not-a-plugin-dependency==0.0.0\n", encoding="utf-8")
    env = dict(os.environ, USERPROFILE=str(home), HOME=str(home), PIP_NO_INDEX="1", PIP_CONFIG_FILE="",
               PYTHONPATH=str(project), VIRTUAL_ENV=str(project / ".venv"),
               PIP_REQUIREMENT=str(extra), PIP_TARGET=str(project / "packages"))

    def launch(*args, **settings):
        return subprocess.run([sys._base_executable, "-I", "-S", plugin / "run.py", *args],
                              env=env | settings, cwd=project, capture_output=True, timeout=90)

    return launch, plugin, project, home


def test_first_use_reuse_and_repair(installation):
    launch, plugin, project, home = installation
    args = ["build", ".", "--design", "digest", "--decision", "review with spaces"]
    first = launch(*args)
    assert first.returncode == 3, first.stderr
    prefix, cwd, source, forwarded = json.loads(first.stdout)
    assert (Path(cwd), source, forwarded) == (project, "installed", args)
    folder = Path(prefix)
    assert folder.is_relative_to(home) and (folder / "pyvenv.cfg").is_file()
    assert not (project / "packages").exists()
    assert not (plugin / "__pycache__").exists()

    # Remove pip: a ready environment must not even invoke it.
    pip = next(folder.rglob("site-packages/pip"))
    pip.rename(pip.with_name("unused-pip"))
    again = launch(*args)
    assert (again.returncode, again.stdout, again.stderr) == (3, first.stdout, b"")

    (folder / "pyvenv.cfg").unlink()
    repaired = launch(*args)
    assert repaired.returncode == 3, repaired.stderr
    assert json.loads(repaired.stdout)[0] != prefix and pip.with_name("unused-pip").exists()


def test_changed_requirements_fail_closed_and_leave_previous_cache_usable(installation):
    launch, plugin, project, home = installation
    requirements = plugin / "requirements.txt"
    bundled = f"pip=={ensurepip.version()}\n"
    requirements.write_text(bundled, encoding="utf-8")
    first = launch("scan", str(project))
    assert first.returncode == 3, first.stderr
    requirements.write_text("unavailable-package==0.0.0\n", encoding="utf-8")
    failed = launch("scan", str(project))
    assert failed.returncode == 2 and not failed.stdout
    assert b"BLOCKED" in failed.stderr and b"unavailable-package" in failed.stderr
    assert len(list(home.rglob(".ready"))) == 1
    requirements.write_text(bundled, encoding="utf-8")
    restored = launch("scan", str(project))
    assert (restored.returncode, restored.stdout, restored.stderr) == (3, first.stdout, b"")


def test_refuse_project_cache_before_writing(installation):
    launch, _, _, home = installation
    failed = launch("scan", str(home))
    assert failed.returncode == 2 and not failed.stdout
    assert b"outside the data project" in failed.stderr and not list(home.iterdir())


@pytest.mark.parametrize("source", ["environment", "config"])
def test_offline_wheel_source_without_inheriting_install_options(installation, source):
    launch, plugin, project, home = installation
    wheels = home / "approved wheels"
    wheels.mkdir()
    with ZipFile(wheels / "sample_pin-1.0-py3-none-any.whl", "w") as wheel:
        info = "sample_pin-1.0.dist-info"
        wheel.writestr("sample_pin.py", "origin = 'wheel'\n")
        wheel.writestr(f"{info}/METADATA", "Metadata-Version: 2.1\nName: sample-pin\nVersion: 1.0\n")
        wheel.writestr(f"{info}/WHEEL", "Wheel-Version: 1.0\nRoot-Is-Purelib: true\nTag: py3-none-any\n")
        wheel.writestr(f"{info}/RECORD", "")
    (plugin / "requirements.txt").write_text("sample-pin==1.0\n", encoding="utf-8")
    config = home / ("pip/pip.ini" if os.name == "nt" else ".pip/pip.conf")
    settings = {"PIP_FIND_LINKS": wheels.as_uri()}
    if source == "config":
        config = home / "selected.ini"
        settings = {"PIP_CONFIG_FILE": str(config), "PIP_FIND_LINKS": "", "PIP_NO_INDEX": "",
                    "PIP_INDEX_URL": (home / "unused-index").as_uri(), "PIP_EXTRA_INDEX_URL": ""}
    config.parent.mkdir(exist_ok=True)
    config.write_text(
        "[global]\nno-index = true\n[install]\n"
        f"target = {project / 'packages'}\nrequirement = {project / 'requirements.txt'}\n"
        + (f"find-links = {wheels.as_uri()}\n" if source == "config" else ""), encoding="utf-8")
    result = launch("scan", str(project), **settings)
    assert result.returncode == 3, result.stderr
    assert b"unused-index" not in result.stderr
    assert list(Path(json.loads(result.stdout)[0]).rglob("site-packages/sample_pin.py"))
    assert not (project / "packages").exists()


def test_missing_selected_pip_config_blocks_setup(installation):
    launch, _, project, home = installation
    failed = launch("scan", str(project), PIP_CONFIG_FILE=str(home / "missing.ini"))
    assert failed.returncode == 2 and not failed.stdout
    assert b"PIP_CONFIG_FILE" in failed.stderr and not list(home.rglob(".ready"))
