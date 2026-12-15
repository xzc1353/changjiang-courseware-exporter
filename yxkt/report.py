"""产出清单与自检报告。"""
import os
import time

from .util import blank_pages, ensure_dir, human_size, log


def list_pdfs(folder):
    fs = [os.path.join(folder, f) for f in os.listdir(folder)
          if f.lower().endswith(".pdf") and os.path.isfile(os.path.join(folder, f))]
    return sorted(fs, key=lambda p: os.path.basename(p))


def write_manifest(path, records):
    from .util import save_json

    save_json(path, records)
    return path


def read_manifest(path):
    from .util import load_json

    return load_json(path, []) or []


def write_list(folder, title="雨课堂课件导出清单", out_name="00_课件清单.txt", notes=None):
    rows, total_pages, total_bytes = [], 0, 0
    for i, p in enumerate(list_pdfs(folder), 1):
        n, bad = blank_pages(p)
        size = os.path.getsize(p)
        total_pages += n
        total_bytes += size
        rows.append((i, n, human_size(size), os.path.basename(p), bad))

    lines = [
        title,
        "导出时间：%s" % time.strftime("%Y-%m-%d %H:%M"),
        "导出方式：雨课堂「打印课件」→ 打印预览 → 生成 PDF（版式与手动另存为一致）",
        "",
        "序号      页数       大小  文件名",
        "-" * 72,
    ]
    for i, n, sz, name, bad in rows:
        flag = "   ⚠空白%d页" % len(bad) if bad else ""
        lines.append("%-4d %7d %10s  %s%s" % (i, n, sz, name, flag))
    lines += [
        "-" * 72,
        "合计：%d 个文件，%d 页，%s" % (len(rows), total_pages, human_size(total_bytes)),
        "",
    ]
    if notes:
        lines += ["说明："] + ["%d. %s" % (i, t) for i, t in enumerate(notes, 1)]
        lines.append("")

    out = os.path.join(folder, out_name)
    with open(out, "w", encoding="utf-8-sig") as f:
        f.write("\n".join(lines))
    log("清单已写入 %s（%d 个文件 / %d 页）" % (out, len(rows), total_pages))
    return out


def write_scan(folder, threshold=3.0, out_name="02_空白页自检.txt"):
    """扫描每份 PDF 的低着墨页，列出可疑空白页。"""
    hits = []
    for p in list_pdfs(folder):
        n, bad = blank_pages(p, threshold)
        if bad:
            hits.append((os.path.basename(p), n, bad))
    out = os.path.join(folder, out_name)
    lines = [
        "空白页自检（判定：内容区着墨率 < %.1f%%，且页面上没有整页大图 → 认为图片没加载出来）" % threshold,
        "生成时间：%s" % time.strftime("%Y-%m-%d %H:%M"),
        "",
        "说明：雨课堂的「主观题 X 分」答题模板页着墨率会低到 2.7%，但它有整页大图，不算空白。",
        "      要肉眼确认，用界面里的「检查并出预览图」（或 yxkt check --dir ... --grid）。",
        "",
        "-" * 60,
    ]
    if not hits:
        lines.append("未发现可疑空白页。")
    for name, n, bad in hits:
        lines.append("%s  （共 %d 页）" % (name, n))
        lines.append("    可疑：%s" % ", ".join(str(x) for x in bad))
    with open(out, "w", encoding="utf-8-sig") as f:
        f.write("\n".join(lines) + "\n")
    log("自检完成：%d 份文件存在可疑空白页 → %s" % (len(hits), out))
    return hits


def grid(pdf_path, pages, out_png, cols=4, zoom=1.2):
    """把若干页拼成一张图，方便肉眼复核。pages 形如 "1-8" 或 "25,78"。"""
    import pymupdf
    from PIL import Image, ImageDraw

    doc = pymupdf.open(pdf_path)
    want = []
    for part in str(pages).split(","):
        part = part.strip()
        if "-" in part:
            a, b = part.split("-", 1)
            want += list(range(int(a), int(b) + 1))
        elif part:
            want.append(int(part))
    want = [p for p in want if 1 <= p <= doc.page_count]
    if not want:
        return None

    imgs = []
    for p in want:
        pix = doc[p - 1].get_pixmap(matrix=pymupdf.Matrix(zoom, zoom))
        im = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
        d = ImageDraw.Draw(im)
        d.rectangle([0, 0, 46, 20], fill=(200, 30, 30))
        d.text((6, 4), "p%d" % p, fill=(255, 255, 255))
        imgs.append(im)
    doc.close()

    w = max(i.width for i in imgs)
    h = max(i.height for i in imgs)
    rows = (len(imgs) + cols - 1) // cols
    sheet = Image.new("RGB", (w * cols, h * rows), (235, 235, 235))
    for k, im in enumerate(imgs):
        sheet.paste(im, ((k % cols) * w, (k // cols) * h))
    ensure_dir(os.path.dirname(os.path.abspath(out_png)))
    sheet.save(out_png)
    return out_png
