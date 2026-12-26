#!/usr/bin/env python3
"""Create a standalone, sanitized public release tree from a committed ref."""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path, PurePosixPath


ROOT_FILES = {
    ".dockerignore",
    ".env.example",
    ".gitattributes",
    ".gitignore",
    "Dockerfile",
    "deploy.sh",
    "docker-compose.coros-auth.yml",
    "docker-compose.netdata.yml",
    "docker-compose.yml",
    "netdata/coros-relay.conf",
    "pytest.ini",
    "requirements-dev.txt",
}
DIRECTORIES = ("scripts/", "tests/")
DATA_FILES = {"data/fits/.gitkeep", "data/state/.gitkeep"}
PRIVATE_TESTS = {"tests/test_intervals_to_coros_poc.py"}
OVERLAYS = {
    "public/README.md": "README.md",
    "public/AGENTS.md": "AGENTS.md",
    "public/SECURITY.md": "SECURITY.md",
    "public/LICENSE": "LICENSE",
    "public/THIRD_PARTY_NOTICES.md": "THIRD_PARTY_NOTICES.md",
}
OVERLAY_DIRECTORIES = {"public/docs/": "docs/"}
SIGNATURES = (
    re.compile(rb"-----BEGIN(?: [A-Z]+)? PRIVATE KEY-----"),
    re.compile(rb"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b"),
    re.compile(rb"\bgh[pousr]_[A-Za-z0-9_]{20,}\b"),
    re.compile(rb"\bxox[baprs]-[A-Za-z0-9-]{10,}\b"),
)
EMAIL = re.compile(rb"\b[A-Za-z0-9._%+-]+@([A-Za-z0-9.-]+\.[A-Za-z]{2,})\b")
PRIVATE_MARKERS = (
    re.compile(b"_".join((b"RELAY", b"DEPLOY", b"TARGET")), re.IGNORECASE),
    re.compile(rb"/home/[A-Za-z0-9_.-]+", re.IGNORECASE),
    re.compile(rb"[A-Za-z]:\\Users\\[A-Za-z0-9_.-]+", re.IGNORECASE),
    re.compile(rb"wsl\.localhost", re.IGNORECASE),
    re.compile(b" ".join((b"production", b"server")), re.IGNORECASE),
)
FORBIDDEN_SUFFIXES = {".fit", ".db", ".sqlite", ".sqlite3"}
SAFE_EMAIL_DOMAINS = {b"example.com", b"example.invalid", b"example.test"}


class ExportError(ValueError):
    pass


def git(root: Path, *args: str, text: bool = True):
    return subprocess.run(
        ["git", *args],
        cwd=root,
        text=text,
        capture_output=True,
        check=False,
    )


def committed_ref(root: Path, ref: str) -> str:
    result = git(root, "rev-parse", "--verify", f"{ref}^{{commit}}")
    if result.returncode:
        raise ExportError("invalid_source_ref")
    return result.stdout.strip()


def release_ref(root: Path, ref: str) -> str:
    if not re.fullmatch(r"public-v[0-9]+(?:\.[0-9]+){0,2}(?:[-+][A-Za-z0-9.-]+)?", ref):
        raise ExportError("invalid_release_tag")
    tag = git(root, "show-ref", "--verify", "--quiet", f"refs/tags/{ref}")
    if tag.returncode:
        raise ExportError("invalid_release_tag")
    return committed_ref(root, f"refs/tags/{ref}")


def assert_clean(root: Path) -> None:
    result = git(root, "status", "--porcelain", "--untracked-files=all")
    if result.returncode:
        raise ExportError("source_status_failed")
    if result.stdout:
        raise ExportError("dirty_source")


def tracked_paths(root: Path, ref: str) -> tuple[set[str], set[str]]:
    result = git(root, "ls-tree", "-rz", ref)
    if result.returncode:
        raise ExportError("source_listing_failed")
    paths = set()
    nonregular = set()
    for entry in result.stdout.split("\0"):
        if not entry:
            continue
        metadata, path = entry.split("\t", 1)
        paths.add(path)
        if metadata.split()[0] not in {"100644", "100755"}:
            nonregular.add(path)
    return paths, nonregular


def allowed_paths(paths: set[str]) -> dict[str, str]:
    selected: dict[str, str] = {}
    for path in paths - PRIVATE_TESTS:
        if path in ROOT_FILES or path in DATA_FILES or path.startswith(DIRECTORIES):
            selected[path] = path
    for source, destination in OVERLAYS.items():
        if source not in paths:
            raise ExportError(f"missing_public_asset:{PurePosixPath(source).name}")
        selected[source] = destination
    for source_prefix, destination_prefix in OVERLAY_DIRECTORIES.items():
        for path in paths:
            if path.startswith(source_prefix):
                selected[path] = destination_prefix + path.removeprefix(source_prefix)
    return selected


def read_blob(root: Path, ref: str, path: str) -> bytes:
    kind = git(root, "cat-file", "-t", f"{ref}:{path}")
    if kind.returncode or kind.stdout.strip() != "blob":
        raise ExportError(f"unsafe_source_entry:{PurePosixPath(path).name}")
    result = git(root, "show", f"{ref}:{path}", text=False)
    if result.returncode:
        raise ExportError(f"source_read_failed:{PurePosixPath(path).name}")
    return result.stdout


def scan_public_tree(root: Path) -> None:
    for path in root.rglob("*"):
        if not path.is_file():
            continue
        relative = path.relative_to(root).as_posix()
        if path.suffix.lower() in FORBIDDEN_SUFFIXES:
            raise ExportError(f"forbidden_file_type:{relative}")
        data = path.read_bytes()
        if any(pattern.search(data) for pattern in SIGNATURES):
            raise ExportError(f"credential_signature:{relative}")
        if not relative.startswith("tests/") and any(
            pattern.search(data) for pattern in PRIVATE_MARKERS
        ):
            raise ExportError(f"private_marker:{relative}")
        for domain in EMAIL.findall(data):
            if domain.lower() not in SAFE_EMAIL_DOMAINS:
                raise ExportError(f"private_email:{relative}")


def write_tree(source_root: Path, ref: str, selected: dict[str, str], stage: Path) -> list[str]:
    public_paths: list[str] = []
    for source, destination in sorted(selected.items(), key=lambda item: item[1]):
        target = stage / destination
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(read_blob(source_root, ref, source))
        os.chmod(target, 0o755 if destination.endswith(".sh") else 0o644)
        public_paths.append(destination)
    manifest = {"format": 1, "files": sorted(public_paths)}
    (stage / ".public-export-manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return manifest["files"] + [".public-export-manifest.json"]


def export(source_root: Path, source_ref: str, output_dir: Path) -> list[str]:
    source_root = source_root.resolve()
    output_dir = output_dir.resolve()
    if not (source_root / ".git").exists():
        raise ExportError("invalid_source_root")
    assert_clean(source_root)
    ref = release_ref(source_root, source_ref)
    paths, nonregular = tracked_paths(source_root, ref)
    selected = allowed_paths(paths)
    if nonregular.intersection(selected):
        raise ExportError("unsafe_source_entry")
    if output_dir.exists() and any(output_dir.iterdir()):
        raise ExportError("output_dir_not_empty")
    output_dir.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix="public-export-", dir=output_dir.parent))
    try:
        files = write_tree(source_root, ref, selected, stage)
        scan_public_tree(stage)
        if output_dir.exists():
            output_dir.rmdir()
        os.replace(stage, output_dir)
        return files
    except Exception:
        shutil.rmtree(stage, ignore_errors=True)
        raise


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source-root", type=Path, required=True)
    parser.add_argument("--source-ref", required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    try:
        files = export(args.source_root, args.source_ref, args.output_dir)
    except ExportError as error:
        print(f"export_failed code={error}", file=sys.stderr)
        return 1
    print(json.dumps({"ok": True, "files": len(files)}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
