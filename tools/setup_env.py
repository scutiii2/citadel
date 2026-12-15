"""Create optional startup override files before `docker compose up`.

Existing files are never touched. No credentials are generated.

    python tools/setup_env.py
"""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APPS = ["armory", "legion", "treasury", "stronghold", "portcullis"]


def make(path: Path) -> None:
    example = path.with_name(path.name + ".example")
    if path.exists():
        print(f"kept    {path.relative_to(ROOT)}")
        return
    path.write_text(example.read_text(encoding="utf-8"), encoding="utf-8", newline="\n")
    path.chmod(0o600)
    print(f"created {path.relative_to(ROOT)}")


if __name__ == "__main__":
    make(ROOT / ".env")
    for app in APPS:
        make(ROOT / "apps" / app / ".env")
