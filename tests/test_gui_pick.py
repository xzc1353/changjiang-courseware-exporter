"""回归测试：第 2 步点选课程 → 第 3 步的「课程」「保存到」要跟着变。

起因：`_on_pick` 定义成 `def _on_pick(self)`，却被绑定到 `<<ListboxSelect>>`；
Tk 调用回调时会多传一个 event 参数 → TypeError 被 pythonw 无声吞掉 →
列表高亮变了，但「已选择」和第三步全都不动（2026-12-15 用户报的 bug）。
"""
import os
import sys

os.environ["YXKT_NO_TUTORIAL"] = "1"   # 回归测试不自动弹新手引导
os.environ["YXKT_NO_UPDATE_CHECK"] = "1"   # 回归测试不联网检查更新
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import yxkt_gui  # noqa: E402


def main():
    try:
        app = yxkt_gui.App()
    except Exception as e:  # 没有图形界面环境（CI/无头）就跳过
        print("skip: 无法创建窗口 ->", e)
        return 0

    app.update()   # 窗口要真实映射，event_generate 才会投递
    items = [
        {"name": "2308501", "classroom_id": "1"},
        {"name": "辅修课", "classroom_id": "2"},
        {"name": "2026秋复变下午班", "classroom_id": "3"},
        {"name": "2026秋-202601-马克思主义基本原理-014", "classroom_id": "4"},
    ]
    # 复刻 do_courses 里 courses 事件做的事
    app.courses = items
    app.lst.delete(0, "end")
    for c in items:
        app.lst.insert("end", "   " + c["name"])
    app.lst.selection_set(0)
    app._on_pick()          # 读列表后先默认选第一门

    assert app.sel_course["name"] == "2308501", app.sel_course

    # 模拟用户点中第三行：Tk 会带着 event 参数调回调
    app.lst.selection_clear(0, "end")
    app.lst.selection_set(2)
    app.lst.event_generate("<<ListboxSelect>>")
    app.update()

    ok = True
    checks = [
        ("sel_course", app.sel_course and app.sel_course.get("name"), "2026秋复变下午班"),
        ("第2步 已选择", app.picked.cget("text"), "已选择：2026秋复变下午班"),
        ("第3步 课程", app.lb_course.cget("text"), "2026秋复变下午班"),
        ("第3步 保存到后缀", os.path.basename(app.ent_out.get().rstrip("\\/")), "2026秋复变下午班"),
    ]
    for label, got, want in checks:
        good = str(got).strip() == want
        ok = ok and good
        print("%s %-16s 得到=%r 期望=%r" % ("ok  " if good else "FAIL", label, got, want))

    app.destroy()
    print("\n结果：", "通过" if ok else "未通过")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
