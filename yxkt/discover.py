"""发现课程与课时：接口嗅探优先，界面点击兜底。"""
import json
import time

from .util import log


COURSE_TAB_TEXTS = ["我听的课", "我的课程", "我学的课", "我教的课"]


def _walk_dicts(obj):
    if isinstance(obj, dict):
        yield obj
        for v in obj.values():
            yield from _walk_dicts(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _walk_dicts(v)


def _pick_name(d):
    for k in ("course_name", "courseName", "name", "title", "course_title"):
        v = d.get(k)
        if isinstance(v, str) and v.strip():
            return v.strip()
    return None


def _pick_classroom(d):
    for k in ("classroom_id", "classroomId", "classroomID", "classroom"):
        v = d.get(k)
        if isinstance(v, (int, str)) and str(v).strip() not in ("", "None"):
            return str(v).strip()
    return None


FETCH_JSON = """async (p)=>{try{const r=await fetch(p,{credentials:'include'});
  return {s:r.status, t:await r.text()};}catch(e){return {s:0,t:String(e)}}}"""


def api_courses(page, identity=2):
    """直接调课程列表接口（稳，不依赖页面时机）。

    identity=2 是「我听的课」，identity=1 是「我教的课」——学生账号后者为空，
    以前靠嗅探+点「我听的课」标签，页面走缓存或顺序不对就读不到课。
    返回 [{"name", "classroom_id"}]，失败返回 []。
    """
    try:
        d = page.evaluate(FETCH_JSON, "/v2/api/web/courses/list?identity=%d" % identity)
    except Exception as e:
        log("课程接口调用失败：%s" % e, tag="[课程]")
        return []
    if d.get("s") != 200:
        log("课程接口 HTTP %s" % d.get("s"), tag="[课程]")
        return []
    try:
        j = json.loads(d.get("t") or "{}")
    except Exception:
        return []
    data = j.get("data") if isinstance(j, dict) else None
    lst = data.get("list") if isinstance(data, dict) else None
    if not isinstance(lst, list):
        return []
    out, seen = [], set()
    for c in lst:
        if not isinstance(c, dict):
            continue
        nm = _pick_name(c)
        cr = _pick_classroom(c)
        if not nm or not cr or (cr, nm) in seen:
            continue
        seen.add((cr, nm))
        out.append({"name": nm, "classroom_id": cr})
    if out:
        log("从接口拿到 %d 门课程（identity=%d）" % (len(out), identity), tag="[课程]")
    return out


def sniff_courses(page, timeout=12.0):
    """找账号里的课程：先直接调接口，拿不到再退回「监听 XHR + 点标签」。

    不依赖具体接口路径的老办法留作兜底，雨课堂前端换版本也还能用。
    """
    items = api_courses(page, identity=2)
    if items:
        return items

    seen = []

    def on_resp(resp):
        try:
            u = resp.url
            if "/api/" not in u or resp.status != 200:
                return
            ct = (resp.headers or {}).get("content-type", "")
            if "json" not in ct:
                return
            data = resp.json()
        except Exception:
            return
        items = []
        for d in _walk_dicts(data):
            nm, cr = _pick_name(d), _pick_classroom(d)
            if nm and cr:
                items.append({"name": nm, "classroom_id": cr})
        if items:
            seen.append((u, items))

    page.on("response", on_resp)
    try:
        switch_student_tab(page)
        end = time.time() + timeout
        while time.time() < end:
            page.wait_for_timeout(500)
    finally:
        try:
            page.remove_listener("response", on_resp)
        except Exception:
            pass

    if not seen:
        return []
    # 取命中条数最多、且去重后最像课程列表的那份
    best = max(seen, key=lambda x: len(x[1]))
    uniq, got = [], set()
    for it in best[1]:
        key = (it["classroom_id"], it["name"])
        if key in got:
            continue
        got.add(key)
        uniq.append(it)
    log("从接口嗅探到 %d 门课程（%s）" % (len(uniq), best[0].split("?")[0][-60:]), tag="[课程]")
    return uniq


def switch_student_tab(page):
    """切到「我听的课」视图。"""
    js = """(texts)=>{
      const want = new Set(texts);
      const out=[];
      for(const el of document.querySelectorAll('body *')){
        const t=(el.innerText||'').trim();
        if(!want.has(t)) continue;
        const r=el.getBoundingClientRect();
        if(r.width<2||r.height<2) continue;
        const st=getComputedStyle(el);
        if(st.visibility==='hidden'||st.display==='none'||parseFloat(st.opacity)<0.05) continue;
        out.push({x:r.x+r.width/2,y:r.y+r.height/2,t});
      }
      return out;
    }"""
    try:
        cands = page.evaluate(js, COURSE_TAB_TEXTS)
    except Exception:
        cands = []
    if not cands:
        return False
    # 按 COURSE_TAB_TEXTS 的优先序挑（「我听的课」优先于「我教的课」），别按 DOM 顺序乱点
    order = {t: i for i, t in enumerate(COURSE_TAB_TEXTS)}
    cands.sort(key=lambda c: order.get(c.get("t"), 99))
    c = cands[0]
    page.mouse.click(c["x"], c["y"])
    page.wait_for_timeout(2000)
    return True


def find_course_by_text(page, keyword):
    """在课程列表里按名称点进课程，返回 classroom_id（从 URL 解析）。"""
    js = """(kw)=>{
      const out=[];
      for(const el of document.querySelectorAll('body *')){
        const t=(el.innerText||'').trim();
        if(t.length>60 || t.indexOf(kw)===-1) continue;
        let child=false;
        for(const c of el.children){ if(((c.innerText||'').trim()).indexOf(kw)!==-1){child=true;break;} }
        if(child) continue;
        const r=el.getBoundingClientRect();
        if(r.width<2||r.height<2) continue;
        const st=getComputedStyle(el);
        if(st.visibility==='hidden'||st.display==='none'||parseFloat(st.opacity)<0.05) continue;
        out.push({x:r.x+r.width/2,y:r.y+r.height/2,t:t.slice(0,50)});
      }
      return out;
    }"""
    for _ in range(12):
        cands = page.evaluate(js, keyword)
        if cands:
            page.mouse.click(cands[0]["x"], cands[0]["y"])
            page.wait_for_timeout(2500)
            return page.url
        page.wait_for_timeout(1000)
    return None


def classroom_id_from_url(url):
    import re

    m = re.search(r"/(?:classroom|studentLog|student-lesson-report|studentCards)/(\d+)", url or "")
    return m.group(1) if m else None


def fetch_lessons(page, site, classroom_id, max_pages=60):
    """拉学习日志（全部日志）里的活动列表。"""
    tpl = site["paths"]["logs"]
    rows, page_no = [], 0
    while page_no < max_pages:
        path = tpl.format(classroom_id=classroom_id, page=page_no)
        try:
            data = page.evaluate(
                """async (p)=>{const r=await fetch(p,{credentials:'include'});return {s:r.status, t:await r.text()};}""",
                path,
            )
        except Exception as e:
            log("拉取日志失败：%s" % e, tag="[课时]")
            break
        if data["s"] != 200:
            log("拉取日志 HTTP %s" % data["s"], tag="[课时]")
            break
        try:
            j = json.loads(data["t"])
        except Exception:
            break
        d = (j.get("data") or {})
        acts = d.get("activities") or []
        if not acts:
            break
        for a in acts:
            rows.append({
                "id": a.get("id"),
                "type": a.get("type"),
                "title": a.get("title") or "",
                "courseware_id": a.get("courseware_id") or a.get("coursewareId"),
                "ts": a.get("create_time") or 0,
            })
        if not d.get("has_more"):
            break
        page_no += 1
    return rows


def lesson_date(ts_ms):
    try:
        return time.strftime("%Y-%m-%d", time.localtime(ts_ms / 1000))
    except Exception:
        return "0000-00-00"


def lesson_url(site, classroom_id, lesson):
    """课堂回顾类（type 2/14）的课时页地址。"""
    kind = "lesson_cards" if lesson["type"] == 2 else "lesson_report"
    return site["base"] + site["paths"][kind].format(
        classroom_id=classroom_id,
        courseware_id=lesson["courseware_id"],
        activity_id=lesson["id"],
    )


COURSEWARE_TYPES = (2, 14)  # 2=课堂测验/课件页, 14=课堂回顾；其余是练习/通知，不含课件
