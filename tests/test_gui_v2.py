"""v2 界面交互回归：双日志 / 侧栏日志开关 / 缩放字号保留状态 / 主题切换 / 圆角进度条 / 六页切换。"""
import os
import sys
import time

os.environ["YXKT_NO_TUTORIAL"] = "1"   # 回归测试不自动弹新手引导
os.environ["YXKT_NO_UPDATE_CHECK"] = "1"   # 回归测试不联网检查更新
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import yxkt_gui


def main():
    app = yxkt_gui.App()
    app.update()
    ok = True

    def chk(name, cond):
        nonlocal ok
        ok = ok and bool(cond)
        print(("ok   " if cond else "FAIL ") + name)

    # 1 双日志：log 同时写两份，history 有记录
    n0 = len(app.history)
    app._on_line("13:00:00 测试行 ✓ 一条成功日志")
    app._on_line("13:00:01 测试行 ✗ 一条失败日志")
    app.update()
    chk("history 增加 2 条", len(app.history) == n0 + 2)
    chk("左侧日志包含", "测试行" in app.txt_all.get("1.0", "end"))
    chk("底部日志包含", "测试行" in app.txt.get("1.0", "end"))

    # 2 侧栏/日志开关
    app.toggle_side()
    chk("隐藏侧栏后 1 个 pane", len(app.top_paned.panes()) == 1)
    app.toggle_side()
    chk("恢复侧栏后 2 个 pane", len(app.top_paned.panes()) == 2)
    app.toggle_log()
    chk("隐藏日志后 1 个 pane", len(app.root_paned.panes()) == 1)
    app.toggle_log()
    chk("恢复日志后 2 个 pane", len(app.root_paned.panes()) == 2)

    # 3 选课状态 + 缩放字号 + rebuild 后保留
    items = [{"name": "2308501", "classroom_id": "1"},
             {"name": "2026秋复变下午班", "classroom_id": "3"}]
    app.courses = items
    app.lst.delete(0, "end")
    for c in items:
        app.lst.insert("end", "   " + c["name"])
    app.lst.selection_set(1)
    app._on_pick()
    app.update()
    base = yxkt_gui.F_BASE[1]
    app.zoom(1)
    app.update()
    chk("zoom(+1) 字号 +1", yxkt_gui.F_BASE[1] == base + 1)
    chk("rebuild 后选课还在", app.sel_course and app.sel_course["name"] == "2026秋复变下午班")
    chk("rebuild 后第3步课程名还在", app.lb_course.cget("text") == "2026秋复变下午班")
    chk("rebuild 后日志还在", "测试行" in app.txt_all.get("1.0", "end"))
    chk("rebuild 后保存路径还在", "2026秋复变下午班" in app.ent_out.get())
    app.zoom(-1)
    app.update()
    chk("zoom(-1) 字号还原", yxkt_gui.F_BASE[1] == base)

    # 4 主题切换
    app._pending["theme"] = "dark"
    app.do_apply_cfg()
    app.update()
    chk("深色背景生效", yxkt_gui.BG == "#0f141b")
    app.do_reset_cfg()
    app.update()
    chk("恢复默认背景", yxkt_gui.BG == "#f3f5f9")

    # 5 进度条两种模式
    app.show(2)
    app.update()
    app.pbar.set(value=0, maximum=100, text="准备中", running=True)
    app.update()
    chk("进度条不确定态有绘制", len(app.pbar.find_all()) > 0)
    app.pbar.set(value=6, maximum=12, text="第 6 / 12 个", running=True)
    app.update()
    chk("进度条确定态有绘制", len(app.pbar.find_all()) > 0)
    app.pbar.set(value=12, text="完成", running=False)
    app.update()
    chk("进度条完成态", app.pbar.value == 12)

    # 6 页面切换不报错
    for i in range(6):
        app.show(i)
        app.update()
    time.sleep(0.3)
    app.update()
    chk("六页都能切", app.step == 5)

    app.destroy()
    print("\n结果：", "全部通过" if ok else "有失败项")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
