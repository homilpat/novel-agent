"""Checks that repository files contain no absolute paths from a personal computer or user names."""
import getpass
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKIP_DIRS = {".venv", ".git", "__pycache__", ".pytest_cache", "node_modules", "dist", ".figma"}  # folders that are not committed
TEXT = {".py", ".md", ".toml", ".txt", ".json", ".yml", ".yaml", ".cypher", ".bat", ".ps1", ".sh"}
PATTERNS = [
    re.compile(r"\b[A-Za-z]:[\\/]"),           # drive-letter path
    re.compile(r"[\\/](Users|home)[\\/]\w+"),   # home-folder path
]


def files():
    for p in ROOT.rglob("*"):
        if p.is_file() and p.suffix in TEXT and not SKIP_DIRS & set(p.relative_to(ROOT).parts) and p.name != Path(__file__).name:
            yield p


def test_no_absolute_paths_or_user_name():
    user = getpass.getuser().lower()
    bad = []
    for p in files():
        text = p.read_text(encoding="utf-8", errors="ignore")
        for pat in PATTERNS:
            if pat.search(text):
                bad.append(f"{p.relative_to(ROOT)}: {pat.pattern}")
        if len(user) >= 3 and re.search(rf"\b{re.escape(user)}\b", text.lower()):
            bad.append(f"{p.relative_to(ROOT)}: 사용자 이름")
    assert not bad, bad
