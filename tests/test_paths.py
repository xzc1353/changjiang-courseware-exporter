"""数据目录回退回归：~/.yxkt 不可写时自动换到可写目录（修登录报 [WinError 5] 拒绝访问）。

场景：部分 Windows 电脑上 C:\\Users\\<用户>\\.yxkt 被杀毒/权限策略拦住，
老版本登录第一步建目录就失败。现在按 YXKT_HOME → ~/.yxkt → LOCALAPPDATA → APPDATA
→ 程序目录 .yxkt-data → TEMP 依次探测，CLI 与 GUI 共用同一套解析。
"""
import os
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from yxkt import paths  # noqa: E402


def main():
    ok = True

    def chk(name, cond):
        nonlocal ok
        ok = ok and bool(cond)
        print(("ok   " if cond else "FAIL ") + name)

    tmp = tempfile.mkdtemp(prefix="yxkt_paths_test_")
    try:
        home = os.path.join(tmp, "home")
        os.makedirs(home)
        la = os.path.join(tmp, "localappdata")
        ad = os.path.join(tmp, "appdata")
        app_dir = os.path.join(tmp, "app")
        os.makedirs(app_dir)
        env = {"LOCALAPPDATA": la, "APPDATA": ad}

        # 1 默认目录可写：仍用 ~/.yxkt（老用户位置不变）
        p, default, fell = paths.resolve_data_home(home=home, env=env, app_dir=app_dir)
        chk("默认可写时用 ~/.yxkt", p == os.path.join(home, ".yxkt") and not fell)

        # 2 ~/.yxkt 被占成文件（不可写）→ 回退 LOCALAPPDATA\yxkt
        os.rmdir(os.path.join(home, ".yxkt"))
        with open(os.path.join(home, ".yxkt"), "w", encoding="utf-8") as f:
            f.write("blocked")
        p, default, fell = paths.resolve_data_home(home=home, env=env, app_dir=app_dir)
        chk("~/.yxkt 不可写时回退 LOCALAPPDATA", p == os.path.join(la, "yxkt") and fell)

        # 3 LOCALAPPDATA 也不行 → 回退程序目录 .yxkt-data（没有 APPDATA 时直接到程序目录）
        os.rmdir(os.path.join(la, "yxkt"))
        with open(os.path.join(la, "yxkt"), "w", encoding="utf-8") as f:
            f.write("blocked")
        p, default, fell = paths.resolve_data_home(
            home=home, env={"LOCALAPPDATA": la}, app_dir=app_dir)
        chk("继续回退到程序目录 .yxkt-data", p == os.path.join(app_dir, ".yxkt-data") and fell)

        # 4 环境变量 YXKT_HOME 显式指定优先，且不算回退
        custom = os.path.join(tmp, "custom_data")
        p, default, fell = paths.resolve_data_home(
            home=home, env={"YXKT_HOME": custom, "LOCALAPPDATA": la}, app_dir=app_dir)
        chk("YXKT_HOME 显式指定优先且不算回退", p == os.path.abspath(custom) and not fell)

        # 5 程序目录也不行 → 还有 TEMP 兜底，不崩溃
        bad_app = os.path.join(tmp, "badapp")
        os.makedirs(bad_app)
        with open(os.path.join(bad_app, ".yxkt-data"), "w", encoding="utf-8") as f:
            f.write("blocked")
        p, default, fell = paths.resolve_data_home(home=home, env=env, app_dir=bad_app)
        chk("全被占时仍能返回可用的 TEMP 兜底",
            isinstance(p, str) and p.lower().endswith("yxkt") and fell)

        # 6 候选顺序符合预期
        cands = paths.candidates(home=home, env=dict(env, YXKT_HOME=custom), app_dir=app_dir)
        chk("候选顺序：YXKT_HOME → ~/.yxkt → LOCALAPPDATA → APPDATA → 程序目录 → TEMP",
            cands[0] == os.path.abspath(custom)
            and cands[1] == os.path.join(home, ".yxkt")
            and cands[2] == os.path.join(la, "yxkt")
            and cands[3] == os.path.join(ad, "yxkt")
            and cands[4] == os.path.join(app_dir, ".yxkt-data"))

        # 7 profile_dir / config_path 落在 data_home 下
        paths.reset_cache()
        dh = paths.data_home()
        chk("profile_dir 在数据目录下", paths.profile_dir() == os.path.join(dh, "profile"))
        chk("config_path 在数据目录下", paths.config_path() == os.path.join(dh, "gui_config.json"))
        info = paths.data_home_info()
        chk("data_home_info 字段齐全", set(info) == {"path", "default", "fallback"})

        # 8 CLI：--profile 显式优先，否则用自动探测的数据目录
        from yxkt import cli
        chk("CLI resolve_profile 默认走数据目录", cli.resolve_profile(None) == paths.profile_dir())
        chk("CLI resolve_profile 尊重 --profile", cli.resolve_profile(custom) == os.path.abspath(custom))

        # 9 GUI：CONFIG_PATH 走同一数据目录（不再写死 ~/.yxkt）
        import yxkt_gui
        chk("GUI CONFIG_PATH 走数据目录", yxkt_gui.CONFIG_PATH == paths.config_path())

        # 10 权限提示文案不再只叫用户「换文件夹」
        e = PermissionError(13, "拒绝访问。", r"C:\Users\HUAMEI\.yxkt")
        hint = cli.friendly_error(e) or ""
        chk("登录权限报错提示给出 YXKT_HOME / 白名单办法", "YXKT_HOME" in hint and "白名单" in hint)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
        paths.reset_cache()

    print("\n结果：", "全部通过" if ok else "有失败项")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
