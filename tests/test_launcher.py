import ensurepip
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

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
    env = dict(os.environ, USERPROFILE=str(home), HOME=str(home), PIP_NO_INDEX="1",
               PYTHONPATH=str(project), VIRTUAL_ENV=str(project / ".venv"),
               PIP_REQUIREMENT=str(extra), PIP_TARGET=str(project / "packages"))

    def launch(*args):
        return subprocess.run([sys._base_executable, "-I", "-S", plugin / "run.py", *args],
                              env=env, cwd=project, capture_output=True, timeout=90)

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
