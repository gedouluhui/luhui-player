# -*- coding: utf-8 -*-
"""生成 CycloneDX 风格 SBOM 与发布目录 SHA-256 清单。"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import uuid


def _sha256(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _requirements(root: str) -> list[dict]:
    path = os.path.join(root, "requirements.txt")
    components: list[dict] = []
    try:
        with open(path, "r", encoding="utf-8") as fh:
            lines = fh.readlines()
    except OSError:
        return components
    for line in lines:
        text = line.strip()
        if not text or text.startswith("#") or "==" not in text:
            continue
        name, version = text.split("==", 1)
        components.append({"type": "library", "name": name.strip(), "version": version.strip()})
    return components


def _runtime_components(root: str) -> list[dict]:
    path = os.path.join(root, "packaging", "runtime_checksums.sha256")
    components: list[dict] = []
    try:
        with open(path, "r", encoding="utf-8") as fh:
            lines = fh.readlines()
    except OSError:
        return components
    for line in lines:
        text = line.strip()
        if not text or text.startswith("#"):
            continue
        parts = text.split(None, 1)
        if len(parts) != 2 or len(parts[0]) != 64:
            continue
        rel = parts[1].lstrip("*").strip().replace("\\", "/")
        components.append({
            "type": "library",
            "name": os.path.basename(rel),
            "version": "pinned",
            "hashes": [{"alg": "SHA-256", "content": parts[0].lower()}],
            "properties": [{"name": "source:path", "value": rel}],
        })
    return components


def write_sbom(root: str, dist: str, version: str) -> str:
    payload = {
        "bomFormat": "CycloneDX",
        "specVersion": "1.5",
        "serialNumber": "urn:uuid:" + str(uuid.uuid4()),
        "version": 1,
        "metadata": {
            "component": {"type": "application", "name": "LuHui Player", "version": version},
        },
        "components": _requirements(root) + _runtime_components(root),
    }
    os.makedirs(dist, exist_ok=True)
    out = os.path.join(dist, "SBOM.json")
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=2)
    return out


def write_checksums(dist: str) -> str:
    out = os.path.join(dist, "SHA256SUMS.txt")
    rows: list[str] = []
    for dirpath, dirnames, filenames in os.walk(dist):
        dirnames.sort()
        for name in sorted(filenames):
            path = os.path.join(dirpath, name)
            if os.path.abspath(path) == os.path.abspath(out):
                continue
            rel = os.path.relpath(path, dist).replace("\\", "/")
            rows.append(f"{_sha256(path)}  {rel}")
    with open(out, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(rows) + ("\n" if rows else ""))
    return out


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", default=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    parser.add_argument("--dist", required=True)
    parser.add_argument("--version", required=True)
    args = parser.parse_args()
    print(write_sbom(args.root, args.dist, args.version))
    print(write_checksums(args.dist))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
