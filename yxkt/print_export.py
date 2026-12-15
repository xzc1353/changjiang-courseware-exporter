"""打印通道：把课时页 → 「打印课件」→ /web/print → PDF。

这条路是唯一能拿到「整页图片版」PPT 的通道，也是踩坑最多的通道：

1. 「打印课件」用 window.open，必须真实鼠标点击；
2. 打印页是 Vue 按需渲染的骨架，.print-page 先出现、img 后加载，
   不等图片加载完就 page.pdf() 会得到一整页空白；
3. 图片是从 CDN 远程取的，一次性并发几百张会被限速（大量失败），
   所以要「串行预载 + 小并发 + 失败重挂」；
4. 部分课件的图片是平台签名 URL，过期后 403，无论怎么等都是空白 ——
   这类只能靠同目录其他课件的同一页来补（见 align_fill.py）。
"""
import os
import time

from . import ui
from .util import blank_pages, ensure_dir, human_size, log, sanitize


INFO = r"""
() => {const im = [...document.querySelectorAll('.print-page img')];
  return {pages: document.querySelectorAll('.print-page').length,
          imgs: im.length,
          ok: im.filter(i => i.complete && i.naturalWidth > 0).length};}
"""

SRCS = r"""
() => [...new Set([...document.querySelectorAll('.print-page img')]
        .map(i => i.currentSrc || i.src).filter(Boolean))]
"""

# 串行（conc 个 worker）+ 每张之间留 40ms，别把 CDN 打急
PREFETCH = r"""
async ([urls, conc]) => {
  let idx = 0, ok = 0, fail = 0;
  const one = (u) => new Promise(res => {
    const im = new Image(); let done = false;
    const fin = (g) => { if (done) return; done = true; g ? ok++ : fail++; res(); };
    im.onload = () => fin(true);
    im.onerror = () => fin(false);
    im.src = u;
    setTimeout(() => fin(false), 20000);
  });
  const worker = async () => {
    while (idx < urls.length) {
      const u = urls[idx++];
      await one(u);
      await new Promise(r => setTimeout(r, 40));
    }
  };
  await Promise.all(Array.from({length: conc}, worker));
  return {ok, fail, total: urls.length};
}
"""

# 把已失败（浏览器不会自己重试）的 img 摘掉 src 再挂回去，触发重新请求
RELOAD_BAD = r"""
() => {let n = 0;
  for (const im of document.querySelectorAll('.print-page img')) {
    if (im.complete && im.naturalWidth > 0) continue;
    const s = im.getAttribute('src');
    im.removeAttribute('src');
    im.setAttribute('src', s);
    n++;
  }
  return n;}
"""


def print_pages(ctx):
    return [p for p in ctx.pages if "/web/print" in (p.url or "")]


def close_print_pages(ctx):
    for p in print_pages(ctx):
        try:
            p.close()
        except Exception:
            pass


def wait_print_page(ctx, page, timeout=30):
    end = time.time() + timeout
    while time.time() < end:
        ps = print_pages(ctx)
        if ps:
            return ps[-1]
        if "/web/print" in (page.url or ""):
            return page
        page.wait_for_timeout(1000)
    return None


def settle_images(pr, rounds=3, skeleton_timeout=60):
    """等骨架 + 逐张预载 + 重挂失败图，直到打印页里的图片全部就绪。

    失败图可能是平台侧死链（403），等再久也没用，所以每一轮都看「这一轮有没有
    新加载成功的」：没有新进展就收工，别让一张死图拖三分钟。
    """
    for _ in range(skeleton_timeout):
        info = pr.evaluate(INFO)
        if info["pages"] > 0:
            break
        pr.wait_for_timeout(1000)

    info = pr.evaluate(INFO)
    log("    骨架 pages=%d imgs=%d ok=%d" % (info["pages"], info["imgs"], info["ok"]))
    if not info["pages"]:
        return info

    for rnd in range(rounds):
        info = pr.evaluate(INFO)
        if info["imgs"] and info["ok"] >= info["imgs"]:
            break
        before = info["ok"]
        srcs = pr.evaluate(SRCS)
        r = pr.evaluate(PREFETCH, [srcs, 3])
        log("    第%d轮 预载 %d/%d 张，失败 %d" % (rnd + 1, r["ok"], r["total"], r["fail"]))
        n = pr.evaluate(RELOAD_BAD)
        if n:
            log("    重新挂载 %d 张失败图" % n)
        for _ in range(12):
            info = pr.evaluate(INFO)
            if info["ok"] >= info["imgs"] or info["ok"] > before:
                break
            pr.wait_for_timeout(1000)
        info = pr.evaluate(INFO)
        log("    第%d轮结束 ok=%d/%d" % (rnd + 1, info["ok"], info["imgs"]))
        if info["ok"] >= info["imgs"] or info["ok"] <= before:
            break
    return pr.evaluate(INFO)


def save_pdf(pr, path):
    """打印页 → PDF。page.pdf 在个别版本的有头模式下会拒绝，退回 CDP printToPDF。"""
    try:
        pr.pdf(path=path, print_background=True, prefer_css_page_size=True)
        return
    except Exception as e:
        log("    page.pdf 不可用（%s），改用 CDP printToPDF" % str(e).splitlines()[0][:90])
    import base64

    cdp = pr.context.new_cdp_session(pr)
    res = cdp.send("Page.printToPDF", {
        "printBackground": True,
        "preferCSSPageSize": True,
        "marginTop": 0, "marginBottom": 0, "marginLeft": 0, "marginRight": 0,
    })
    with open(path, "wb") as f:
        f.write(base64.b64decode(res["data"]))


def save_print_pdf(pr, out_path):
    info = settle_images(pr)
    ensure_dir(os.path.dirname(os.path.abspath(out_path)))
    save_pdf(pr, out_path)
    size = os.path.getsize(out_path) if os.path.exists(out_path) else 0
    pages, bad = blank_pages(out_path)
    return {"slides": info["pages"], "imgs": info["imgs"], "ok_imgs": info["ok"],
            "pdf_pages": pages, "bytes": size, "broken": bad}


def _export_current(ctx, out_dir, stem, pr=None):
    """当前打印页 → PDF。返回记录 dict 或 None。"""
    pr = pr or wait_print_page(ctx, ctx.pages[0] if ctx.pages else None, 20)
    if pr is None:
        return None
    try:
        path = os.path.join(out_dir, sanitize(stem) + ".pdf")
        rec = save_print_pdf(pr, path)
        rec["file"] = path
        rec["name"] = os.path.basename(path)
        if rec["bytes"] < 5000 or rec["pdf_pages"] <= 0:
            log("    ✗ 产出异常 %s %s pages=%d（这份文件不保留，免得下次被当成「已有」跳过）"
                % (rec["name"], human_size(rec["bytes"]), rec["pdf_pages"]))
            try:
                os.remove(path)
            except Exception:
                pass
            return None
        log("    ✓ %s  %d 页  %s%s" % (
            rec["name"], rec["pdf_pages"], human_size(rec["bytes"]),
            ("  空白 %d 页 %s" % (len(rec["broken"]), rec["broken"])) if rec["broken"] else ""))
        return rec
    finally:
        try:
            pr.close()
        except Exception:
            pass


def _open_dropdown(page):
    """点「打印课件」，返回 True 表示已打开（要么直接给了打印页，要么给了列表）。"""
    if not ui.click_text(page, "打印课件", wait=2500):
        return False
    page.wait_for_timeout(1500)
    return True


def export_lesson(page, ctx, url, out_dir, stem, only_names=None):
    """导出一个课时（可能含多个课件）。返回记录列表。

    url : 课时页地址（课堂回顾 / studentCards 两种）
    stem: 文件名前缀，如「2026-11-13 辩证法2026」
    """
    ensure_dir(out_dir)
    close_print_pages(ctx)
    recs = []

    page.goto(url, wait_until="domcontentloaded", timeout=90000)
    page.wait_for_timeout(2500)

    # 1) 切到「课件」标签（studentCards 页没有这个标签，点不到也无所谓）
    ui.click_tab(page, "课件")

    # 2) 打开打印入口
    if not _open_dropdown(page):
        # 有些页面第一次渲染慢，再等一轮
        page.wait_for_timeout(2000)
        if not _open_dropdown(page):
            log("    ✗ 找不到「打印课件」按钮")
            return recs

    # 3) 单课件：直接开了打印页
    pr = wait_print_page(ctx, page, timeout=15)
    if pr is not None:
        rec = _export_current(ctx, out_dir, stem, pr)
        if rec:
            recs.append(rec)
        return recs

    # 4) 多课件：下拉列表，逐个点
    items = ui.list_items(page)
    if not items:
        log("    ✗ 既没打印页也没有课件列表（这一课时可能不含 PPT）")
        return recs

    names = [it["name"] for it in items]
    log("    该课时含 %d 份课件：%s" % (len(names), " / ".join(names)))
    if only_names:
        names = [n for n in names if n in only_names]
    multi = len(names) > 1

    for idx, nm in enumerate(names, 1):
        sub = "%s_%d_%s" % (stem, idx, nm) if multi else stem
        if os.path.exists(os.path.join(out_dir, sanitize(sub) + ".pdf")):
            log("    · 已有，跳过 %s" % sanitize(sub))
            continue
        done = False
        for attempt in range(3):
            if not ui.has_items(page):
                ui.click_tab(page, "课件")
                if not _open_dropdown(page):
                    continue
            cur = ui.list_items(page)
            tgt = next((x for x in cur if x["name"] == nm), None)
            if tgt is None:
                log("    ✗ 列表里找不到「%s」" % nm)
                break
            page.mouse.click(tgt["x"], tgt["y"])
            pr = wait_print_page(ctx, page, timeout=20)
            if pr is None:
                log("    「%s」第 %d 次没打开打印页" % (nm, attempt + 1))
                continue
            rec = _export_current(ctx, out_dir, sub, pr)
            if rec:
                rec["courseware"] = nm
                recs.append(rec)
                done = True
                break
        if not done:
            log("    ✗ 导出失败：%s" % nm)
    close_print_pages(ctx)
    return recs
