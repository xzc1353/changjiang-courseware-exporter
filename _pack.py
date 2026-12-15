"""把可分发的东西打成一个干净的 zip（只含代码与说明，不含环境/日志/临时产物）。"""
import os
import zipfile

ROOT = os.path.dirname(os.path.abspath(__file__))
NAME = "雨课堂课件下载器"
VER = "2.0.0"
OUT_DIR = os.path.join(ROOT, "dist")
OUT = os.path.join(OUT_DIR, "yxkt-downloader-v%s.zip" % VER)

INCLUDE = [
    "README.md",
    "LICENSE",
    "requirements.txt",
    "pyproject.toml",
    "sites.json",
    "run.py",
    "yxkt_gui.py",
    "yxkt.bat",
    "雨课堂下载器.bat",
    "一键安装依赖.bat",
    "_env.bat",
]
DIRS = ["yxkt", "tests", "docs"]
SKIP = {"__pycache__", ".venv"}
SKIP_EXT = {".pyc", ".log"}


def collect():
    files = []
    for f in INCLUDE:
        p = os.path.join(ROOT, f)
        if os.path.exists(p):
            files.append((p, f))
        else:
            print("!! 缺少文件:", f)
    for d in DIRS:
        base = os.path.join(ROOT, d)
        for dirpath, dirnames, filenames in os.walk(base):
            dirnames[:] = [x for x in dirnames if x not in SKIP]
            for fn in sorted(filenames):
                if (fn.startswith("_") and not fn.startswith("__")) or os.path.splitext(fn)[1] in SKIP_EXT:
                    continue
                full = os.path.join(dirpath, fn)
                rel = os.path.relpath(full, ROOT).replace("\\", "/")
                files.append((full, rel))
    return files


def main():
    files = collect()
    os.makedirs(OUT_DIR, exist_ok=True)
    if os.path.exists(OUT):
        os.remove(OUT)
    total = 0
    with zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for full, rel in files:
            z.write(full, "%s/%s" % (NAME, rel))
            total += os.path.getsize(full)
    print("打包 %d 个文件，原始 %.1f KB → zip %.1f KB" % (
        len(files), total / 1024, os.path.getsize(OUT) / 1024))
    print("→", OUT)
    for _f, rel in files:
        print("   ", rel)


if __name__ == "__main__":
    main()
