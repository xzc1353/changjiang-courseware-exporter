"""浏览器通道：Playwright 持久化配置（自有目录），自带 CDP，不依赖远程调试端口。"""
import os
import time

from .util import log


CHANNELS = {
    "msedge": "msedge",
    "edge": "msedge",
    "chrome": "chrome",
    "chromium": None,
}


def clean_env():
    """去掉本机代理环境变量，避免 Playwright 连本地端口/页面资源时被代理劫持。"""
    for k in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy", "ALL_PROXY", "all_proxy"):
        os.environ.pop(k, None)
    os.environ.setdefault("NO_PROXY", "127.0.0.1,localhost")
    os.environ.setdefault("no_proxy", "127.0.0.1,localhost")


def launch(profile_dir, browser="auto", headless=False, viewport=(1500, 950)):
    """启动一个「像你自己在用的浏览器」：持久化用户目录，扫码一次长期有效。

    返回 (playwright, context, page)。
    """
    clean_env()
    from playwright.sync_api import sync_playwright

    pw = sync_playwright().start()
    order = ["msedge", "chrome", "chromium"] if browser in (None, "", "auto") else [browser]
    last_err = None
    for name in order:
        channel = CHANNELS.get(name, name)
        kwargs = dict(
            user_data_dir=os.path.abspath(profile_dir),
            headless=headless,
            viewport={"width": viewport[0], "height": viewport[1]},
            accept_downloads=True,
            args=[
                "--no-first-run",
                "--no-default-browser-check",
                "--disable-session-crashed-bubble",
                "--disable-features=Translate,msEdgeSidebarV2",
            ],
            # Playwright 默认会加 --no-sandbox，Edge 会弹「使用了不支持的命令行标志」黄条。
            # 打开沙箱（Windows 上正常支持）就不带这个参数了，黄条消失。
            chromium_sandbox=True,
        )
        if channel:
            kwargs["channel"] = channel
        try:
            ctx = pw.chromium.launch_persistent_context(**kwargs)
        except Exception as e:  # 浏览器没装/通道不可用
            last_err = e
            log("浏览器通道不可用：%s (%s)" % (name, str(e).splitlines()[0][:120]))
            continue
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        log("浏览器已启动：%s，配置目录 %s" % (name, os.path.abspath(profile_dir)))
        return pw, ctx, page
    try:
        pw.stop()
    except Exception:
        pass
    raise RuntimeError("启动浏览器失败：%s" % last_err)


def is_logged_in(page):
    try:
        return bool(page.evaluate(
            "()=>{try{return !!localStorage.getItem('UserID')}catch(e){return false}}"
        ))
    except Exception:
        return False


def wait_login(page, site, timeout=None, poll=2.0):
    """等待用户扫码登录。timeout 为 None 时一直等。"""
    start = time.time()
    logged = is_logged_in(page)
    last_note = -99.0
    hint = site.get("login_hint") or "请在浏览器窗口里用微信扫码登录"
    if not logged:
        log(hint, tag="[登录]")
    while not logged:
        if timeout and time.time() - start > timeout:
            log("等了 %d 秒还没检测到登录，先停在这里。可以重试一次。" % int(timeout), tag="[登录]")
            return False
        elapsed = time.time() - start
        if elapsed - last_note >= 10:
            log("还在等登录……（已等 %d 秒）%s" % (int(elapsed), hint), tag="[登录]")
            last_note = elapsed
        page.wait_for_timeout(int(poll * 1000))
        logged = is_logged_in(page)
        if not logged:
            # 兜底：页面出现「我听的课」等已登录特征
            try:
                txt = page.inner_text("body")[:2000]
                if "我听的课" in txt or "我教的课" in txt or "我的课程" in txt:
                    logged = True
            except Exception:
                pass
    log("登录状态正常", tag="[登录]")
    return True
