"""命令行入口。

    yxkt login                      打开浏览器登录（只需一次）
    yxkt courses                    列出账号里的课程
    yxkt export --course 马原        导出某门课所有课件 PDF
    yxkt fix --dir <目录>            用同门课其他课件补齐空白页
    yxkt check --dir <目录>          空白页自检
    yxkt report --dir <目录>         生成清单
"""
import argparse
import os
import sys
import tempfile
import time

from . import __version__ as CURRENT_VERSION
from . import align_fill, browser, discover, print_export, report, sites, updater
from .paths import data_home_info, profile_dir
from .util import ask, blank_pages, emit, ensure_dir, human_size, log, sanitize


def resolve_profile(arg=None):
    """--profile 显式指定优先；否则用自动探测到的可写数据目录下的 profile。"""
    if arg:
        return os.path.abspath(arg)
    return profile_dir()


def _open_browser(args):
    site = sites.load(args.sites)[args.site]
    info = data_home_info()
    if info.get("fallback") and not args.profile:
        log("提示：默认数据目录 %s 不可写，已自动改用 %s" % (info["default"], info["path"]))
    profile = resolve_profile(args.profile)
    args.profile = profile
    try:
        ensure_dir(profile)
    except PermissionError as e:
        raise RuntimeError(
            "数据目录没有写入权限：%s（%s）。请检查杀毒软件拦截，"
            "或设置环境变量 YXKT_HOME 指向可写目录（如 D:\\yxkt-data）后重开。" % (profile, e))
    pw, ctx, page = browser.launch(profile, browser=args.browser, headless=args.headless)
    ctx.set_default_timeout(60000)
    page.goto(site["base"] + site["paths"]["index"], wait_until="domcontentloaded", timeout=90000)
    page.wait_for_timeout(2000)
    return pw, ctx, page, site


def cmd_login(args):
    pw, ctx, page, site = _open_browser(args)
    log("=" * 60)
    log("浏览器已打开。请在窗口里用微信或雨课堂 App 扫码登录。")
    log("登录状态会保存在：%s" % os.path.abspath(args.profile))
    log("=" * 60)
    ok = browser.wait_login(page, site, timeout=args.timeout)
    log("登录结果：%s" % ("已登录" if ok else "超时，未检测到登录状态"))
    ctx.close()
    pw.stop()
    return 0 if ok else 1


def cmd_courses(args):
    pw, ctx, page, site = _open_browser(args)
    if not browser.is_logged_in(page):
        if not browser.wait_login(page, site, timeout=args.timeout):
            log("✗ 看起来还没登录成功（等超时了）。先在「① 登录」里扫码，再回来读课程列表。")
            emit("fatal", error="not logged in", hint="在「① 登录」里扫码登录后再试一次。")
            ctx.close()
            pw.stop()
            return 2
    courses = discover.sniff_courses(page)
    if not courses:
        log("接口和嗅探都没拿到课程，再点一次「我听的课」试试……")
        discover.switch_student_tab(page)
        courses = discover.sniff_courses(page, timeout=8)
    print()
    print("%-4s %-46s %s" % ("#", "课程名", "classroom_id"))
    print("-" * 72)
    for i, c in enumerate(courses, 1):
        print("%-4d %-46s %s" % (i, c["name"][:44], c["classroom_id"]))
    print()
    log("共 %d 门课程。导出用：yxkt export --course <课程名关键词>" % len(courses))
    emit("courses", items=courses)
    ctx.close()
    pw.stop()
    return 0


def _resolve_course(page, site, keyword):
    """先用接口拿课程再匹配，匹配不到再退回界面点击。返回 (name, classroom_id)。"""
    courses = discover.sniff_courses(page)
    if courses:
        exact = [c for c in courses if c["name"] == keyword]
        if exact:
            return exact[0]["name"], exact[0]["classroom_id"]
        hit = [c for c in courses if keyword in c["name"]]
        if hit:
            hit.sort(key=lambda c: len(c["name"]))
            return hit[0]["name"], hit[0]["classroom_id"]
        log("接口里没有含「%s」的课程，改从界面找" % keyword)
        log("当前账号的课程有：")
        for c in courses:
            log("    · %s" % c["name"])

    log("从界面点击课程「%s」……" % keyword)
    url = discover.find_course_by_text(page, keyword)
    cid = discover.classroom_id_from_url(url or "")
    if cid:
        return keyword, cid
    return None, None


def _dedupe_records(records):
    """同一份文件只保留最新一条记录。

    重跑 / --force 时旧 manifest 里已有同名记录，直接累加会让「导出完成：N 份」
    越跑越多；按 file 去重（没有 file 的失败记录按 lesson 去重）。
    """
    out, idx = [], {}
    for r in records:
        if not isinstance(r, dict):
            continue
        key = r.get("file") or ("none:" + str(r.get("lesson") or ""))
        if key in idx:
            out[idx[key]] = r
        else:
            idx[key] = len(out)
            out.append(r)
    return out


def cmd_export(args):
    out_dir = ensure_dir(os.path.abspath(args.out))
    pw, ctx, page, site = _open_browser(args)
    if not browser.is_logged_in(page):
        if not browser.wait_login(page, site, timeout=args.timeout):
            log("✗ 还没登录成功，导出停下了。先在「① 登录」里扫码，再回来点导出。")
            emit("fatal", error="not logged in", hint="在「① 登录」里扫码登录后再试一次。")
            ctx.close()
            pw.stop()
            return 2

    name, cid = _resolve_course(page, site, args.course)
    if not cid:
        log("✗ 没找到课程「%s」。先跑 `yxkt courses` 看看有哪些课。" % args.course)
        ctx.close()
        pw.stop()
        return 2
    log("课程：%s  (classroom_id=%s)" % (name, cid))

    lessons = discover.fetch_lessons(page, site, cid)
    targets = [x for x in lessons if x["type"] in discover.COURSEWARE_TYPES]
    # 按时间正序，导出时文件名日期递增，方便看进度
    targets.sort(key=lambda x: x["ts"])
    if args.only:
        targets = [x for x in targets if args.only in (x["title"] or "")]
    if args.limit:
        targets = targets[: args.limit]

    log("学习日志共 %d 条活动，含课件的 %d 条" % (len(lessons), len(targets)))
    emit("total", n=len(targets), course=name, out=out_dir)
    if not targets:
        log("✗ 没有可导出的课时（这门课可能还没有课件，或「只要标题含」把课时都筛掉了）")
        emit("fatal", error="no lessons", hint="把「只要标题含」留空再试，或确认这门课已经有上课记录。")
        ctx.close()
        pw.stop()
        return 2
    if args.dry_run:
        for x in targets:
            print("  %s  type=%-2s %s" % (discover.lesson_date(x["ts"]), x["type"], x["title"]))
        ctx.close()
        pw.stop()
        return 0

    manifest_path = os.path.join(out_dir, "_manifest.json")
    records = report.read_manifest(manifest_path)
    log("输出目录：%s" % out_dir)

    for i, a in enumerate(targets, 1):
        date = discover.lesson_date(a["ts"])
        lesson = "%s %s" % (date, a["title"])
        stem = sanitize(lesson)
        log("[%d/%d] %s" % (i, len(targets), lesson))
        emit("lesson", i=i, n=len(targets), name=lesson)
        if os.path.exists(os.path.join(out_dir, stem + ".pdf")) and not args.force:
            log("    已有同名文件，跳过（--force 可重导）")
            continue
        try:
            recs = print_export.export_lesson(page, ctx, discover.lesson_url(site, cid, a), out_dir, stem)
        except Exception as e:
            log("    ✗ 出错：%s" % e)
            recs = []
        for r in recs:
            r.update({"lesson": lesson, "date": date, "activity_id": a["id"], "type": a["type"]})
        records = _dedupe_records(records + recs)
        for r in recs:
            emit("file", name=r.get("name"), pages=r.get("pdf_pages"), bytes=r.get("bytes"),
                 broken=r.get("broken") or [], courseware=r.get("courseware"))
        if not recs:
            records = _dedupe_records(records + [{
                "lesson": lesson, "date": date, "file": None,
                "note": "该课时没有可打印的课件"}])
            log("    ！ 这个课时没导出任何课件（可能只有练习/通知，或课件不可打印）")
        report.write_manifest(manifest_path, records)

    ok = [r for r in records if r.get("file") and r.get("bytes", 0) > 5000]
    bad = [r for r in ok if r.get("broken")]
    log("=" * 60)
    log("导出完成：%d 份 PDF，%d 页，%s" % (
        len(ok), sum(r.get("pdf_pages", 0) for r in ok),
        human_size(sum(r.get("bytes", 0) for r in ok))))
    emit("done", files=len(ok), pages=sum(r.get("pdf_pages", 0) for r in ok),
         bytes=sum(r.get("bytes", 0) for r in ok), broken=len(bad),
         out=out_dir, course=name)
    if bad:
        log("其中 %d 份存在空白页：%s" % (len(bad), ", ".join(r["name"] for r in bad)))
        log("可以跑：yxkt fix --dir \"%s\"" % out_dir)
    if not args.no_report:
        report.write_list(out_dir, title="%s 课件导出清单" % name)
    ctx.close()
    pw.stop()
    return 0


def cmd_fix(args):
    folder = os.path.abspath(args.dir)
    if not os.path.isdir(folder):
        log("✗ 找不到这个文件夹：%s" % folder)
        emit("fatal", error="dir not found", hint="检查路径是否写错，或先在界面里选一个存在的文件夹。")
        return 2
    pdfs = report.list_pdfs(folder)
    if len(pdfs) < 2:
        log("目录里至少要有 2 份 PDF 才能互相补页（现在 %d 份）" % len(pdfs))
        return 2
    log("目录：%s（%d 份 PDF）" % (folder, len(pdfs)))
    total = 0
    for p in pdfs:
        _n, bad = blank_pages(p)
        if not bad:
            continue
        log("· %s 有 %d 页可疑空白 %s" % (os.path.basename(p), len(bad), bad))
        srcs = align_fill.sources_for(p, pdfs, cross=args.cross)
        if not srcs:
            log("    目录里没有同一份讲义的其他课时，跳过（可用 --cross 放宽）")
            continue
        log("    参考源 %d 份：%s" % (len(srcs), ", ".join(os.path.basename(x) for x in srcs)))
        plan = align_fill.plan(p, srcs)
        fills = [f for g in plan for f in g["fill"]]
        if not fills:
            log("    没有可对齐的参考页，保持原样")
            continue
        if args.apply:
            out = os.path.join(folder, "_fixed", os.path.basename(p))
            ensure_dir(os.path.dirname(out))
            n = align_fill.apply(p, fills, out, src_dir=folder)
            log("    已补 %d 页 → %s" % (n, out))
            emit("fill", file=os.path.basename(p), pages=n, applied=True)
            total += n
        else:
            for it in fills:
                log("    可补 p%d ← %s 第 %d 页" % (it["page"], it["src"][:30], it["srcpage"]))
            emit("fill", file=os.path.basename(p), pages=len(fills), applied=False)
    if args.apply:
        log("合计已补 %d 页，输出在 %s" % (total, os.path.join(folder, "_fixed")))
        emit("done", applied=True, pages=total, out=os.path.join(folder, "_fixed"))
    else:
        log("以上是预演。加 --apply 才会真正写文件（输出到 %s）" % os.path.join(folder, "_fixed"))
        emit("done", applied=False, pages=total)
    return 0


def cmd_check(args):
    folder = os.path.abspath(args.dir)
    if not os.path.isdir(folder):
        log("✗ 找不到这个文件夹：%s" % folder)
        emit("fatal", error="dir not found", hint="检查路径是否写错，或先在界面里选一个存在的文件夹。")
        return 2
    hits = report.write_scan(folder, threshold=args.threshold)
    emit("scan", hits=[{"name": n, "pages": p, "bad": b} for n, p, b in hits],
         total=len(report.list_pdfs(folder)), dir=folder)
    if args.grid:
        for name, _n, bad in hits:
            spec = ",".join(str(x) for x in bad)
            out = os.path.join(folder, "_grid", os.path.splitext(name)[0] + "_bad.png")
            p = report.grid(os.path.join(folder, name), spec, out)
            if p:
                log("  预览图：%s" % p)
    return 0


def cmd_verify(args):
    """对照平台学习日志，核对本地目录里课时是不是导全了（需要联网/登录）。"""
    folder = os.path.abspath(args.dir)
    if not os.path.isdir(folder):
        log("✗ 找不到这个文件夹：%s" % folder)
        emit("fatal", error="dir not found", hint="检查路径是否写错，或先在界面里选一个存在的文件夹。")
        return 2
    manifest = os.path.join(folder, "_manifest.json")
    if not os.path.exists(manifest):
        log("✗ 这个目录里没有 _manifest.json（只有用本工具导出的目录才有），没法逐条核对。")
        emit("fatal", error="no manifest", hint="选导出生成的文件夹（里面应该有 _manifest.json）。")
        return 2
    records = report.read_manifest(manifest)
    done = {}          # activity_id -> [该课时导出的所有文件记录]（一课可能多课件）
    for r in records:
        if r.get("file") and (r.get("bytes") or 0) > 5000:
            done.setdefault(str(r.get("activity_id")), []).append(r)
    course_kw = args.course or os.path.basename(os.path.normpath(folder))
    log("对照平台课时……（课程关键词：%s）" % course_kw)

    pw, ctx, page, site = _open_browser(args)
    try:
        if not browser.is_logged_in(page):
            if not browser.wait_login(page, site, timeout=args.timeout):
                log("✗ 还没登录成功，核对停下了。先在「① 登录」里扫码，再回来试一次。")
                emit("fatal", error="not logged in", hint="在「① 登录」里扫码登录后再试一次。")
                return 2
        name, cid = _resolve_course(page, site, course_kw)
        if not cid:
            log("✗ 没找到课程「%s」。用 --course 指定课程名里的一段字，或把目录改回课程名。" % course_kw)
            emit("fatal", error="course not found", hint="用 --course 指定课程名里的一段字再试。")
            return 2
        lessons = discover.fetch_lessons(page, site, cid)
    finally:
        try:
            ctx.close()
            pw.stop()
        except Exception:
            pass

    targets = sorted([x for x in lessons if x["type"] in discover.COURSEWARE_TYPES],
                     key=lambda x: x["ts"])
    lines = ["%s · 课时完整核对" % name,
             "生成时间：%s" % time.strftime("%Y-%m-%d %H:%M"),
             "对照：平台学习日志里的课时（含课件） vs 本地已导出的 PDF",
             "=" * 66]
    missing, covered = [], 0
    for t in targets:
        d = discover.lesson_date(t["ts"])
        rs = done.get(str(t["id"]))
        if rs:
            covered += 1
            lines.append("✓ %s  %s   %d 份 / %d 页" % (
                d, t["title"], len(rs), sum(x.get("pdf_pages") or 0 for x in rs)))
            for x in sorted(rs, key=lambda z: z.get("name") or ""):
                lines.append("      · %s（%d 页）" % (x.get("name"), x.get("pdf_pages") or 0))
        else:
            missing.append(t)
            lines.append("✗ %s  %s   —— 平台有，本地没有成功导出" % (d, t["title"]))
    ids = {str(t["id"]) for t in targets}
    extra = [r for aid, rs in done.items() if aid not in ids for r in rs]
    if extra:
        lines.append("")
        lines.append("本地另有 %d 份，平台当前列表里已没有对应活动（可能被老师删了或改了活动）：" % len(extra))
        for r in extra:
            lines.append("      · %s" % r.get("name"))
    all_done = [r for rs in done.values() for r in rs]
    lines += ["=" * 66,
              "平台课时 %d 个，本地覆盖 %d 个，缺 %d 个；文件合计 %d 份（%d 页）" % (
                  len(targets), covered, len(missing), len(all_done),
                  sum(r.get("pdf_pages") or 0 for r in all_done))]
    out = os.path.join(folder, "01_课时完整核对.txt")
    with open(out, "w", encoding="utf-8-sig") as f:
        f.write("\n".join(lines) + "\n")
    log("平台课时：%d 个 | 已导出：%d 个 | 缺：%d 个 → %s" % (
        len(targets), covered, len(missing), out))
    if missing:
        for t in missing:
            log("    ✗ 缺：%s %s" % (discover.lesson_date(t["ts"]), t["title"]))
        log("    重新导出一次即可补上（已导出的会自动跳过）。")
    else:
        log("✓ 课时已经导全了。")
    emit("verify", total=len(targets), covered=covered,
         missing=[{"date": discover.lesson_date(t["ts"]), "title": t["title"]} for t in missing],
         out=out)
    return 0


def cmd_report(args):
    folder = os.path.abspath(args.dir)
    report.write_list(folder, title=args.title or "课件导出清单")
    return 0


def cmd_update(args):
    """检查 GitHub 最新 Release；有新版本就下载 zip 覆盖程序目录（保留 .venv 与用户数据）。"""
    cur = CURRENT_VERSION
    log("当前版本 v%s，正在检查 GitHub 最新版本……" % cur)
    try:
        info = updater.fetch_latest()
    except Exception as e:
        log("✗ 检查更新失败：%s" % e)
        log("  → 多半是连不上 GitHub；可手动到 %s 下载 zip 覆盖解压。" % updater.RELEASES_PAGE)
        return 3
    log("最新版本：%s（%s）" % (info.get("tag") or "未知", info.get("name") or ""))
    if not updater.is_newer(info.get("version"), cur):
        log("✓ 已是最新版本（v%s），不用更新。" % cur)
        return 0
    log("发现新版本 %s，更新说明：" % info.get("tag"))
    for line in (info.get("notes") or "").strip().splitlines()[:16]:
        log("    " + line)
    if args.check:
        if info.get("zip_url"):
            log("更新包：%s" % info["zip_url"])
        log("加 --yes 可直接下载并覆盖更新（也可在图形界面「使用说明」→「检查更新」一键升级）。")
        return 0
    if not info.get("zip_url"):
        log("✗ 这个 Release 没有 zip 附件，请手动下载：%s" % updater.RELEASES_PAGE)
        return 3
    if not args.yes and ask("现在下载并覆盖更新？[y/N] ", "n").strip().lower() not in ("y", "yes"):
        log("已取消。")
        return 0
    tmp = os.path.join(tempfile.gettempdir(), "yxkt-update-%s.zip" % (info.get("version") or "new"))
    last = [-1]

    def prog(got, total):
        pct = int(got * 100 / total) if total else -1
        bucket = pct // 20 if pct >= 0 else -1
        if bucket != last[0]:
            last[0] = bucket
            log("  下载中 %s" % (("%d%%（%.0f / %.0f KB）" % (pct, got / 1024.0, total / 1024.0))
                                if pct >= 0 else "%.0f KB" % (got / 1024.0)))

    try:
        log("正在下载更新包 %s ……" % (info.get("zip_name") or ""))
        updater.download(info["zip_url"], tmp, progress=prog)
        count, bak = updater.apply_zip(tmp)
    except Exception as e:
        log("✗ 更新失败：%s" % e)
        log("  → 旧版本仍可正常使用；也可手动到 %s 下载 zip 覆盖解压。" % updater.RELEASES_PAGE)
        return 3
    finally:
        try:
            os.remove(tmp)
        except Exception:
            pass
    log("✓ 已更新到 %s：覆盖 %d 个程序文件，旧文件备份在 %s" % (info.get("tag"), count, bak))
    log("登录状态、设置、Python 环境都没有动；重新打开软件（或重启图形界面）就是新版本。")
    return 0


def build_parser():
    ap = argparse.ArgumentParser(prog="yxkt", description="雨课堂课件 PDF 下载器")
    ap.add_argument("--profile", default=None,
                    help="浏览器配置目录（登录态存这里）；默认自动选可写的数据目录")
    ap.add_argument("--browser", default="auto", help="auto/msedge/chrome/chromium")
    ap.add_argument("--headless", action="store_true", help="无头模式（登录时别用）")
    ap.add_argument("--site", default="changjiang", help="changjiang / www")
    ap.add_argument("--sites", default=None, help="自定义 sites.json 路径")
    ap.add_argument("--timeout", type=float, default=None, help="等待登录的秒数，默认一直等")
    sub = ap.add_subparsers(dest="cmd", required=True)

    lg = sub.add_parser("login", help="打开浏览器并登录")
    cs = sub.add_parser("courses", help="列出课程")
    for p in (lg, cs):
        # 让 `yxkt login --timeout 600` 这种写在子命令后面的写法也能用
        p.add_argument("--timeout", type=float, default=argparse.SUPPRESS, help="等待登录的秒数")
        p.add_argument("--site", default=argparse.SUPPRESS, help="changjiang / www")

    e = sub.add_parser("export", help="导出某门课的全部课件")
    e.add_argument("--course", required=True, help="课程名关键词，如 马原")
    e.add_argument("--out", default="雨课堂课件", help="输出目录")
    e.add_argument("--only", default=None, help="只导标题含该词的课时")
    e.add_argument("--limit", type=int, default=0, help="只导前 N 个课时")
    e.add_argument("--force", action="store_true", help="已有同名文件也重导")
    e.add_argument("--dry-run", action="store_true", help="只列出会导哪些课时")
    e.add_argument("--no-report", action="store_true", help="不生成清单")

    f = sub.add_parser("fix", help="用同门课其他课件补齐空白页")
    f.add_argument("--dir", required=True)
    f.add_argument("--cross", action="store_true", help="允许跨讲义找参考页（默认只认同讲义）")
    f.add_argument("--apply", action="store_true", help="真正写文件（默认只预演）")

    c = sub.add_parser("check", help="空白页自检")
    c.add_argument("--dir", required=True)
    c.add_argument("--threshold", type=float, default=3.0)
    c.add_argument("--grid", action="store_true", help="把可疑页拼成预览图")

    v = sub.add_parser("verify", help="对照平台核对课时是否导全（需联网/登录）")
    v.add_argument("--dir", required=True)
    v.add_argument("--course", default=None, help="课程名关键词；默认用文件夹名")

    r = sub.add_parser("report", help="生成清单")
    r.add_argument("--dir", required=True)
    r.add_argument("--title", default=None)

    up = sub.add_parser("update", help="检查并自动更新到最新版本（覆盖程序文件，保留 .venv 与用户数据）")
    up.add_argument("--check", action="store_true", help="只检查有没有新版本，不下载")
    up.add_argument("--yes", action="store_true", help="跳过确认，直接下载并覆盖")
    return ap


def friendly_error(e):
    """把常见异常翻译成「人话 + 下一步怎么办」。认不出来的返回 None。"""
    name = type(e).__name__
    s = str(e) or ""
    low = s.lower()
    if isinstance(e, ImportError) or "modulenotfound" in low:
        return "缺运行库（%s）。双击「一键安装依赖.bat」，或在命令行运行 pip install -r requirements.txt" % s
    if "executable doesn't exist" in low or "playwright install" in low:
        return "浏览器内核还没装好。运行 python -m playwright install chromium 补一下（或直接装 Edge 后用 --browser msedge）"
    if "启动浏览器失败" in s:
        return "没能启动浏览器。请确认电脑上装了 Microsoft Edge 或 Google Chrome，然后重试。"
    if "target page, context or browser has been closed" in low or "browser has been closed" in low:
        return "浏览器窗口被关掉了，正在做的事就中断了。重新点一次按钮即可（已导出的文件不会丢）。"
    if "not logged in" in low or "未登录" in s:
        return "看起来还没登录。先回到第 1 步扫码登录，再重试。"
    if "timeout" in low or name in ("TimeoutError", "PlaywrightTimeoutError"):
        return "等待超时了：网络慢、页面没加载出来，或者需要重新登录。稍等片刻再试一次。"
    if isinstance(e, PermissionError):
        return ("没有权限读写这个位置：%s。"
                "登录/读课程遇到：多半是杀毒软件或系统策略拦了，把程序目录加白名单，"
                "或设环境变量 YXKT_HOME 指向可写目录（如 D:\\yxkt-data）后重开；"
                "导出/体检遇到：换一个文件夹（比如桌面或 D 盘）再试。" % s)
    if "user data directory is already in use" in low or "processsingleton" in low or "lockfile" in low:
        return "浏览器配置目录正被另一个窗口占用。把之前弹出的浏览器窗口全部关掉，再重试。"
    if isinstance(e, FileNotFoundError) or "no such file" in low or "filenotfound" in low:
        return "找不到文件或目录：%s。检查路径有没有写错（或者那个文件夹还没建）。" % s
    if "connection" in low and ("refused" in low or "reset" in low):
        return "连不上雨课堂（网络被拦或断网）。检查网络 / 校园网，关掉代理软件后再试。"
    return None


def main(argv=None):
    args = build_parser().parse_args(argv)
    handlers = {
        "login": cmd_login,
        "courses": cmd_courses,
        "export": cmd_export,
        "fix": cmd_fix,
        "check": cmd_check,
        "verify": cmd_verify,
        "report": cmd_report,
        "update": cmd_update,
    }
    try:
        return handlers[args.cmd](args)
    except KeyboardInterrupt:
        log("已中断。")
        emit("abort")
        return 130
    except Exception as e:  # noqa: BLE001 - 顶层兜底，交给界面显示人话
        first = (str(e) or type(e).__name__).splitlines()
        log("✗ 出错了：%s" % (first[0][:200] if first else type(e).__name__))
        hint = friendly_error(e)
        if hint:
            log("  → %s" % hint)
        emit("fatal", error=(str(e) or type(e).__name__)[:400], hint=hint or "")
        return 3


if __name__ == "__main__":
    sys.exit(main())
