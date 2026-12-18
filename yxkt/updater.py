"""一键更新：检查 GitHub 最新 Release → 下载 zip → 备份旧文件 → 覆盖程序目录。

设计原则：
- 只覆盖更新包里带的程序文件（yxkt_gui.py、yxkt/、docs/、bat、README 等）；
  .venv / .git / dist / .yxkt-data / .update_backup / 本地交接文档 一律不碰
  → 登录态、界面设置、Python 依赖环境都保留。
- 覆盖前先把要被替换的旧文件备份到 <程序目录>/.update_backup/<时间戳>/，出问题能找回。
- 纯标准库实现（urllib + zipfile），CLI 与 GUI 共用，不依赖第三方库。
"""
import json
import os
import shutil
import time
import urllib.request
import zipfile

REPO = "xzc1353/changjiang-courseware-exporter"
API_LATEST = "https://api.github.com/repos/%s/releases/latest" % REPO
RELEASES_PAGE = "https://github.com/%s/releases/latest" % REPO
APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# 这些目录/文件永远不覆盖（用户环境、版本库、备份、本地笔记）
PROTECTED_DIRS = {".venv", ".git", "dist", ".yxkt-data", ".yxkt", ".update_backup", "__pycache__", "_fixed"}
PROTECTED_FILES = {"交接-下一步.md", "调研-开源项目对比.md", "崩溃日志.txt"}
MUST_HAVE = ("yxkt_gui.py", "yxkt/cli.py")


def parse_version(v):
    """'v2.4.0' / '2.4' → (2, 4, 0)；解析不出的段落按 0。"""
    s = str(v or "").strip().lstrip("vV")
    out = []
    for part in s.split("."):
        num = ""
        for ch in part:
            if ch.isdigit():
                num += ch
            else:
                break
        out.append(int(num) if num else 0)
    while len(out) < 3:
        out.append(0)
    return tuple(out[:3])


def is_newer(latest, current):
    return parse_version(latest) > parse_version(current)


def parse_release(data):
    """从 GitHub release JSON 里挑出需要的信息。"""
    data = data or {}
    tag = data.get("tag_name") or ""
    assets = data.get("assets") or []
    pick = None
    for a in assets:
        n = (a.get("name") or "").lower()
        if n.endswith(".zip") and "yxkt-downloader" in n:
            pick = a
            break
    if pick is None:
        for a in assets:
            if (a.get("name") or "").lower().endswith(".zip"):
                pick = a
                break
    pick = pick or {}
    return dict(
        version=tag.lstrip("vV"),
        tag=tag,
        name=data.get("name") or tag,
        notes=data.get("body") or "",
        zip_url=pick.get("browser_download_url") or "",
        zip_name=pick.get("name") or "",
        size=pick.get("size") or 0,
        html_url=data.get("html_url") or "",
    )


def fetch_latest(timeout=15):
    """请求 GitHub API 拿最新 Release（公开仓库不需要 token）。"""
    req = urllib.request.Request(API_LATEST, headers={
        "Accept": "application/vnd.github+json",
        "User-Agent": "yxkt-updater",
    })
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read().decode("utf-8", "replace")
    return parse_release(json.loads(raw))


def download(url, dest, progress=None, timeout=90, chunk=64 * 1024):
    """下载到 dest，progress(got, total) 可选；返回字节数。"""
    req = urllib.request.Request(url, headers={"User-Agent": "yxkt-updater"})
    got = 0
    total = 0
    with urllib.request.urlopen(req, timeout=timeout) as r, open(dest, "wb") as f:
        try:
            total = int(r.headers.get("Content-Length") or 0)
        except Exception:
            total = 0
        while True:
            buf = r.read(chunk)
            if not buf:
                break
            f.write(buf)
            got += len(buf)
            if progress:
                try:
                    progress(got, total)
                except Exception:
                    pass
    if got <= 0:
        raise RuntimeError("下载到的更新包是空的")
    return got


def _protected(rel):
    parts = [p for p in rel.split("/") if p and p != "."]
    if not parts:
        return True
    if any(p in PROTECTED_DIRS for p in parts):
        return True
    if parts[-1] in PROTECTED_FILES or parts[0] in PROTECTED_FILES:
        return True
    return False


def plan_entries(names):
    """把 zip 里的文件名映射成程序目录下的相对路径（剥掉打包时的顶层目录，过滤受保护/越界路径）。"""
    clean = [(orig, orig.replace("\\", "/")) for orig in names if not orig.endswith("/")]
    tops = set()
    for _orig, n in clean:
        nn = n.lstrip("/")
        if "/" in nn and not nn.startswith(".."):
            tops.add(nn.split("/", 1)[0])
    prefix = (next(iter(tops)) + "/") if len(tops) == 1 else ""
    out = []
    for orig, n in clean:
        rel = n.lstrip("/")
        if prefix and rel.startswith(prefix):
            rel = rel[len(prefix):]
        rel = rel.lstrip("/")
        if not rel or rel.startswith("../") or "/../" in rel or ":" in rel.split("/")[0]:
            continue
        if _protected(rel):
            continue
        out.append((orig, rel))
    return out


def apply_zip(zip_path, app_dir=None, backup=True):
    """把更新包覆盖到程序目录。只覆盖包里的程序文件，受保护路径一律跳过。

    返回 (覆盖文件数, 备份目录或 None)。
    """
    app_dir = os.path.abspath(app_dir or APP_DIR)
    with zipfile.ZipFile(zip_path) as z:
        bad = z.testzip()
        if bad:
            raise RuntimeError("更新包损坏（%s）" % bad)
        entries = plan_entries(z.namelist())
        rels = {rel for _orig, rel in entries}
        missing = [m for m in MUST_HAVE if m not in rels]
        if missing:
            raise RuntimeError("更新包里缺少关键文件：%s" % ", ".join(missing))
        bak_dir = None
        if backup:
            bak_dir = os.path.join(app_dir, ".update_backup", time.strftime("%Y%m%d-%H%M%S"))
            for _orig, rel in entries:
                src = os.path.join(app_dir, rel.replace("/", os.sep))
                if os.path.isfile(src):
                    dst = os.path.join(bak_dir, rel.replace("/", os.sep))
                    os.makedirs(os.path.dirname(dst), exist_ok=True)
                    shutil.copy2(src, dst)
            if not os.path.isdir(bak_dir):
                bak_dir = None
        count = 0
        for orig, rel in entries:
            dst = os.path.join(app_dir, rel.replace("/", os.sep))
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            with z.open(orig) as src, open(dst, "wb") as out:
                shutil.copyfileobj(src, out)
            count += 1
    return count, bak_dir
