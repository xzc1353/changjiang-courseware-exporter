"""v2.1 视觉改版回归：渐变顶栏 / 胶囊按钮 / 圆角卡片 / 徽章导航 / 可滚动页面 / 进度条 / 主题派生色。"""
import os
import sys
import time
import tkinter as tk
import tkinter.font as tkfont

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

    app.update()
    ok = True

    def chk(name, cond):
        nonlocal ok
        ok = ok and bool(cond)
        print(("ok   " if cond else "FAIL ") + name)

    # 1 顶栏渐变横幅 + 四个胶囊按钮 + 状态胶囊
    chk("顶栏横幅有绘制", len(app.hero.find_all()) > 20)
    chk("顶栏按钮 4 个", len(app._hero_btns) == 4)
    chk("初始状态空闲", app._pill["text"] == "空闲")

    # 2 左侧六步导航
    chk("导航 6 项", len(app.nav_list.items) == 6 and len(app.nav_list.find_all()) > 20)
    app.show(2, animate=False)
    app.update()
    chk("导航选中项跟随切换", app.nav_list.sel == 2)

    # 3 圆角卡片自动撑高
    c = yxkt_gui.Card(app.pages[0].inner, bg=yxkt_gui.BG, fill=yxkt_gui.CARD)
    c.pack(fill="x")
    tk.Label(c.body, text="hello", bg=yxkt_gui.CARD).pack()
    app.update()
    time.sleep(0.05)
    app.update()
    chk("卡片自动算高", int(float(c.cget("height"))) >= c.body.winfo_reqheight())
    chk("卡片圆角底已绘制", len(c.find_withtag("bg")) > 0)
    c.destroy()

    # 4 胶囊按钮：禁用 / 恢复 / 点击回调
    hits = []
    b = yxkt_gui.PillButton(app.pages[2].inner, text="测试", kind="primary",
                            command=lambda: hits.append(1))
    b.pack()
    app.update()
    b.configure(state="disabled")
    chk("按钮可禁用", b.cget("state") == "disabled")
    b.configure(state="normal")
    b.event_generate("<Enter>")
    b.event_generate("<ButtonPress-1>")
    b.event_generate("<ButtonRelease-1>")
    app.update()
    chk("按钮点击触发回调", hits == [1])
    b.destroy()

    # 5 Chip 文本 / 颜色更新
    chip = yxkt_gui.Chip(app.pages[0].inner, text="尚未登录", bg=yxkt_gui.BG,
                         fill=yxkt_gui.CHIP_BG, fg=yxkt_gui.MUTED)
    chip.pack()
    app.update()
    chip.configure(text="✓ 已登录", fg=yxkt_gui.OK_C)
    chk("Chip 更新文本与颜色", chip.cget("text") == "✓ 已登录" and chip.cget("fg") == yxkt_gui.OK_C)
    chip.destroy()

    # 6 可滚动页面：窗口压到最小后个性化页应出现滚动条
    mw, mh = app.minsize()
    app.geometry("%dx%d+10+10" % (mw, mh))
    app.update()
    time.sleep(0.3)
    app.update()
    app.show(4, animate=False)
    app.update()
    time.sleep(0.2)
    app.update()
    p5 = app.pages[4]
    lo, hi = p5.canvas.yview()
    chk("小窗口下个性化页可滚动", p5._sb_on and hi - lo < 0.999)
    region = [int(float(x)) for x in str(p5.canvas.cget("scrollregion")).split()]
    chk("滚动区域覆盖整页内容", region[3] >= p5.inner.winfo_reqheight() and region[2] >= p5.canvas.winfo_width())

    # 7 进度条：文字正好被进度切到时也要画得出来
    app.show(2, animate=False)
    app.update()
    app.pbar.set(value=6, maximum=12, text="第 6 / 12 个", running=False)
    app.update()
    chk("进度条边界文字有绘制", len(app.pbar.find_all()) >= 3)
    app.pbar.set(value=0, maximum=100, text="准备中", running=True)
    app.update()
    chk("进度条不确定态有绘制", len(app.pbar.find_all()) > 0)
    app.pbar.set(running=False)

    # 8 主题派生色完整（6 套都要能算出横幅/提示/日志色）
    keys = ("hero1", "hero2", "accent_lt", "accent_txt", "tip_bg", "info_bg", "shadow", "log_bg", "btn", "track")
    chk("6 套主题派生色齐全",
        all(all(k in yxkt_gui.compute_colors(t) for k in keys) for t in yxkt_gui.THEMES))
    chk("深色主题有独立横幅色",
        yxkt_gui.compute_colors("dark")["hero1"] != yxkt_gui.compute_colors("blue")["hero1"])

    # 9 点色卡只改预览，点「应用」才真正重建；重建后顶栏/导航还在
    app.show(4, animate=False)
    app.update()
    app._pick_theme("emerald")
    app.update()
    chk("点色卡只改待应用主题", app._pending["theme"] == "emerald" and app.cfg["theme"] == "blue")
    app.do_apply_cfg()
    app.update()
    time.sleep(0.2)
    app.update()
    chk("应用后主题生效", app.cfg["theme"] == "emerald" and yxkt_gui.THEME["accent"] == "#0e9f6e")
    chk("重建后顶栏/导航仍在", len(app.hero.find_all()) > 20 and len(app.nav_list.items) == 6)
    app.do_reset_cfg()
    app.update()
    chk("恢复默认主题", app.cfg["theme"] == "blue" and yxkt_gui.BG == "#f3f5f9")

    # 10 大字号下重建仍正常
    base = yxkt_gui.F_BASE[1]
    app.zoom(4)
    app.update()
    time.sleep(0.2)
    app.update()
    want = min(yxkt_gui.SIZE_MAX, base + 4)
    chk("大字号界面正常", yxkt_gui.F_BASE[1] == want and len(app.hero.find_all()) > 20)
    app.zoom(-4)
    app.update()
    chk("大字号还原", yxkt_gui.F_BASE[1] == base)

    # 11 默认字体：按本机已装字体挑出（思源黑体优先，标题另有展示字体）
    fams = set(tkfont.families())
    chk("默认正文字体已安装", yxkt_gui.DEFAULT_FONT in fams)
    chk("默认标题字体已安装", yxkt_gui.DISPLAY_FONT in fams)
    chk("默认字号不小于 14", int(yxkt_gui.DEFAULT_CFG["size"]) >= 14)
    chk("老配置会迁移到新默认字体字号",
        yxkt_gui.DEFAULT_CFG.get("cfg_ver") == 2 and yxkt_gui.DEFAULT_FONT in yxkt_gui.FONT_CHOICES)

    app.destroy()
    print("\n结果：", "全部通过" if ok else "有失败项")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
