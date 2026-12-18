"""自动更新回归：版本比较 / Release 解析 / zip 覆盖（保护 .venv 与用户数据）/ 下载 / CLI 与 GUI 接线。"""
import contextlib
import io
import os
import shutil
import sys
import tempfile
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from yxkt import cli, updater  # noqa: E402


def make_zip(zip_path, files, prefix="雨课堂课件下载器/"):
    """按分发包的结构造一个 zip：files = {相对路径: 内容(str/bytes)}。"""
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
        for rel, data in files.items():
            if isinstance(data, str):
                data = data.encode("utf-8")
            z.writestr(prefix + rel, data)


def main():
    ok = True

    def chk(name, cond):
        nonlocal ok
        ok = ok and bool(cond)
        print(("ok   " if cond else "FAIL ") + name)

    # 1 版本比较
    chk("parse_version 处理 v 前缀与缺位", updater.parse_version("v2.4") == (2, 4, 0)
        and updater.parse_version("2.4.0") == (2, 4, 0))
    chk("2.4.0 比 2.3.1 新", updater.is_newer("v2.4.0", "2.3.1") is True)
    chk("同版本不算新", updater.is_newer("v2.3.1", "2.3.1") is False)
    chk("旧版本不算新", updater.is_newer("v2.3.0", "2.3.1") is False)
    chk("2.10.0 比 2.9.9 新（按数字比而不是字符串）", updater.is_newer("2.10.0", "2.9.9") is True)

    # 2 Release JSON 解析：优先挑 yxkt-downloader 的 zip
    rel = updater.parse_release({
        "tag_name": "v2.4.0", "name": "v2.4.0 · 自动更新", "body": "更新说明",
        "html_url": "https://example.com/r",
        "assets": [
            {"name": "source.tar.gz", "browser_download_url": "https://example.com/a.tar.gz", "size": 1},
            {"name": "yxkt-downloader-v2.4.0.zip", "browser_download_url": "https://example.com/a.zip", "size": 123},
        ],
    })
    chk("解析 tag / 版本 / 名称 / 说明",
        rel["tag"] == "v2.4.0" and rel["version"] == "2.4.0" and rel["name"] == "v2.4.0 · 自动更新"
        and rel["notes"] == "更新说明" and rel["html_url"] == "https://example.com/r")
    chk("挑出分发包 zip 附件", rel["zip_name"] == "yxkt-downloader-v2.4.0.zip"
        and rel["zip_url"] == "https://example.com/a.zip" and rel["size"] == 123)

    tmp = tempfile.mkdtemp(prefix="yxkt_upd_test_")
    try:
        # 3 覆盖：只换程序文件，受保护目录/本地文件一律不动，旧文件先备份
        app_dir = os.path.join(tmp, "app")
        for d in ("yxkt", ".venv", ".git", "dist", ".yxkt-data", "docs"):
            os.makedirs(os.path.join(app_dir, d), exist_ok=True)
        with open(os.path.join(app_dir, "yxkt_gui.py"), "w", encoding="utf-8") as f:
            f.write("old gui")
        with open(os.path.join(app_dir, "yxkt", "cli.py"), "w", encoding="utf-8") as f:
            f.write("old cli")
        with open(os.path.join(app_dir, ".venv", "keep.txt"), "w", encoding="utf-8") as f:
            f.write("venv")
        with open(os.path.join(app_dir, ".git", "config"), "w", encoding="utf-8") as f:
            f.write("git")
        with open(os.path.join(app_dir, ".yxkt-data", "gui_config.json"), "w", encoding="utf-8") as f:
            f.write('{"tutorial_done": true}')
        with open(os.path.join(app_dir, "交接-下一步.md"), "w", encoding="utf-8") as f:
            f.write("local notes")
        with open(os.path.join(app_dir, "dist", "old.zip"), "w", encoding="utf-8") as f:
            f.write("old zip")
        with open(os.path.join(app_dir, "user_extra.txt"), "w", encoding="utf-8") as f:
            f.write("keep me")

        zpath = os.path.join(tmp, "update.zip")
        make_zip(zpath, {
            "yxkt_gui.py": "new gui",
            "yxkt/cli.py": "new cli",
            "yxkt/__init__.py": '__version__ = "9.9.9"',
            "yxkt/__pycache__/junk.pyc": b"junk",
            "README.md": "new readme",
            "docs/new.png": b"\x89PNG-new",
            ".venv/Scripts/python.exe": b"evil",
            ".git/config": "evil",
            ".yxkt-data/gui_config.json": "evil",
            "dist/old.zip": "evil",
            "交接-下一步.md": "evil",
            "调研-开源项目对比.md": "evil",
        })
        # 再加一条越界路径，确认不会被写到程序目录外
        with zipfile.ZipFile(zpath, "a") as z:
            z.writestr("../escape.txt", b"evil")

        count, bak = updater.apply_zip(zpath, app_dir=app_dir)
        rd = lambda rel: open(os.path.join(app_dir, rel), encoding="utf-8").read()
        chk("覆盖了程序文件", rd("yxkt_gui.py") == "new gui" and rd("yxkt/cli.py") == "new cli"
            and rd("README.md") == "new readme")
        chk("新增文件也写进去了", os.path.isfile(os.path.join(app_dir, "yxkt", "__init__.py"))
            and os.path.isfile(os.path.join(app_dir, "docs", "new.png")))
        chk(".venv 没被动", rd(".venv/keep.txt") == "venv"
            and not os.path.exists(os.path.join(app_dir, ".venv", "Scripts", "python.exe")))
        chk(".git / dist / .yxkt-data 没被动", rd(".git/config") == "git" and rd("dist/old.zip") == "old zip"
            and rd(".yxkt-data/gui_config.json") == '{"tutorial_done": true}')
        chk("本地交接文档没被覆盖", rd("交接-下一步.md") == "local notes"
            and not os.path.exists(os.path.join(app_dir, "调研-开源项目对比.md")))
        chk("用户自己的文件没被删", os.path.isfile(os.path.join(app_dir, "user_extra.txt")))
        chk("越界路径被丢弃", not os.path.exists(os.path.join(tmp, "escape.txt")))
        chk("__pycache__ 跳过", not os.path.exists(os.path.join(app_dir, "yxkt", "__pycache__", "junk.pyc")))
        chk("覆盖计数不含受保护文件", count == 5)
        chk("旧文件已备份", bak and os.path.isfile(os.path.join(bak, "yxkt_gui.py"))
            and open(os.path.join(bak, "yxkt_gui.py"), encoding="utf-8").read() == "old gui")

        # 4 缺关键文件的包要拒绝，且不能改坏旧文件
        bad_zip = os.path.join(tmp, "bad.zip")
        make_zip(bad_zip, {"README.md": "only readme"})
        raised = False
        try:
            updater.apply_zip(bad_zip, app_dir=app_dir)
        except Exception:
            raised = True
        chk("缺关键文件的包被拒绝且旧文件完好", raised and rd("yxkt_gui.py") == "new gui")

        # 5 损坏的 zip 要拒绝
        broken = os.path.join(tmp, "broken.zip")
        with open(zpath, "rb") as f:
            data = f.read()
        with open(broken, "wb") as f:
            f.write(data[:len(data) // 2])
        raised = False
        try:
            updater.apply_zip(broken, app_dir=app_dir)
        except Exception:
            raised = True
        chk("损坏的更新包被拒绝", raised)

        # 6 下载（用 file:// 本地地址，不联网）
        payload = os.path.join(tmp, "payload.bin")
        with open(payload, "wb") as f:
            f.write(b"x" * 200000)
        dest = os.path.join(tmp, "dl.bin")
        calls = []
        got = updater.download("file:///" + payload.replace("\\", "/"), dest,
                               progress=lambda a, b: calls.append((a, b)))
        chk("下载字节数正确且内容一致", got == 200000 and os.path.getsize(dest) == 200000)
        chk("下载进度回调被调用", len(calls) >= 2 and calls[-1][0] == 200000)

        # 7 CLI update --check 接线（monkeypatch 掉网络请求）
        old_fetch = updater.fetch_latest
        try:
            updater.fetch_latest = lambda timeout=15: {
                "version": "99.0.0", "tag": "v99.0.0", "name": "假版本", "notes": "- 测试",
                "zip_url": "https://example.com/x.zip", "zip_name": "yxkt-downloader-v99.0.0.zip",
                "size": 1, "html_url": "https://example.com"}
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = cli.main(["update", "--check"])
            out = buf.getvalue()
            chk("CLI update --check 发现新版本", rc == 0 and "发现新版本 v99.0.0" in out)
            updater.fetch_latest = lambda timeout=15: {
                "version": cli.CURRENT_VERSION, "tag": "v" + cli.CURRENT_VERSION, "name": "当前",
                "notes": "", "zip_url": "", "zip_name": "", "size": 0, "html_url": ""}
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = cli.main(["update", "--check"])
            chk("CLI update --check 已是最新", rc == 0 and "已是最新版本" in buf.getvalue())
        finally:
            updater.fetch_latest = old_fetch

        # 8 版本号单一来源：包版本 == GUI 版本
        import yxkt
        import yxkt_gui
        chk("GUI VERSION 与 yxkt.__version__ 一致", yxkt_gui.VERSION == yxkt.__version__)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    # 9 GUI 接线（需要 Tk，无图形环境就跳过）
    os.environ["YXKT_NO_TUTORIAL"] = "1"
    os.environ["YXKT_NO_UPDATE_CHECK"] = "1"
    try:
        app = yxkt_gui.App()
    except Exception as e:
        print("skip GUI 检查: 无法创建窗口 ->", e)
    else:
        app.update()
        chk("说明页有「检查更新」按钮", hasattr(app, "btn_update") and app.btn_update.cget("state") == "normal")
        n0 = len(app.history)
        app._on_update_event("upd_info", {"info": {"version": "0.0.1", "tag": "v0.0.1", "name": "旧版"},
                                          "manual": True})
        app.update()
        chk("手动检查到没有新版本时写日志不弹窗",
            any("已是最新版本" in line for line, _t in app.history[n0:]))
        # 后台检查发现新版但正在导出：只记日志，不弹窗打断
        app.busy = True
        app._on_update_event("upd_info", {"info": {"version": "99.0.0", "tag": "v99.0.0", "name": "新版"},
                                          "manual": False})
        app.update()
        app.busy = False
        chk("后台发现新版且正忙时只提示不打断",
            any("发现新版本 v99.0.0" in line for line, _t in app.history[n0:]))
        app._on_update_event("upd_prog", (512, 1024))
        app.update()
        chk("下载进度更新到状态栏", "50%" in app.status.cget("text"))
        app.destroy()

    print("\n结果：", "全部通过" if ok else "有失败项")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
