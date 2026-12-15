import os
import re
import sys
import time
import json

import numpy as np


def log(*parts, tag=""):
    head = time.strftime("%H:%M:%S")
    if tag:
        head += " " + tag
    line = head + " " + " ".join(str(p) for p in parts)
    print(line, flush=True)
    return line


def emit(kind, **kw):
    """给图形界面用的机器可读事件。

    只在环境变量 YXKT_EVENTS=1 时输出，正常命令行使用完全看不到这些行；
    图形界面按行读取子进程输出，遇到以 @@EV 开头的行就解析成事件。
    """
    if os.environ.get("YXKT_EVENTS") != "1":
        return
    kw["k"] = kind
    try:
        sys.stdout.write("@@EV " + json.dumps(kw, ensure_ascii=False, default=str) + "\n")
        sys.stdout.flush()
    except Exception:
        pass


def sanitize(name, limit=120):
    """把课件/课时名变成安全的文件名。"""
    s = re.sub(r'[\\/:*?"<>|\r\n\t]', "_", (name or "")).strip()
    s = re.sub(r"\s+", " ", s)
    s = s.strip(". ")
    return s[:limit] or "未命名"


def ensure_dir(path):
    os.makedirs(path, exist_ok=True)
    return path


def load_json(path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def save_json(path, data):
    ensure_dir(os.path.dirname(os.path.abspath(path)))
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def gray_array(page, zoom=0.4):
    pix = page.get_pixmap(matrix=__import__("pymupdf").Matrix(zoom, zoom), colorspace=__import__("pymupdf").csGRAY)
    return np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width)


def ink_ratio(page, zoom=0.4, core=True):
    """页面「着墨率」：内容区被文字/图形占据的百分比。

    雨课堂打印稿的空白页（整页图片没加载出来）只有页脚和边框，约 1.7%~2.9%。
    正常页 >= 3%。「主观题 10 分」这类答题页也会低到 2.7%，属于正常内容，
    用 ink_ratio 判空白时要结合人工复核。
    """
    a = gray_array(page, zoom)
    h, w = a.shape
    if core:
        a = a[int(h * 0.05):int(h * 0.92), int(w * 0.06):int(w * 0.94)]
    return float((a < 238).mean() * 100)


def has_big_image(page, min_w=200, min_h=100):
    """页面上有没有真正加载出来的大图（整页幻灯片就是一张大图）。"""
    try:
        for i in page.get_image_info():
            if i.get("width", 0) >= min_w and i.get("height", 0) >= min_h:
                return True
    except Exception:
        pass
    return False


def has_broken_icon(page, max_px=32):
    """页面里有没有浏览器「破图」占位图标（14×16 像素那种）。

    这是判定「图没加载出来」最硬的证据：图片请求失败时 Chrome 会画一个小图标，
    它作为一张极小的图片对象留在 PDF 里。
    """
    try:
        for i in page.get_image_info():
            w, h = i.get("width", 999), i.get("height", 999)
            if w <= max_px and h <= max_px:
                return True
    except Exception:
        pass
    return False


def page_is_blank(page, threshold=3.0):
    """判定一页是否「内容没出来」。

    先看着墨率，低了再看图片证据：
      · 有破图图标        → 确实是图没加载出来（雨课堂/链接过期）
      · 有整页大图        → 图片在，只是这页内容本来就稀（如「主观题 10 分」答题页）
      · 两者都没有        → 当成空白页处理
    """
    if ink_ratio(page) >= threshold:
        return False
    if has_big_image(page):
        return False
    return True


def blank_pages(pdf_path, threshold=3.0):
    import pymupdf

    doc = pymupdf.open(pdf_path)
    bad = [i + 1 for i, p in enumerate(doc) if page_is_blank(p, threshold)]
    n = doc.page_count
    doc.close()
    return n, bad


def page_count(pdf_path):
    import pymupdf

    try:
        d = pymupdf.open(pdf_path)
        n = d.page_count
        d.close()
        return n
    except Exception:
        return 0


def human_size(n):
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return "%.1f %s" % (n, unit)
        n /= 1024.0
    return "%.1f GB" % n


def ask(prompt, default=None):
    """交互询问；非交互环境（管道/CI）直接返回默认值。"""
    if not sys.stdin or not sys.stdin.isatty():
        return default
    try:
        s = input(prompt).strip()
    except (EOFError, KeyboardInterrupt):
        return default
    return s or default
