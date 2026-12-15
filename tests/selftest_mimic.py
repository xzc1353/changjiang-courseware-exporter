"""自测：用本地假页面跑通「点打印课件 → 等图 → 存 PDF → 自检」整条链路。

不依赖雨课堂、不依赖登录，几分钟内就能验证打印通道的核心逻辑没坏：

    python tests/selftest_mimic.py

覆盖：
  1. 真实鼠标点击 window.open（弹窗不被拦）
  2. 打印页图片异步加载 → 必须等到全部就绪才出 PDF（否则得到空白页）
  3. 一张图故意 404 → 会被记录为空白页，不会静默变成白页
  4. 一课多课件（.ppt-list-item 下拉）逐个导出，文件名带 _1_/_2_
"""
import http.server
import os
import socketserver
import sys
import tempfile
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from yxkt import browser, print_export  # noqa: E402
from yxkt.util import log  # noqa: E402

SLIDES = 4
DEAD = 3  # 第 3 张图返回 404


def slide_png(n):
    import pymupdf

    doc = pymupdf.open()
    page = doc.new_page(width=480, height=270)
    page.draw_rect(pymupdf.Rect(20, 20, 460, 250), color=(0.2, 0.3, 0.6), fill=(0.9, 0.93, 1))
    page.insert_text((40, 80), "SLIDE %d" % n, fontsize=40, color=(0.1, 0.1, 0.2))
    page.insert_text((40, 130), "雨课堂打印稿仿真页 / selftest", fontsize=14, color=(0.3, 0.3, 0.3))
    pix = page.get_pixmap(matrix=pymupdf.Matrix(2, 2))
    doc.close()
    return pix.tobytes("png")


HOME = """<!doctype html><html><head><meta charset="utf-8">
<style>
 body{font-family:sans-serif;padding:24px}
 .tab{display:inline-block;padding:8px 18px;background:#eee;border-radius:6px;margin-right:8px}
 .btn{display:inline-block;padding:8px 18px;background:#2b7de9;color:#fff;border-radius:6px;cursor:pointer;margin-top:16px}
 .ppt-list-item{display:flex;align-items:center;gap:12px;margin-top:10px;padding:8px;border:1px solid #ddd}
 .ppt-print{padding:4px 12px;background:#f60;color:#fff;border-radius:4px;cursor:pointer}
</style></head><body>
 <div><span class="tab">课堂回顾</span><span class="tab">课件</span></div>
 <div class="btn" id="print">打印课件</div>
 <div id="list"></div>
<script>
 const MODE = "%MODE%";
 const open_ = (n) => window.open("/web/print?n=" + n, "_blank");
 if (MODE === "multi") {
   document.getElementById("print").onclick = () => {
     const box = document.getElementById("list");
     if (box.childElementCount) return;
     ["第一份课件", "第二份课件"].forEach((name, i) => {
       const it = document.createElement("div");
       it.className = "ppt-list-item";
       it.innerHTML = "<div>" + name + "</div><span class='ppt-print'>打印</span>";
       it.querySelector(".ppt-print").onclick = () => open_(2);
       box.appendChild(it);
     });
   };
 } else {
   document.getElementById("print").onclick = () => open_(%SLIDES%);
 }
</script></body></html>"""

PRINT = """<!doctype html><html><head><meta charset="utf-8">
<style>
 @page { size: 1000px 600px; margin: 0 }
 html,body{margin:0;padding:0}
 .print-page{width:960px;height:560px;break-after:page;position:relative;background:#fff;overflow:hidden}
 .print-page img{width:900px;height:480px;margin:24px auto;display:block}
</style></head><body>
<script>
 const n = parseInt(new URLSearchParams(location.search).get("n") || "4", 10);
 let h = "";
 for (let i = 1; i <= n; i++) {
   h += "<div class='print-page'><img src='/img/" + i + ".png'></div>";
 }
 document.write(h);
</script></body></html>"""


class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, ctype, body, delay=0.0):
        if delay:
            time.sleep(delay)
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        p = self.path.split("?")[0]
        if p == "/" or p == "/home.html":
            mode = os.environ.get("MIMIC_MODE", "single")
            html = HOME.replace("%MODE%", mode).replace("%SLIDES%", str(SLIDES))
            return self._send(200, "text/html; charset=utf-8", html.encode("utf-8"))
        if p == "/web/print":
            return self._send(200, "text/html; charset=utf-8", PRINT.encode("utf-8"))
        if p.startswith("/img/"):
            try:
                i = int(p.rsplit("/", 1)[-1].split(".")[0])
            except ValueError:
                return self._send(404, "text/plain", b"no")
            if i == DEAD:
                return self._send(404, "text/plain", b"dead link")
            return self._send(200, "image/png", slide_png(i), delay=0.5)
        self._send(404, "text/plain", b"no")


def serve():
    socketserver.TCPServer.allow_reuse_address = True
    srv = socketserver.ThreadingTCPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, srv.server_address[1]


def run_case(pw, ctx, base, out_dir, stem, mode):
    os.environ["MIMIC_MODE"] = mode
    page = ctx.new_page()
    page.set_default_timeout(30000)
    page.goto(base + "/home.html", wait_until="domcontentloaded")
    recs = print_export.export_lesson(page, ctx, base + "/home.html", out_dir, stem)
    page.close()
    print_export.close_print_pages(ctx)
    return recs


def main():
    srv, port = serve()
    base = "http://127.0.0.1:%d" % port
    out = tempfile.mkdtemp(prefix="yxkt_selftest_")
    prof = os.path.join(out, "_profile")
    log("服务地址", base, "| 输出", out)

    pw, ctx, first = browser.launch(prof, browser="auto", headless=True)
    first.close()
    ok = True

    log("── 用例 1：单课件（应出 1 份 PDF，含 %d 页，第 %d 页空白）" % (SLIDES, DEAD))
    recs = run_case(pw, ctx, base, out, "单课件", "single")
    if len(recs) != 1:
        log("  ✗ 期望 1 份，实得 %d" % len(recs))
        ok = False
    else:
        r = recs[0]
        n, bad = r["pdf_pages"], r["broken"]
        log("  页数=%d 空白=%s" % (n, bad))
        if n != SLIDES:
            log("  ✗ 页数不对（图片没加载完就会少页/空白）")
            ok = False
        if bad != [DEAD]:
            log("  ✗ 空白页应为 [%d]（那张 404 的图）" % DEAD)
            ok = False

    log("── 用例 2：一课多课件（应出 2 份 PDF，文件名带 _1_/_2_）")
    recs = run_case(pw, ctx, base, out, "多课件", "multi")
    if len(recs) != 2:
        log("  ✗ 期望 2 份，实得 %d" % len(recs))
        ok = False
    else:
        names = sorted(r["name"] for r in recs)
        log("  文件：%s" % names)
        if not all(("_1_" in n or "_2_" in n) for n in names):
            log("  ✗ 多课件文件名应带 _1_/_2_ 区分")
            ok = False
        if any(r["pdf_pages"] != 2 for r in recs):
            log("  ✗ 每份应有 2 页")
            ok = False

    ctx.close()
    pw.stop()
    srv.shutdown()

    log("=" * 50)
    log("自测结果：%s" % ("全部通过 ✅" if ok else "有失败 ❌"))
    log("产物目录：%s" % out)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
