"""空白页补救：用同一门课其他课件的同一页，去补某份课件里没加载出来的页。

原理：雨课堂每节课都会把「当前进度之前的所有幻灯片」重新发一遍，所以同一张
幻灯片在多个课件的 PDF 里是同一页内容。某份课件的某几页因图片链接过期而空白时，
可以在同类课件里找到对应页，把内容区（页脚以上）贴过去，保留原页脚。

判定很保守：前后锚点都要对得上、且中间段长度必须严格吻合，才动手；
对不上就留着空白 —— 宁缺勿错。
"""
import os

import numpy as np
import pymupdf

from .util import has_big_image, log, page_is_blank, sanitize


def _gray_crop(page, zoom=0.10):
    pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), colorspace=pymupdf.csGRAY)
    a = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width).astype(np.float32)
    h, w = a.shape
    return a[int(h * 0.05):int(h * 0.94), int(w * 0.05):int(w * 0.95)]


def feat(page, n=24):
    """极简页面指纹：低分辨率灰度 → n×n 分块均值 → 零均值单位方差。

    对缩放/位移不敏感，也不怕页眉页脚上的文字差异（截掉了上下 5%~6%）。
    """
    return _feat_of(_gray_crop(page), n)


def _feat_of(a, n=24):
    if a.size == 0:
        return np.zeros(n * n, dtype=np.float32)
    rows = np.array_split(np.arange(a.shape[0]), n)
    cols = np.array_split(np.arange(a.shape[1]), n)
    small = np.array([[a[np.ix_(r, c)].mean() for c in cols] for r in rows])
    v = small.flatten()
    return (v - v.mean()) / (v.std() + 1e-6)


def page_sig(page):
    """一次渲染同时得到 (指纹, 粗着墨率, 是否有整页大图)。"""
    a = _gray_crop(page)
    rough = float((a < 238).mean() * 100) if a.size else 0.0
    return _feat_of(a), rough, has_big_image(page)


def load(seq_paths):
    """读入一组 PDF，返回 (各页指纹矩阵, [(文件名, 页码, 是否空白)])。

    指纹按文件缓存（key = 绝对路径），多份目标文件共用同一批参考源时不会重复渲染。
    """
    F, meta = [], []
    for p in seq_paths:
        ap = os.path.abspath(p)
        if ap not in _CACHE:
            fs, pages = [], []
            try:
                d = pymupdf.open(p)
            except Exception:
                _CACHE[ap] = (np.zeros((0, 576), dtype=np.float32), [])
                continue
            for i in range(d.page_count):
                v, rough, big = page_sig(d[i])
                # 0.1 倍缩放下文字会糊成浅灰，所以「近似空白」的阈值取得很低
                blank = (rough < 0.4) and not big
                fs.append(v)
                pages.append((os.path.basename(p), i + 1, blank))
            d.close()
            _CACHE[ap] = (np.array(fs) if fs else np.zeros((0, 576), np.float32), pages)
        arr, pages = _CACHE[ap]
        if len(arr):
            F.append(arr)
            meta += pages
    if not F:
        return np.zeros((0, 576), dtype=np.float32), meta
    return np.vstack(F), meta


_CACHE = {}


def blank_runs(inks, thr=3.0):
    """连续空白页段，返回 [(起始下标, 结束下标)]（0 基）。"""
    runs, i, n = [], 0, len(inks)
    while i < n:
        if inks[i] < thr:
            j = i
            while j + 1 < n and inks[j + 1] < thr:
                j += 1
            runs.append((i, j))
            i = j + 1
        else:
            i += 1
    return runs


def plan(target_pdf, source_pdfs, thr=0.45):
    """为 target 的每一段空白页，找 source 里对应的页。"""
    T = pymupdf.open(target_pdf)
    n = T.page_count
    # 1.0 = 空白页；blank_runs 认「值 < 阈值」，所以传 1-x 进来
    tink = np.array([0.0 if page_is_blank(T[i]) else 1.0 for i in range(n)])
    TF = np.array([feat(T[i]) for i in range(n)]) if n else np.zeros((0, 576), np.float32)
    T.close()

    SF, meta = load(source_pdfs)
    if len(SF) == 0:
        return []

    out = []
    for a, b in blank_runs(tink, 0.5):
        prev, nxt = a - 1, b + 1
        res = {"run": [a + 1, b + 1], "fill": [], "span": None,
               "dprev": None, "dnext": None}
        dp = np.abs(SF - TF[prev]).mean(axis=1) if prev >= 0 else None
        dn = np.abs(SF - TF[nxt]).mean(axis=1) if nxt < n else None
        ip = int(dp.argmin()) if dp is not None else None
        iN = int(dn.argmin()) if dn is not None else None
        if ip is not None:
            res["dprev"] = round(float(dp[ip]), 3)
        if iN is not None:
            res["dnext"] = round(float(dn[iN]), 3)
        span = (iN - ip) if (ip is not None and iN is not None) else None
        res["span"] = span

        start = None
        if ip is not None and iN is not None:
            if dp[ip] < thr and dn[iN] < thr and span == (b - a + 2):
                start = ip + 1
            elif dn[iN] < thr and span is not None and span > 0:
                # 前锚点有时因缺背景图而失真，用后锚点回推（span 为负说明锚点错乱，不能用）
                cand = iN - (b - a + 1)
                if cand >= 0 and (dp[ip] >= thr or cand > ip):
                    start = cand
        elif iN is not None and dn[iN] < thr:
            start = iN - (b - a + 1)  # 空白段从第 1 页开始，只能靠后锚点

        if start is not None and start >= 0:
            span_pages = [start + k for k in range(b - a + 1)]
            # 参考页自己也是空的就别拿它去补（否则等于用空白盖空白）
            if all(0 <= s < len(meta) and not meta[s][2] for s in span_pages):
                for k, s in enumerate(span_pages):
                    res["fill"].append({
                        "page": a + 1 + k,
                        "src": meta[s][0],
                        "srcpage": meta[s][1],
                    })
            else:
                res["skip"] = "参考页本身空白"
        out.append(res)
    return out


def footer_top(page):
    """页脚（「第 x 页」/ 《书名》）文字块的最上沿，没有则取页高 93%。"""
    ys = []
    d = page.get_text("dict")
    for b in d.get("blocks", []):
        if b.get("type") != 0:
            continue
        txt = "".join(s.get("text", "") for ln in b.get("lines", []) for s in ln.get("spans", []))
        if ("页" in txt) or txt.strip().startswith("《"):
            ys.append(b["bbox"][1])
    return min(ys) if ys else page.rect.height * 0.93


def apply(target_pdf, fill, out_path, src_dir=None, zoom=2.0):
    """把 fill 列表里的内容贴进 target，另存为 out_path。返回实际修补页数。"""
    src_dir = src_dir or os.path.dirname(os.path.abspath(target_pdf))
    T = pymupdf.open(target_pdf)
    cache = {}
    done = 0
    for it in fill:
        pno = it["page"]
        if not (1 <= pno <= T.page_count):
            continue
        sname = it["src"]
        if sname not in cache:
            cache[sname] = pymupdf.open(os.path.join(src_dir, sname))
        S = cache[sname]
        if not (1 <= it["srcpage"] <= S.page_count):
            continue
        sp, tp = S[it["srcpage"] - 1], T[pno - 1]
        y_s = footer_top(sp) - 1.5
        y_t = footer_top(tp) - 1.5
        if y_s < 20 or y_t < 20:
            continue
        pix = sp.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom),
                            clip=pymupdf.Rect(0, 0, sp.rect.width, y_s))
        tp.insert_image(pymupdf.Rect(0, 0, tp.rect.width, y_t), stream=pix.tobytes("png"))
        done += 1
        log("    补 p%-3d ← %s 第 %d 页" % (pno, sname[:34], it["srcpage"]))
    T.save(out_path, garbage=3, deflate=True)
    T.close()
    for d in cache.values():
        try:
            d.close()
        except Exception:
            pass
    return done


def course_key(path):
    """从文件名猜「讲义名」：去日期前缀，取 _N_ 后的真实课件名，再去掉（2）这种序号。"""
    import re

    stem = os.path.splitext(os.path.basename(path))[0]
    stem = re.sub(r"^\d{4}-\d{2}-\d{2}[ _]+", "", stem)
    m = re.search(r"_\d+_(.+)$", stem)            # 一课多课件：课时名_1_真实课件名
    if m:
        stem = m.group(1)
    stem = re.sub(r"[（(]\d+[)）]$", "", stem)     # 同一讲义的第 N 次课
    return sanitize(stem).strip()


def sources_for(target, all_pdfs, cross=False):
    """给 target 挑参考源。

    默认只用同一份讲义的其他课时（course_key 相同）—— 跨讲义补页几乎必错，
    因为不同课程之间总会有互相「看着像」的页。加 cross=True 才把全目录当候选。
    同讲义内部再按页码总量从小到大排，短文件优先（匹配代价低、更可能是同一版）。
    """
    key = course_key(target)
    rest = [p for p in all_pdfs if os.path.abspath(p) != os.path.abspath(target)]
    same = [p for p in rest if course_key(p) == key]
    if not cross:
        return same
    other = [p for p in rest if course_key(p) != key]
    return same + other
