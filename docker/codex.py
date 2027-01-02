"""Extract the pinned native Codex CLI and its sandbox helper."""

import base64
import hashlib
import platform
import shutil
import tarfile
import tempfile
import urllib.request
from pathlib import Path

arch, digest = {
    "x86_64": (
        "x64",
        "l6avzBA53njl5CfebGNa2PN/sYb7QrNMgb598P9SRgpGmemNGVrt3IeW8Ov4ZCsZdMzkoZvl897mBzR+RjzRmg==",
    ),
    "aarch64": (
        "arm64",
        "UKpOueFYuSQzb9g004tLHgrGbTTBSQ9NVU5AOLxI+urQkaXayKKrEUj5SJtnmdmm8ADSboSICNIT3EUplwoXPA==",
    ),
}[platform.machine()]
url = f"https://registry.npmjs.org/@openai/codex/-/codex-0.177.3-linux-{arch}.tgz"
bin_dir = Path("/usr/local/bin")
with tempfile.TemporaryFile() as package:
    with urllib.request.urlopen(url, timeout=90) as response:
        shutil.copyfileobj(response, package)
    package.seek(0)
    if hashlib.file_digest(package, "sha512").digest() != base64.b64decode(digest):
        raise ValueError("Unexpected Codex CLI package")
    package.seek(0)
    with tarfile.open(fileobj=package) as archive:
        for suffix in ("/bin/codex", "/codex-resources/bwrap"):
            binary = next(m for m in archive.getmembers() if m.isfile() and m.name.endswith(suffix))
            target = bin_dir / Path(suffix).name
            with archive.extractfile(binary) as src, target.open("wb") as dst:
                shutil.copyfileobj(src, dst)
            target.chmod(0o755)
