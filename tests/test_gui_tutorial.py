"""v2.3 新手引导回归：首次自动弹出 / 10 步翻页 / 切页高亮复现按钮 / 完成与跳过 / 可重放 / 重置外观不重弹。"""
import os
import shutil
import sys
import time

os.environ["YXKT_NO_TUTORIAL"] = "1"   # 测试里手动开关引导，不让它自己弹
os.environ["YXKT_NO_UPDATE_CHECK"] = "1"   # 回归测试不联网检查更新

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import yxkt_gui  # noqa: E402


def run():
    try:
        app = yxkt_gui.App()
    except Exception as e:  # 没有图形界面环境（CI/无头）就跳过
        print("skip: 无法创建窗口 ->", e)
        return 0

    app.update()
    ok = True

    def chk(name, cond):
        nonlocal ok
        ok = ok and bool(cond)
        print(("ok   " if cond else "FAIL ") + name)

    # 1 自动弹出条件：只有没看过、且没被环境变量关掉时才自动放
    app.cfg["tutorial_done"] = False
    os.environ.pop("YXKT_NO_TUTORIAL", None)
    chk("没看过时满足自动弹出条件", app._tutorial_auto() is True)
    app.cfg["tutorial_done"] = True
    chk("看过之后不再自动弹", app._tutorial_auto() is False)
    os.environ["YXKT_NO_TUTORIAL"] = "1"
    app.cfg["tutorial_done"] = False
    chk("环境变量可关闭自动引导", app._tutorial_auto() is False)

    # 2 打开引导
    base = yxkt_gui.F_BASE[1]
    app.start_tutorial()
    app.update()
    time.sleep(0.25)
    app.update()
    chk("引导已打开", app.tut is not None)
    chk("共 10 步", app.tut is not None and len(app.tut.steps) == 10)
    chk("遮罩画布铺满窗口",
        app.tut.cv.winfo_width() == app.winfo_width() and app.tut.cv.winfo_height() == app.winfo_height())
    chk("第一步有聚光高亮", app.tut.cur_rect is not None and app.tut._hole is not None)
    chk("画布画出了注释与按钮",
        len(app.tut.cv.find_withtag("tut_next")) >= 1 and len(app.tut.cv.find_withtag("tut_skip")) >= 1)
    app.zoom(1)
    app.update()
    chk("引导中缩放被拦住", app.tut is not None and yxkt_gui.F_BASE[1] == base)

    # 3 翻页
    app.tut.next()
    app.update()
    time.sleep(0.2)
    app.update()
    chk("下一步到第 2 步", app.tut.idx == 1)
    chk("第 2 步高亮左侧登录", app.tut.cur_rect is not None and app.tut.cur_rect[0] < 300)
    app.tut.prev()
    app.update()
    time.sleep(0.2)
    app.update()
    chk("上一步回第 1 步", app.tut.idx == 0)
    app.tut.prev()
    chk("第一步再点上一页不动", app.tut.idx == 0)

    # 4 第 7 步切到个性化页并高亮「重看新手引导」按钮
    while app.tut and app.tut.idx < 6:
        app.tut.next()
        app.update()
        time.sleep(0.15)
        app.update()
    chk("第 7 步切到个性化页", app.tut is not None and app.tut.idx == 6 and app.step == 4)
    r = app.tut.cur_rect if app.tut else None
    chk("高亮的是「重看新手引导」按钮",
        r is not None and abs(r[0] - (app.btn_tut.winfo_rootx() - app.winfo_rootx())) <= 2
        and abs((r[2] - r[0]) - app.btn_tut.winfo_width()) <= 2)
    chk("重看按钮在窗口可视范围内",
        r is not None and r[0] > 0 and r[2] < app.winfo_width() and r[3] < app.winfo_height())

    # 5 一直下一步到完成 → 记住已看过
    while app.tut:
        app.tut.next()
        app.update()
        time.sleep(0.15)
        app.update()
    chk("完成后关闭引导", app.tut is None)
    chk("完成后记住 tutorial_done", app.cfg.get("tutorial_done") is True)
    chk("完成后日志有提示", any("新手引导完成" in line for line, _t in app.history))
    chk("完成后回到登录页", app.step == 0)

    # 6 复现：从设置里再开一次 + 跳过
    app.start_tutorial()
    app.update()
    time.sleep(0.25)
    app.update()
    chk("可以从设置重放", app.tut is not None and app.tut.idx == 0)
    app.tut.skip()
    app.update()
    chk("跳过也会关闭", app.tut is None)
    chk("跳过写入日志", any("已跳过新手引导" in line for line, _t in app.history))

    # 7 恢复默认外观不重置「已看过」标记
    app.do_reset_cfg()
    app.update()
    chk("恢复默认外观保留已看过标记", app.cfg.get("tutorial_done") is True)

    app.destroy()
    print("\n结果：", "全部通过" if ok else "有失败项")
    return 0 if ok else 1


def main():
    cfg_path = yxkt_gui.CONFIG_PATH
    bak = cfg_path + ".tut_test_bak"
    had = os.path.exists(cfg_path)
    if had:
        shutil.copyfile(cfg_path, bak)
    try:
        return run()
    finally:
        try:
            if had:
                shutil.copyfile(bak, cfg_path)
                os.remove(bak)
            elif os.path.exists(cfg_path):
                os.remove(cfg_path)
        except Exception:
            pass


if __name__ == "__main__":
    sys.exit(main())
