import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
HUGO = shutil.which("hugo")


@pytest.mark.skipif(HUGO is None or not (ROOT / "themes" / "PaperMod" / "layouts").exists(), reason="需要 hugo 与 PaperMod 主题")
def test_archive_is_a_month_calendar(tmp_path):
    out = tmp_path / "public"
    subprocess.run([HUGO, "--quiet", "--destination", str(out), "--baseURL", "https://example.com/news_auto/"],
                   cwd=ROOT, check=True, capture_output=True)
    page = (out / "archives" / "index.html").read_text(encoding="utf-8")
    days = {p.stem for p in (ROOT / "content" / "ai").glob("20*.md") if "." not in p.stem}
    days |= {p.stem for sec in ("world", "market", "deep") for p in (ROOT / "content" / sec).glob("20*.md") if "." not in p.stem}
    assert page.count("cal-day has-news") == len(days)                  # 每个有内容的日子一格
    months = {d[:7] for d in days}
    assert len(re.findall(r'class="?cal"? ', page)) == len(months)       # 每月一张日历
    latest = max(days)
    assert f"/news_auto/ai/{latest}/" in page or f"/news_auto/world/{latest}/" in page
    assert "day-row" not in page                                         # 不再一天一行
