"""Run the bundled compiler with a private, on-demand Python 3.11 environment."""
import errno
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

PLUGIN = Path(__file__).resolve().parent
REQUIREMENTS = PLUGIN / "requirements.txt"
BUILDER = PLUGIN / "builder.py"
PYTHON = Path("Scripts", "python.exe") if os.name == "nt" else Path("bin", "python")

# Ask the new venv's pip to locate and parse its own configuration without
# running a pip command under unfiltered settings (e.g. global.log).
PIP_CONFIG = """
import json, os
from pip._internal.configuration import Configuration

config = Configuration(isolated=False)
if os.environ.get("PIP_CONFIG_FILE") != os.devnull:
    for _, paths in config.iter_config_files():
        for path in paths:
            if os.path.exists(path):
                with open(path, "rb"):
                    pass  # pip silently skips unreadable files
config.load()
print(json.dumps(dict(config.items())))
"""

# Check the exact pins and module files, including readers imported only by inspect.
CHECK = """
import sys
from importlib import import_module
from importlib.metadata import version
from pathlib import Path

if sys.prefix == sys.base_prefix or Path(sys.prefix) != Path(sys.argv[1]):
    sys.exit("Not the expected private environment")
for line in Path(sys.argv[2]).read_text(encoding="utf-8").splitlines():
    pin = line.partition("#")[0].strip()
    if pin:
        name, expected = pin.split("==")
        if version(name) != expected:
            sys.exit("Mismatched dependency: " + name)
        import_module({"PyYAML": "yaml", "python-docx": "docx"}.get(name, name.replace("-", "_")))
"""


def cache_directory(args):
    if sys.version_info[:2] != (3, 11):
        raise ValueError("Use a trusted host Python 3.11 installation with venv and ensurepip.")
    if sys.prefix != sys.base_prefix or (Path(sys.executable).parent.parent / "pyvenv.cfg").is_file():
        raise ValueError("Use the host Python 3.11 interpreter, not a virtual environment.")
    if not BUILDER.is_file():
        raise ValueError(f"Missing {BUILDER}; reinstall the plugin.")
    digest = hashlib.sha256(f"{sys.executable}\0{sys.version}\0".encode() + REQUIREMENTS.read_bytes())
    home = Path.home()
    if not home.is_absolute():
        raise ValueError("The host must provide an absolute user home directory.")
    cache = home.resolve() / ".cache" / "fabric-medallion" / digest.hexdigest()[:24]
    if cache.resolve() != cache or cache.is_relative_to(PLUGIN):
        raise ValueError(f"Expected a private cache outside the plugin: {cache}")
    if len(args) > 1 and args[0] != "schema":
        project = Path(args[1]).resolve()
        if cache.is_relative_to(project) or Path(sys.executable).is_relative_to(project):
            raise ValueError("The Python installation and cache must be outside the data project.")
    return cache


def ready(folder):
    python = folder / PYTHON
    config = folder / "pyvenv.cfg"
    if not python.is_file() or not os.access(python, os.X_OK) or not config.is_file():
        return False
    if b"include-system-site-packages = false" not in config.read_bytes().splitlines():
        return False
    try:
        check = subprocess.run([python, "-I", "-B", "-c", CHECK, folder, REQUIREMENTS],
                               cwd=PLUGIN, capture_output=True)
    except OSError as error:
        if error.errno not in (errno.ENOENT, errno.ENOEXEC):
            raise
        print(f"Incomplete compiler environment: {error}", file=sys.stderr)
        return False
    if check.returncode:
        reason = check.stderr.decode(errors="replace").strip().splitlines()
        print(f"Incomplete compiler environment: {reason[-1] if reason else check.returncode}", file=sys.stderr)
        return False
    return True


def pip_environment(python, env):
    selected = os.environ.get("PIP_CONFIG_FILE")
    if selected and selected != os.devnull:
        path = Path(selected).absolute()
        if not path.is_file():
            raise ValueError("PIP_CONFIG_FILE must point to a readable pip configuration file.")
        selected = str(path)

    # Keep configuration values (which may contain credentials) off the console.
    probe = subprocess.run([python, "-I", "-c", PIP_CONFIG], cwd=PLUGIN, capture_output=True,
                           env={**env, "PIP_CONFIG_FILE": selected} if selected else env)
    if probe.returncode:
        raise ValueError("Cannot read the host pip configuration. Check pip and PIP_CONFIG_FILE.")
    config = json.loads(probe.stdout)
    install = {**env, "PIP_CONFIG_FILE": os.devnull}
    for key in ("index-url", "extra-index-url", "no-index", "find-links", "trusted-host",
                "cert", "client-cert", "proxy", "retries", "timeout", "default-timeout", "require-hashes"):
        variable = "PIP_" + key.upper().replace("-", "_")
        value = os.environ.get(variable) or config.get("install." + key) or config.get("global." + key)
        if value:
            install[variable] = value
    return install


def provision(folder):
    env = {k: v for k, v in os.environ.items() if not k.startswith(("PIP_", "PYTHON", "VIRTUAL_ENV"))}
    print(f"Preparing the Fabric Medallion compiler in {folder}", file=sys.stderr)
    subprocess.run([sys.executable, "-I", "-S", "-m", "venv", folder],
                   cwd=PLUGIN, env=env, stdout=sys.stderr, check=True)
    install = pip_environment(folder / PYTHON, env)
    subprocess.run([folder / PYTHON, "-I", "-m", "pip", "--require-virtualenv",
                    "--disable-pip-version-check", "--no-input", "--no-cache-dir", "install", "--quiet",
                    "--only-binary=:all:", "--no-deps", "-r", REQUIREMENTS],
                   cwd=PLUGIN, env=install, stdout=sys.stderr, check=True)


def compiler_python(args):
    cache = cache_directory(args)
    cache.mkdir(mode=0o700, parents=True, exist_ok=True)
    markers = sorted(cache.glob("env-*/.ready"), key=lambda path: path.stat().st_mtime_ns, reverse=True)
    for marker in markers:
        folder = marker.parent
        if folder.resolve() == folder and marker.is_file() and ready(folder):
            return folder / PYTHON

    # Virtual environments are not relocatable. Build in a unique final location
    # and publish only after validation, even when two sessions start together.
    folder = Path(tempfile.mkdtemp(prefix="env-", dir=cache))
    try:
        provision(folder)
        if not ready(folder):
            raise ValueError("The new environment failed its dependency check.")
        (folder / ".ready").touch(exist_ok=False)
    except (OSError, ValueError, subprocess.CalledProcessError):
        shutil.rmtree(folder)
        raise
    return folder / PYTHON


def main(args):
    try:
        python = compiler_python(args)
        # Unlike -I, -E -s retains the trusted script directory for builder's src imports.
        return subprocess.run([python, "-E", "-s", "-B", BUILDER, *args]).returncode
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as error:
        print(f"BLOCKED: Fabric Medallion compiler setup: {error}\n"
              "Check Python 3.11 with venv/ensurepip, cache permissions and access to "
              "the approved package source. Retry after resolving the blocker.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
