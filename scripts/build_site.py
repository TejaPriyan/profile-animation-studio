import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site"
DIST = ROOT / "dist"


def main() -> None:
    if DIST.exists():
        shutil.rmtree(DIST)
    shutil.copytree(SITE, DIST)
    media = DIST / "examples"
    media.mkdir(parents=True, exist_ok=True)
    for src in (ROOT / "examples").glob("*"):
        if src.is_file() and src.suffix.lower() in {".gif", ".mp4", ".png", ".jpg"}:
            shutil.copy2(src, media / src.name)
    print(f"Built Profile Animation Studio showcase into {DIST}")


if __name__ == "__main__":
    main()
