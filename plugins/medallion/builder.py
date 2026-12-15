"""Local contract compiler for the fabric-medallion Copilot plugin."""
import argparse
import subprocess
import sys
from pathlib import Path

import yaml
from pydantic import ValidationError

from src.contract import Contract, Oracle, Rules, Sources, design
from src.dev import Approval, Dev, Recheck, Run, Trust, authorize, bundle, prepare, verify
from src.evidence import dump, inspect, inventory
from src.render import build

MODELS = {m.__name__: m for m in (Contract, Sources, Rules, Oracle, Dev, Approval, Recheck, Trust, Run)}


def command():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("schema").add_argument("model", choices=MODELS)
    for action in ("scan", "inspect", "design", "build", "prepare", "authorize", "bundle", "verify"):
        cmd = commands.add_parser(action)
        cmd.add_argument("project", type=Path)
        if action == "inspect":
            cmd.add_argument("--file", required=True)
        if action == "build":
            cmd.add_argument("--design", required=True)
            cmd.add_argument("--decision", required=True)
        if action in ("prepare", "authorize", "bundle", "verify"):
            cmd.add_argument("--dev", required=True, type=Path)
        if action in ("authorize", "bundle", "verify"):
            cmd.add_argument("--approval", required=True, type=Path)
        if action in ("bundle", "verify"):
            cmd.add_argument("--recheck", required=True, type=Path)
        if action == "verify":
            cmd.add_argument("--run", type=Path, required=True)
    args = parser.parse_args()
    if args.action == "schema":
        return MODELS[args.model].model_json_schema()
    root = args.project.resolve(strict=True)
    if not root.is_dir():
        raise ValueError("Expected project directory")
    if args.action == "scan":
        return inventory(root)
    if args.action == "inspect":
        return inspect(root, args.file)
    ctx = design(root)
    if args.action == "design":
        return ctx[-1]
    if args.action == "build":
        return build(root, ctx, args.design, args.decision)
    dev = Dev.model_validate_json(args.dev.read_bytes())
    if args.action == "prepare":
        return prepare(root, ctx, dev)
    approval = Approval.model_validate_json(args.approval.read_bytes())
    if args.action == "authorize":
        authorize(prepare(root, ctx, dev), dev, approval)
        return {"status": "AUTHORIZED_NOT_RUN", "review_id": approval.review_id}
    recheck = Recheck.model_validate_json(args.recheck.read_bytes())
    if args.action == "bundle":
        return bundle(root, ctx, dev, approval, recheck)
    return verify(root, ctx, dev, approval, recheck, Run.model_validate_json(args.run.read_bytes()))


def exit_code(result):
    if not isinstance(result, dict):
        return 0
    if result.get("blocked") or result.get("status") in {"FAIL", "UNVERIFIED", "BLOCKED"}:
        return 2
    if result.get("status") in {"SIMULATED", "GENERATED_NOT_RUN", "NEEDS_DEV_APPROVAL",
                                "AUTHORIZED_NOT_RUN", "PREPARED_NOT_RUN"}:
        return 3
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        result = command()
        print(dump(result), end="")
        sys.exit(exit_code(result))
    except ValidationError as error:
        print(error.json(include_input=False, include_url=False), file=sys.stderr)
        sys.exit(2)
    except (OSError, ValueError, yaml.YAMLError, subprocess.CalledProcessError) as error:
        print(f"BLOCKED: {error}", file=sys.stderr)
        sys.exit(2)
