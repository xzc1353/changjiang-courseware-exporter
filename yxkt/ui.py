"""界面操作层：按可见文字定位，用真实鼠标点击（绕过 window.open 拦截）。

雨课堂的「打印课件」用 window.open 开打印页，JS 的 el.click() 不算用户激活，
会被浏览器拦下 —— 必须用 page.mouse.click 在元素中心点一下。
"""
import time


LOCATE = r"""
([kw, exact, maxlen]) => {
  const out = [];
  for (const el of document.querySelectorAll('body *')) {
    const tag = el.tagName;
    if (tag === 'SCRIPT' || tag === 'STYLE' || tag === 'NOSCRIPT') continue;
    const t = (el.innerText || '').trim();
    if (!t || t.length > maxlen) continue;
    if (exact ? t !== kw : t.indexOf(kw) === -1) continue;
    let hasChild = false;
    for (const c of el.children) {
      const ct = (c.innerText || '').trim();
      if (exact ? ct === kw : (ct.indexOf(kw) !== -1 && ct.length <= maxlen)) { hasChild = true; break; }
    }
    if (hasChild) continue;
    el.scrollIntoView({block: 'center', inline: 'center'});
    const r = el.getBoundingClientRect();
    if (r.width < 2 || r.height < 2) continue;
    const st = getComputedStyle(el);
    if (st.visibility === 'hidden' || st.display === 'none' || parseFloat(st.opacity) < 0.05) continue;
    out.push({x: r.x + r.width / 2, y: r.y + r.height / 2, t: t.slice(0, 40)});
  }
  return out;
}
"""


def _frame_offset(frame):
    """iframe 内坐标 → 主页面视口坐标。"""
    try:
        if frame.parent_frame is None:
            return 0.0, 0.0
        bb = frame.frame_element().bounding_box()
        if bb:
            return bb["x"], bb["y"]
    except Exception:
        pass
    return 0.0, 0.0


def _frame_rank(f):
    """课堂回顾的正文在 iframe 里，优先在那里面找；其次主文档。"""
    try:
        if f.parent_frame is not None and "/lesson/" in (f.url or ""):
            return 0
        if f.parent_frame is None:
            return 1
    except Exception:
        pass
    return 2


def find_text(page, kw, exact=False, maxlen=200):
    hits = []
    for f in sorted(page.frames, key=_frame_rank):
        try:
            cands = f.evaluate(LOCATE, [kw, exact, maxlen])
        except Exception:
            continue
        if not cands:
            continue
        ox, oy = _frame_offset(f)
        for c in cands:
            hits.append({"x": c["x"] + ox, "y": c["y"] + oy, "t": c["t"]})
        return hits  # 只在第一个有命中的文档里点，避免跨文档误点
    return hits


def click_text(page, kw, exact=False, maxlen=200, wait=2000, tries=8, gap=800):
    for _ in range(tries):
        hits = find_text(page, kw, exact, maxlen)
        if hits:
            h = hits[0]
            page.mouse.click(h["x"], h["y"])
            if wait:
                page.wait_for_timeout(wait)
            return True
        page.wait_for_timeout(gap)
    return False


def click_tab(page, kw):
    """点标签页：先精确匹配，再退化为「以它开头的短文本」。"""
    if click_text(page, kw, exact=True, wait=2000, tries=3):
        return True
    return click_text(page, kw, exact=False, maxlen=8, wait=2000, tries=3)


LIST_JS = r"""
() => [...document.querySelectorAll('.ppt-list-item')].map(it => {
  const b = it.querySelector('.ppt-print');
  if (!b) return null;
  const r = b.getBoundingClientRect();
  if (r.width < 2 || r.height < 2) return null;
  return {name: (it.innerText || '').trim().split('\n')[0].trim(),
          x: r.x + r.width / 2, y: r.y + r.height / 2};
}).filter(Boolean)
"""


def list_items(page):
    """「打印课件」下拉里的多个课件（一课多课件时出现）。"""
    for f in sorted(page.frames, key=_frame_rank):
        try:
            items = f.evaluate(LIST_JS)
        except Exception:
            continue
        if items:
            ox, oy = _frame_offset(f)
            for it in items:
                it["x"] += ox
                it["y"] += oy
            return items
    return []


def has_items(page):
    try:
        return page.evaluate("()=>document.querySelectorAll('.ppt-list-item').length>0")
    except Exception:
        return False


def wait_any(page, fn, timeout=20.0, poll=1.0):
    end = time.time() + timeout
    while time.time() < end:
        v = fn()
        if v:
            return v
        page.wait_for_timeout(int(poll * 1000))
    return fn()
