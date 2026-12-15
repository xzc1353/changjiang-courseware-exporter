# -*- coding: utf-8 -*-
"""雨课堂课件下载器 · 图形界面（Tkinter，无需额外安装）

直接双击「雨课堂下载器.bat」就会打开这个窗口；也可以在命令行跑：
    python yxkt_gui.py

界面本身不做浏览器操作，只负责：收集选项 → 调 `python -m yxkt ...` 子进程 →
把子进程的日志/进度事件实时显示出来。好处是界面卡死不影响导出，
中断时直接结束子进程，已导出的文件也不会丢。

布局（都可以用鼠标拖分隔条调大小）：
    顶栏   : 标题 + 侧栏/日志开关 + 字号加减 + 状态胶囊
    左栏   : 六步导航 + 「全部日志」（完整历史，不动滚动位置）
    中间   : 当前步骤的操作页
    底栏   : 「实时日志」（自动滚到最新）
"""
import json
import os
import queue
import re
import subprocess
import sys
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

APP_DIR = os.path.dirname(os.path.abspath(__file__))
PY = sys.executable
VERSION = "2.0.0"
NO_WINDOW = 0x08000000 if os.name == "nt" else 0

CONFIG_PATH = os.path.join(os.path.expanduser("~"), ".yxkt", "gui_config.json")
DEFAULT_CFG = {"theme": "blue", "font": "Microsoft YaHei UI", "size": 12,
               "mono": 11, "side": True, "log": True}

FONT_CHOICES = ["Microsoft YaHei UI", "微软雅黑", "Segoe UI", "等线", "黑体", "宋体"]
MONO_CHOICES = ["Consolas", "Cascadia Mono", "Courier New"]

# 配色由 apply_theme() 按主题填充（这些全局量在运行期一直有效）
BG = CARD = LINE = TEXT = MUTED = ACCENT = ACCENT_DK = ACCENT_LT = "#000000"
OK_C = WARN_C = ERR_C = DESC = FOOTER = BOX_BG = ENTRY_BG = "#000000"
BTN_BG = BTN_HOVER = BTN_PRESS = TRACK = HILITE = CHIP_BG = "#000000"
LOG_BG, LOG_FG = "#0f172a", "#cbd5e1"
DARK = False
THEME = {}
FONT = "Microsoft YaHei UI"
FONT_MONO = "Consolas"
F_SM = F_BASE = F_H = F_TITLE = F_MONO = ()

# 支持的站点。课程可能在长江站，也可能在主站，读不到课时换一下这里。
SITE_PAIRS = [
    ("长江雨课堂（changjiang.yuketang.cn）", "changjiang"),
    ("雨课堂主站（www.yuketang.cn）", "www"),
]

THEMES = {
    "blue": {"name": "清爽蓝", "bg": "#f3f5f9", "card": "#ffffff", "line": "#dfe4ed",
             "text": "#1f2937", "muted": "#6b7280", "accent": "#2563eb",
             "ok": "#0f7b47", "warn": "#b45309", "err": "#c0392b", "dark": False},
    "emerald": {"name": "护眼绿", "bg": "#eef5ef", "card": "#ffffff", "line": "#d6e4d9",
                "text": "#1d2a21", "muted": "#5d6f63", "accent": "#16805a",
                "ok": "#0f7b47", "warn": "#a25a00", "err": "#c0392b", "dark": False},
    "amber": {"name": "暖阳橙", "bg": "#faf4ea", "card": "#fffdf9", "line": "#ecdfca",
              "text": "#2c2417", "muted": "#7b6a53", "accent": "#c26a12",
              "ok": "#2f7a3e", "warn": "#a25a00", "err": "#c0392b", "dark": False},
    "violet": {"name": "罗兰紫", "bg": "#f4f1fb", "card": "#ffffff", "line": "#e2dbf2",
               "text": "#241f33", "muted": "#6b6480", "accent": "#6d4bd1",
               "ok": "#0f7b47", "warn": "#b45309", "err": "#c0392b", "dark": False},
    "rose": {"name": "樱花粉", "bg": "#fbf1f4", "card": "#ffffff", "line": "#f0d9e0",
             "text": "#2e1f25", "muted": "#7d6670", "accent": "#c94a7a",
             "ok": "#0f7b47", "warn": "#b45309", "err": "#c0392b", "dark": False},
    "dark": {"name": "深夜模式", "bg": "#0f141b", "card": "#161d27", "line": "#2a3441",
             "text": "#e6edf5", "muted": "#8b98a8", "accent": "#4c8dff",
             "ok": "#3dd68c", "warn": "#f0b454", "err": "#ff8080", "dark": True},
}


# ---------------------------------------------------------------- 颜色小工具
def _rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def _hex(t):
    return "#%02x%02x%02x" % t


def mix(a, b, t):
    """a → b 插值，t=0 得 a，t=1 得 b。"""
    ra, rb = _rgb(a), _rgb(b)
    return _hex(tuple(int(round(ra[i] * (1 - t) + rb[i] * t)) for i in range(3)))


def darken(c, k=0.15):
    return mix(c, "#000000", k)


def compute_colors(key):
    """按主题 key 算出一整套派生色（预览和真正应用都用它，保证一致）。"""
    th = dict(THEMES.get(key) or THEMES["blue"])
    dark = bool(th.get("dark"))
    bg, card, line, text, muted, accent = (th[k] for k in ("bg", "card", "line", "text", "muted", "accent"))
    th["accent_dk"] = darken(accent, 0.16)
    th["accent_lt"] = mix(accent, card, 0.84 if not dark else 0.78)
    th["desc"] = mix(text, card, 0.26)
    th["footer"] = mix(muted, card, 0.22)
    th["box"] = mix(card, bg, 0.55)
    th["entry"] = mix(card, bg, 0.28)
    th["btn"] = mix(card, bg, 0.55)
    th["btn_hover"] = mix(th["btn"], accent, 0.16)
    th["btn_press"] = mix(th["btn"], "#000000", 0.08)
    th["track"] = mix(line, card, 0.35)
    th["hilite"] = mix(accent, "#ffffff", 0.45)
    th["chip"] = mix(bg, text, 0.06 if not dark else 0.12)
    return th


def apply_theme(cfg):
    """把 cfg 里的主题/字体写进全局量。重建界面前调用。"""
    global BG, CARD, LINE, TEXT, MUTED, ACCENT, ACCENT_DK, ACCENT_LT
    global OK_C, WARN_C, ERR_C, DESC, FOOTER, BOX_BG, ENTRY_BG
    global BTN_BG, BTN_HOVER, BTN_PRESS, TRACK, HILITE, CHIP_BG, DARK, THEME
    global FONT, FONT_MONO, F_SM, F_BASE, F_H, F_TITLE, F_MONO
    THEME = compute_colors(cfg.get("theme", "blue"))
    BG, CARD, LINE = THEME["bg"], THEME["card"], THEME["line"]
    TEXT, MUTED, ACCENT = THEME["text"], THEME["muted"], THEME["accent"]
    ACCENT_DK, ACCENT_LT = THEME["accent_dk"], THEME["accent_lt"]
    OK_C, WARN_C, ERR_C = THEME["ok"], THEME["warn"], THEME["err"]
    DESC, FOOTER, BOX_BG, ENTRY_BG = THEME["desc"], THEME["footer"], THEME["box"], THEME["entry"]
    BTN_BG, BTN_HOVER, BTN_PRESS = THEME["btn"], THEME["btn_hover"], THEME["btn_press"]
    TRACK, HILITE, CHIP_BG = THEME["track"], THEME["hilite"], THEME["chip"]
    DARK = bool(THEME.get("dark"))
    FONT = cfg.get("font") or "Microsoft YaHei UI"
    FONT_MONO = cfg.get("mono_font") or "Consolas"
    s = max(11, min(18, int(cfg.get("size") or 12)))
    ms = max(9, min(16, int(cfg.get("mono") or 11)))
    F_SM = (FONT, max(9, s - 1))
    F_BASE = (FONT, s)
    F_H = (FONT, s + 4, "bold")
    F_TITLE = (FONT, s + 8, "bold")
    F_MONO = (FONT_MONO, ms)


def load_cfg():
    cfg = dict(DEFAULT_CFG)
    try:
        with open(CONFIG_PATH, encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            for k in cfg:
                if k in data:
                    cfg[k] = data[k]
    except Exception:
        pass
    if cfg.get("theme") not in THEMES:
        cfg["theme"] = "blue"
    return cfg


def save_cfg(cfg):
    try:
        os.makedirs(os.path.dirname(CONFIG_PATH), exist_ok=True)
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


# ---------------------------------------------------------------- 系统小工具
def desktop_dir():
    """桌面真实路径（本机桌面可能被移动到别的盘）。"""
    try:
        import ctypes

        buf = ctypes.create_unicode_buffer(260)
        ctypes.windll.shell32.SHGetFolderPathW(None, 0x0010, None, 0, buf)
        if buf.value and os.path.isdir(buf.value):
            return buf.value
    except Exception:
        pass
    return os.path.join(os.path.expanduser("~"), "Desktop")


def enable_dpi():
    """让 Windows 别把窗口按位图拉伸（高分屏上文字才清晰），返回缩放比。"""
    try:
        import ctypes

        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            ctypes.windll.user32.SetProcessDPIAware()
        try:
            dpi = ctypes.windll.user32.GetDpiForSystem()
        except Exception:
            dpi = 96
        return max(1.0, dpi / 96.0)
    except Exception:
        return 1.0


def missing_deps():
    miss = []
    for mod in ("playwright", "pymupdf", "numpy"):
        try:
            __import__(mod)
        except Exception:
            miss.append(mod)
    return miss


def _first_existing(paths):
    for p in paths:
        if p and os.path.exists(p):
            return p
    return None


def env_report():
    """开机自检：浏览器 / 运行库 / 登录缓存。返回 [(文案, 是否正常)]。"""
    rows = []
    edge = _first_existing([
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        os.path.join(os.environ.get("LOCALAPPDATA", ""), "Microsoft", "Edge", "Application", "msedge.exe"),
    ])
    chrome = _first_existing([
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        os.path.join(os.environ.get("LOCALAPPDATA", ""), "Google", "Chrome", "Application", "chrome.exe"),
    ])
    if edge:
        rows.append(("浏览器：Microsoft Edge 已就绪", True))
    elif chrome:
        rows.append(("浏览器：Google Chrome 已就绪", True))
    else:
        rows.append(("浏览器：没找到 Edge / Chrome，需要装一个", False))

    miss = missing_deps()
    if miss:
        rows.append(("运行库：缺少 %s，点「使用说明」页的「安装依赖」" % ", ".join(miss), False))
    else:
        rows.append(("运行库：playwright / pymupdf / numpy 已就绪", True))

    prof = os.path.join(os.path.expanduser("~"), ".yxkt", "profile")
    rows.append(("登录缓存：%s" % ("已有记录，可能不需要重新扫码"
                               if os.path.isdir(prof) else "还没有，第一次需要扫一次码"), True))
    return rows


# ---------------------------------------------------------------- 小部件
class HoverButton(tk.Button):
    """带悬停变色 + 按下变深的按钮（Tk 原生按钮太死板）。"""

    def __init__(self, master, text="", command=None, normal=None, hover=None, fg=None,
                 padx=16, pady=8, **kw):
        normal = normal or BTN_BG
        hover = hover or BTN_HOVER
        self._normal, self._hover = normal, hover
        self._in = False
        self._base_pady = pady
        if fg is None:
            fg = TEXT
        super().__init__(master, text=text, command=command, bg=normal, fg=fg,
                         activebackground=hover, activeforeground=fg,
                         relief="flat", bd=0, padx=padx, pady=pady, cursor="hand2",
                         disabledforeground=FOOTER, **kw)
        self.bind("<Enter>", self._ev_enter, add="+")
        self.bind("<Leave>", self._ev_leave, add="+")
        self.bind("<ButtonPress-1>", self._ev_press, add="+")
        self.bind("<ButtonRelease-1>", self._ev_release, add="+")

    def set_colors(self, normal, hover, fg=None):
        self._normal, self._hover = normal, hover
        self.configure(bg=normal, activebackground=hover)
        if fg:
            self.configure(fg=fg, activeforeground=fg)

    def _enabled(self):
        try:
            return str(self.cget("state")) != "disabled"
        except Exception:
            return False

    def _ev_enter(self, _e=None):
        self._in = True
        if self._enabled():
            self.configure(bg=self._hover)

    def _ev_leave(self, _e=None):
        self._in = False
        self.configure(bg=self._normal)

    def _ev_press(self, _e=None):
        if self._enabled():
            self.configure(bg=darken(self._hover, 0.14))

    def _ev_release(self, _e=None):
        if self._enabled():
            self.configure(bg=self._hover if self._in else self._normal)


def _rrect(cv, x1, y1, x2, y2, r, fill):
    """Canvas 上的圆角矩形（用 smooth 多边形近似）。"""
    r = max(0.0, min(r, (x2 - x1) / 2.0, (y2 - y1) / 2.0))
    if r < 1:
        return cv.create_rectangle(x1, y1, x2, y2, fill=fill, outline="")
    pts = [x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y2 - r, x2, y2,
           x2 - r, y2, x1 + r, y2, x1, y2, x1, y2 - r, x1, y1 + r, x1, y1]
    return cv.create_polygon(pts, smooth=True, fill=fill, outline="", splinesteps=14)


class RoundBar(tk.Canvas):
    """圆角进度条：跑动时带流动高光 / 不确定进度时来回滑动。"""

    def __init__(self, master, height=22, **kw):
        super().__init__(master, height=height, highlightthickness=0, bd=0, bg=CARD, **kw)
        self._h = height
        self.value = 0.0
        self.maximum = 100.0
        self.running = False
        self._text = ""
        self._phase = 0
        self._strip = 0
        self._loop_on = False
        self.bind("<Configure>", lambda e: self._draw())

    def set(self, value=None, maximum=None, text=None, running=None):
        if value is not None:
            self.value = float(value)
        if maximum is not None:
            self.maximum = max(1.0, float(maximum))
        if text is not None:
            self._text = str(text)
        if running is not None:
            was = self.running
            self.running = bool(running)
            if self.running and not was:
                self._loop_on = True
                self._tick()
        self._draw()

    def _tick(self):
        if not self.running:
            self._loop_on = False
            return
        self._phase = (self._phase + 9) % 200
        self._strip = (self._strip + 4) % 26
        self._draw()
        self.after(55, self._tick)

    def _draw(self):
        try:
            self.delete("all")
        except Exception:
            return
        w = max(self.winfo_width(), 20)
        h = self._h
        pad = 1
        _rrect(self, pad, pad, w - pad, h - pad, (h - 2) / 2.0, TRACK)
        ratio = 0.0 if self.maximum <= 0 else max(0.0, min(1.0, self.value / self.maximum))
        accent = ACCENT
        if self.running and ratio <= 0.001:
            chunk = max(46.0, (w - 2 * pad) * 0.24)
            span = max(1.0, (w - 2 * pad) - chunk)
            t = self._phase / 200.0
            pos = (1 - abs(2 * t - 1)) * span
            _rrect(self, pad + pos, pad, pad + pos + chunk, h - pad, (h - 2) / 2.0, accent)
        elif ratio > 0:
            fw = (w - 2 * pad) * ratio
            _rrect(self, pad, pad, pad + fw, h - pad, min((h - 2) / 2.0, fw / 2.0), accent)
            if self.running and fw > 18:
                x = pad + self._strip - 8
                while x < pad + fw - 2:
                    a, b = max(pad + 1, x), min(pad + fw - 1, x + 9)
                    if b - a > 1.5:
                        self.create_rectangle(a, pad + 4, b, h - pad - 4, fill=HILITE, outline="")
                    x += 26
        if self._text:
            fill = "#ffffff" if (ratio > 0.55 and not (self.running and ratio <= 0.001)) else TEXT
            self.create_text(w / 2.0, h / 2.0, text=self._text, fill=fill,
                             font=(FONT, 10, "bold" if ratio > 0.55 else "normal"))


# ---------------------------------------------------------------- 主窗口
class App(tk.Tk):
    def __init__(self):
        super().__init__()
        sc = enable_dpi()
        self.cfg = load_cfg()
        self._pending = dict(self.cfg)
        apply_theme(self.cfg)
        self.title("雨课堂课件下载器  v%s" % VERSION)
        sw = int(self.winfo_screenwidth() * sc)
        sh = int(self.winfo_screenheight() * sc)
        w = min(int(1230 * sc), max(820, sw - 60))
        h = min(int(910 * sc), max(620, sh - 110))
        self.geometry("%dx%d+%d+%d" % (w, h, max(0, (sw - w) // 2), max(0, (sh - h) // 3)))
        self.minsize(min(int(980 * sc), w), min(int(700 * sc), h))
        self.configure(bg=BG)

        self.q = queue.Queue()
        self.proc = None
        self.job = None
        self.courses = []
        self.sel_course = None
        self.out_touched = False
        self.last_out = None
        self.actions = []
        self.history = []          # [(line, tag)] 所有日志，重建界面时据此恢复
        self.step = 0
        self.busy = False
        self._pulse = 0
        self._slide_token = 0
        self.side_on = bool(self.cfg.get("side", True))
        self.log_on = bool(self.cfg.get("log", True))
        self._v_glow = False
        self._h_glow = False

        self._style()
        self._build()
        self.after(80, self._pump)
        self.after(120, self._animate)

        miss = missing_deps()
        if miss:
            self.log("缺少运行库：%s" % ", ".join(miss), "err")
            self.log("点「使用说明」页的「安装依赖」按钮（或双击 一键安装依赖.bat），装完重启本窗口。", "warn")
            self.after(400, lambda: messagebox.showwarning(
                "还差一步",
                "第一次用要先装依赖（playwright / pymupdf / numpy）。\n\n"
                "去「⑥ 使用说明」页点「安装依赖」即可，装完重新打开本窗口。\n"
                "如果装不上，检查网络或换用 一键安装依赖.bat。"))
        else:
            self.log("环境就绪。建议先点左侧「① 登录」扫码一次，然后读取课程列表。", "ok")

    def report_callback_exception(self, exc, val, tb):
        """Tk 回调里抛的异常：pythonw 下本来会被无声吞掉，这里写进日志并弹窗。"""
        try:
            self.log("✗ 界面内部错误：%s" % (str(val)[:200] or type(val).__name__), "err")
        except Exception:
            pass
        _crash(exc, val, tb)

    # ---------- 样式 ----------
    def _style(self):
        st = ttk.Style(self)
        try:
            st.theme_use("clam")
        except Exception:
            pass
        st.configure("TFrame", background=BG)
        st.configure("TLabel", background=BG, foreground=TEXT, font=F_BASE)
        st.configure("Card.TLabel", background=CARD, foreground=TEXT, font=F_BASE)
        st.configure("TCheckbutton", background=CARD, foreground=TEXT, font=F_BASE)
        st.configure("TEntry", fieldbackground=ENTRY_BG, foreground=TEXT,
                     bordercolor=LINE, lightcolor=LINE, darkcolor=LINE, padding=5)
        st.map("TEntry", bordercolor=[("focus", ACCENT)])
        st.configure("TCombobox", padding=(8, 5), arrowsize=13, fieldbackground=ENTRY_BG,
                     background=ENTRY_BG, foreground=TEXT, bordercolor=LINE,
                     lightcolor=ENTRY_BG, darkcolor=ENTRY_BG)
        st.map("TCombobox",
               fieldbackground=[("readonly", ENTRY_BG), ("!disabled", ENTRY_BG)],
               background=[("readonly", ENTRY_BG), ("active", ENTRY_BG)],
               foreground=[("readonly", TEXT)],
               selectbackground=[("readonly", ENTRY_BG)],
               selectforeground=[("readonly", TEXT)],
               bordercolor=[("focus", ACCENT)],
               arrowcolor=[("!disabled", TEXT), ("readonly", TEXT)])
        st.configure("Vertical.TScrollbar", background=BTN_BG, troughcolor=BG,
                     bordercolor=LINE, arrowcolor=TEXT, lightcolor=BTN_BG, darkcolor=BTN_BG)
        st.map("Vertical.TScrollbar", background=[("active", BTN_HOVER)])

    # ---------- 搭界面 ----------
    def _build(self):
        # 顶部装饰细条（主题色的渐变收尾）
        strip = tk.Canvas(self, height=5, bg=BG, highlightthickness=0)
        strip.pack(fill="x", side="top")

        def draw_strip(_e=None):
            try:
                strip.delete("all")
                w = max(strip.winfo_width(), 10)
                n = 60
                for i in range(n):
                    c = mix(ACCENT, BG, (i / (n - 1)) ** 1.3)
                    strip.create_rectangle(int(i * w / n), 0, int((i + 1) * w / n) + 1, 5,
                                           fill=c, outline=c)
            except Exception:
                pass

        strip.bind("<Configure>", draw_strip)

        # 顶栏
        head = tk.Frame(self, bg=CARD, height=84)
        head.pack(fill="x", side="top")
        head.pack_propagate(False)
        tk.Frame(self, bg=LINE, height=1).pack(fill="x", side="top")
        left = tk.Frame(head, bg=CARD)
        left.pack(side="left", padx=(22, 0))
        tk.Label(left, text="雨课堂课件下载器", bg=CARD, fg=TEXT, font=F_TITLE).pack(
            anchor="w", pady=(10, 0))
        tk.Label(left, text="把课程里每一节课的 PPT 原样导出成 PDF · 走「打印课件」通道",
                 bg=CARD, fg=MUTED, font=F_SM).pack(anchor="w")

        right = tk.Frame(head, bg=CARD)
        right.pack(side="right", padx=(0, 18))
        self.pill = tk.Label(right, text="空闲", bg=CHIP_BG, fg=MUTED,
                             font=(FONT, max(10, F_BASE[1] - 1), "bold"), padx=14, pady=5)
        self.pill.pack(side="right", padx=(10, 0))
        self._head_btns = []
        for text, cmd, tip in (("侧栏", self.toggle_side, "显示/隐藏左侧栏"),
                               ("日志", self.toggle_log, "显示/隐藏底部实时日志"),
                               ("A-", lambda: self.zoom(-1), "缩小字号（Ctrl+滚轮也可以）"),
                               ("A+", lambda: self.zoom(1), "放大字号（Ctrl+滚轮也可以）")):
            b = HoverButton(right, text=text, command=cmd, normal=BTN_BG, hover=BTN_HOVER,
                            fg=TEXT, font=F_SM, padx=10, pady=5)
            b.pack(side="right", padx=(6, 0))
            self._head_btns.append(b)

        # 底部状态栏
        bar = tk.Frame(self, bg=CARD, height=36)
        bar.pack(fill="x", side="bottom")
        tk.Frame(self, bg=LINE, height=1).pack(fill="x", side="bottom")
        bar.pack_propagate(False)
        self.status = tk.Label(bar, text="准备就绪", bg=CARD, fg=MUTED, font=F_SM)
        self.status.pack(side="left", padx=18)
        tk.Label(bar, text="只导出自己有权查看的课程内容 · 请勿传播他人课程材料",
                 bg=CARD, fg=FOOTER, font=F_SM).pack(side="right", padx=18)

        # 主区域：垂直分隔（上：侧栏+页面；下：实时日志）
        self.root_paned = tk.PanedWindow(
            self, orient="vertical", bg=LINE, sashwidth=7, sashrelief="flat",
            sashpad=0, bd=0, opaqueresize=True, sashcursor="sb_v_double_arrow")
        self.root_paned.pack(fill="both", expand=True, padx=12, pady=(8, 4))

        self.top_paned = tk.PanedWindow(
            self.root_paned, orient="horizontal", bg=LINE, sashwidth=7, sashrelief="flat",
            sashpad=0, bd=0, opaqueresize=True, sashcursor="sb_h_double_arrow")

        # 侧栏：导航 + 全部日志
        self.side = tk.Frame(self.top_paned, bg=CARD)
        nav = tk.Frame(self.side, bg=CARD)
        nav.pack(fill="x", pady=(8, 0))
        self._nav_items = []
        steps = ["① 登录", "② 选择课程", "③ 导出课件", "④ 体检修补", "⑤ 个性化", "⑥ 使用说明"]
        self._nav_hover = mix(CARD, ACCENT, 0.08)
        for i, s in enumerate(steps):
            row = tk.Frame(nav, bg=CARD)
            row.pack(fill="x", padx=(8, 0), pady=1)
            bar_ = tk.Frame(row, width=4, bg=CARD)
            bar_.pack(side="left", fill="y")
            bar_.pack_propagate(False)
            b = HoverButton(row, text="  " + s, command=lambda i=i: self.show(i),
                            normal=CARD, hover=self._nav_hover, fg=TEXT,
                            font=(FONT, F_BASE[1]), anchor="w", padx=8, pady=10)
            b.pack(side="left", fill="x", expand=True)
            self._nav_items.append({"row": row, "bar": bar_, "btn": b})

        tk.Frame(self.side, bg=LINE, height=1).pack(fill="x", padx=12, pady=(8, 0))
        lh = tk.Frame(self.side, bg=CARD)
        lh.pack(fill="x", padx=14, pady=(8, 2))
        tk.Label(lh, text="全部日志", bg=CARD, fg=TEXT,
                 font=(FONT, F_SM[1], "bold")).pack(side="left")
        self._link_btn(lh, "复制", self.copy_all_log).pack(side="right")
        self._link_btn(lh, "清空", self.clear_log).pack(side="right", padx=(0, 8))
        wrap = tk.Frame(self.side, bg=LINE)
        wrap.pack(fill="both", expand=True, padx=12, pady=(2, 12))
        self.txt_all = self._make_log(wrap, height=10)
        self._scroll_all = ttk.Scrollbar(wrap, orient="vertical", command=self.txt_all.yview)
        self._scroll_all.pack(side="right", fill="y")
        self.txt_all.configure(yscrollcommand=self._scroll_all.set)
        self.txt_all.pack(side="left", fill="both", expand=True)

        # 中间：操作页
        self.area = tk.Frame(self.top_paned, bg=CARD)
        self.pages = []
        for build in (self._p_login, self._p_courses, self._p_export, self._p_fix,
                      self._p_personal, self._p_help):
            f = tk.Frame(self.area, bg=CARD)
            f.place(x=0, y=0, relwidth=1, relheight=1)
            build(f)
            self.pages.append(f)

        # 底部：实时日志
        self.bottom = tk.Frame(self.root_paned, bg=BG)
        bh = tk.Frame(self.bottom, bg=BG)
        bh.pack(fill="x", pady=(4, 2))
        tk.Label(bh, text="实时日志", bg=BG, fg=TEXT, font=(FONT, F_SM[1], "bold")).pack(side="left")
        tk.Label(bh, text="自动滚到最新；要回看历史请用左侧「全部日志」",
                 bg=BG, fg=FOOTER, font=(FONT, max(9, F_SM[1] - 1))).pack(side="left", padx=(10, 0))
        self._link_btn(bh, "清空", self.clear_log, bg=BG).pack(side="right")
        wrap2 = tk.Frame(self.bottom, bg=LINE)
        wrap2.pack(fill="both", expand=True)
        self.txt = self._make_log(wrap2, height=7)
        sb2 = ttk.Scrollbar(wrap2, orient="vertical", command=self.txt.yview)
        self.txt.configure(yscrollcommand=sb2.set)
        sb2.pack(side="right", fill="y")
        self.txt.pack(side="left", fill="both", expand=True)

        # 填进分栏
        self.root_paned.add(self.top_paned, minsize=320, stretch="always")
        self.root_paned.add(self.bottom, minsize=90, height=210, stretch="never")
        self.top_paned.add(self.side, minsize=170, width=262, stretch="never")
        self.top_paned.add(self.area, minsize=460, stretch="always")

        self.show(self.step, animate=False)

        # 记下初始布局，方便「双击分隔条附近」不需要，但 Ctrl+滚轮 缩放用
        self.bind_all("<Control-MouseWheel>", self._on_ctrl_wheel)

    def _sash_hover(self):
        """鼠标凑近分隔条时让它亮起来（提示这里可以拖）。"""
        try:
            px, py = self.winfo_pointerxy()
            rx, ry = self.root_paned.winfo_rootx(), self.root_paned.winfo_rooty()
            rw, rh = self.root_paned.winfo_width(), self.root_paned.winfo_height()
            v_on = False
            if rx <= px <= rx + rw and ry <= py <= ry + rh:
                for i in range(max(0, len(self.root_paned.panes()) - 1)):
                    _sx, sy = self.root_paned.sash_coord(i)
                    if abs(py - (ry + sy)) <= 6:
                        v_on = True
                        break
            if v_on != getattr(self, "_v_glow", False):
                self._v_glow = v_on
                self.root_paned.configure(bg=mix(LINE, ACCENT, 0.55) if v_on else LINE)

            tx, ty = self.top_paned.winfo_rootx(), self.top_paned.winfo_rooty()
            tw, th = self.top_paned.winfo_width(), self.top_paned.winfo_height()
            h_on = False
            if tx <= px <= tx + tw and ty <= py <= ty + th:
                for i in range(max(0, len(self.top_paned.panes()) - 1)):
                    sx, _sy = self.top_paned.sash_coord(i)
                    if abs(px - (tx + sx)) <= 6:
                        h_on = True
                        break
            if h_on != getattr(self, "_h_glow", False):
                self._h_glow = h_on
                self.top_paned.configure(bg=mix(LINE, ACCENT, 0.55) if h_on else LINE)
        except Exception:
            pass

    def _animate(self):
        """状态胶囊的呼吸动画（运行中才动）+ 分隔条靠近高亮。"""
        try:
            if self.busy:
                self._pulse = (self._pulse + 1) % 20
                k = abs(10 - self._pulse) / 10.0
                self.pill.configure(bg=mix(WARN_C, "#ffffff", k * 0.45), fg="#ffffff")
            elif self.pill.cget("text") != "空闲":
                self.pill.configure(text="空闲", bg=CHIP_BG, fg=MUTED)
        except Exception:
            pass
        self._sash_hover()
        self.after(110, self._animate)

    def _make_log(self, parent, height):
        t = tk.Text(parent, height=height, bg=LOG_BG, fg=LOG_FG, insertbackground=LOG_FG,
                    font=F_MONO, bd=0, wrap="none", padx=10, pady=8,
                    selectbackground=mix(ACCENT, LOG_BG, 0.5), selectforeground="#ffffff")
        t.tag_config("info", foreground=LOG_FG)
        t.tag_config("ok", foreground="#5ee6a0")
        t.tag_config("warn", foreground="#ffd166")
        t.tag_config("err", foreground="#ff8a8a")
        t.tag_config("cmd", foreground="#8ab4ff")
        t.configure(state="disabled")
        return t

    def _link_btn(self, parent, text, cmd, bg=None):
        b = HoverButton(parent, text=text, command=cmd, normal=bg or CARD,
                        hover=mix(bg or CARD, ACCENT, 0.12), fg=MUTED, font=F_SM,
                        padx=6, pady=2)
        return b

    def toggle_side(self):
        try:
            if self.side_on:
                self.top_paned.forget(self.side)
            else:
                self.top_paned.add(self.side, minsize=170, width=262, stretch="never", before=self.area)
            self.side_on = not self.side_on
            self.cfg["side"] = self.side_on
            save_cfg(self.cfg)
        except Exception:
            pass

    def toggle_log(self):
        try:
            if self.log_on:
                self.root_paned.forget(self.bottom)
            else:
                self.root_paned.add(self.bottom, minsize=90, height=210, stretch="never")
            self.log_on = not self.log_on
            self.cfg["log"] = self.log_on
            save_cfg(self.cfg)
        except Exception:
            pass

    def zoom(self, delta):
        """改正文字号并立即重建界面。"""
        size = int(self.cfg.get("size") or 12) + delta
        size = max(11, min(16, size))
        if size == int(self.cfg.get("size") or 12):
            return
        self.cfg["size"] = size
        save_cfg(self.cfg)
        self.rebuild()

    def _on_ctrl_wheel(self, e):
        try:
            if not (e.state & 0x0004):
                return
            self.zoom(1 if e.delta > 0 else -1)
        except Exception:
            pass

    # ---------- 通用小部件 ----------
    def _card_title(self, parent, title, desc):
        tk.Label(parent, text=title, bg=CARD, fg=TEXT, font=F_H).pack(anchor="w", padx=26, pady=(20, 4))
        tk.Label(parent, text=desc, bg=CARD, fg=DESC, font=F_BASE, justify="left",
                 wraplength=880).pack(anchor="w", padx=26)

    def _btn(self, parent, text, command, primary=False, side="left", pad=(0, 8), width=0):
        if primary:
            b = HoverButton(parent, text=text, command=command, normal=ACCENT, hover=ACCENT_DK,
                            fg="#ffffff", font=(FONT, F_BASE[1], "bold"), padx=18, pady=9)
        else:
            b = HoverButton(parent, text=text, command=command, normal=BTN_BG, hover=BTN_HOVER,
                            fg=TEXT, font=(FONT, F_BASE[1]), padx=18, pady=9)
        if width:
            b.configure(width=width)
        b.pack(side=side, padx=pad, pady=(0, 6))
        self.actions.append(b)
        return b

    def _row(self, parent, label, pady=(14, 0)):
        r = tk.Frame(parent, bg=CARD)
        r.pack(fill="x", padx=26, pady=pady)
        tk.Label(r, text=label, bg=CARD, fg=TEXT, font=F_BASE, width=11,
                 anchor="w").pack(side="left")
        return r

    def _entry(self, parent, **kw):
        return tk.Entry(parent, font=F_BASE, relief="flat", bg=ENTRY_BG, fg=TEXT,
                        insertbackground=TEXT, highlightthickness=1,
                        highlightbackground=LINE, highlightcolor=ACCENT, **kw)

    # ---------- 页 1：登录 ----------
    def _p_login(self, f):
        self._card_title(f, "第 1 步 · 登录雨课堂",
                         "雨课堂没有「下载 PPT 原文件」的接口，课件只能从「打印课件」页面整页导出。"
                         "所以需要开一个浏览器，进到你的课程里点按钮。\n"
                         "登录只需要做一次：点下面的按钮，在弹出的浏览器窗口里用微信扫码，"
                         "登录状态会存在本机，以后直接用。")
        box = tk.Frame(f, bg=BOX_BG, highlightbackground=LINE, highlightthickness=1)
        box.pack(fill="x", padx=26, pady=(16, 0))
        tk.Label(box, text="小提示", bg=BOX_BG, fg=TEXT, font=(FONT, F_SM[1], "bold")).pack(
            anchor="w", padx=14, pady=(10, 2))
        for line in [
            "· 浏览器窗口弹出后如果没跳到最前面，去任务栏点一下 Edge 图标。",
            "· 扫完码等页面进到「我听的课」就说明登录成功，窗口会自动关掉。",
            "· 已经登录过的话，可以直接去第 2 步。",
        ]:
            tk.Label(box, text=line, bg=BOX_BG, fg=MUTED, font=F_SM).pack(anchor="w", padx=14)
        tk.Frame(box, bg=BOX_BG, height=8).pack()

        row = tk.Frame(f, bg=CARD)
        row.pack(fill="x", padx=26, pady=(16, 0))
        self._btn(row, "打开登录窗口（扫码）", self.do_login, primary=True)
        self.login_state = tk.Label(row, text="尚未登录", bg=CARD, fg=MUTED, font=F_SM)
        self.login_state.pack(side="left", padx=8)

        tk.Label(f, text="登录状态存放位置：%s" % os.path.join(
            os.path.expanduser("~"), ".yxkt", "profile"), bg=CARD, fg=FOOTER,
            font=(FONT, F_SM[1])).pack(anchor="w", padx=28, pady=(10, 0))
        tk.Label(f, text="（换电脑/换账号时才需要重新扫码；同一台电脑上多门课共用一次登录）",
                 bg=CARD, fg=FOOTER, font=(FONT, F_SM[1])).pack(anchor="w", padx=28)

        box2 = tk.Frame(f, bg=BOX_BG, highlightbackground=LINE, highlightthickness=1)
        box2.pack(fill="x", padx=26, pady=(14, 0))
        tk.Label(box2, text="环境自检", bg=BOX_BG, fg=TEXT, font=(FONT, F_SM[1], "bold")).pack(
            anchor="w", padx=14, pady=(10, 4))
        for text, ok in env_report():
            tk.Label(box2, text=("✓ " if ok else "✗ ") + text, bg=BOX_BG,
                     fg=OK_C if ok else ERR_C, font=F_SM).pack(anchor="w", padx=14, pady=1)
        tk.Frame(box2, bg=BOX_BG, height=8).pack()

    # ---------- 页 2：课程 ----------
    def _p_courses(self, f):
        self._card_title(f, "第 2 步 · 选择课程",
                         "点「读取课程列表」会打开浏览器从雨课堂拉取你账号里的课程（「我听的课」全部列出）。\n"
                         "如果一门课都看不到，先去网页版确认这门课确实在这个账号下，并且已经加入班级。\n"
                         "列表是空的？把下面「站点」换成另一个再读一次——有的课挂在主站而不是长江站。")
        rs = tk.Frame(f, bg=CARD)
        rs.pack(fill="x", padx=26, pady=(14, 0))
        tk.Label(rs, text="站点", bg=CARD, fg=TEXT, font=F_BASE, width=11,
                 anchor="w").pack(side="left")
        self.cmb_site = ttk.Combobox(rs, state="readonly", width=34, font=F_BASE,
                                     values=[a for a, _b in SITE_PAIRS])
        self.cmb_site.current(0)
        self.cmb_site.pack(side="left")
        self.cmb_site.bind("<<ComboboxSelected>>",
                           lambda e: self.log("站点切到「%s」，点「读取课程列表」重新读一次。"
                                              % self.cmb_site.get().split("（")[0], "warn"))

        row = tk.Frame(f, bg=CARD)
        row.pack(fill="x", padx=26, pady=(14, 6))
        self._btn(row, "读取课程列表", self.do_courses, primary=True)
        self.course_hint = tk.Label(row, text="还没读取", bg=CARD, fg=MUTED, font=F_SM)
        self.course_hint.pack(side="left", padx=8)

        wrap = tk.Frame(f, bg=LINE, highlightthickness=0)
        wrap.pack(fill="both", expand=True, padx=26, pady=(2, 0))
        self.lst = tk.Listbox(wrap, font=(FONT, F_BASE[1]), bd=0, bg=ENTRY_BG, fg=TEXT,
                              selectbackground=ACCENT_LT, selectforeground=TEXT,
                              highlightthickness=0, activestyle="none", exportselection=False)
        sb = ttk.Scrollbar(wrap, orient="vertical", command=self.lst.yview)
        self.lst.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.lst.pack(side="left", fill="both", expand=True, padx=6, pady=6)
        self.lst.bind("<<ListboxSelect>>", self._on_pick)

        self.picked = tk.Label(f, text="未选择课程", bg=CARD, fg=MUTED,
                               font=(FONT, F_BASE[1], "bold"))
        self.picked.pack(anchor="w", padx=26, pady=(8, 2))

    # ---------- 页 3：导出 ----------
    def _p_export(self, f):
        self._card_title(f, "第 3 步 · 导出课件",
                         "按课时逐个导出：打开课时 → 点「打印课件」→ 等整页图片加载完 → 生成 PDF。"
                         "文件按「日期 课时名」命名，同一节课有多份课件会自动加 _1_ _2_。\n"
                         "中途可以点「中断」；已经导出的文件会保留，下次重跑会自动跳过，不用从头来。")

        r1 = self._row(f, "课程", (14, 0))
        self.lb_course = tk.Label(r1, text="（回第 2 步选一门课）", bg=CARD, fg=MUTED, font=F_BASE)
        self.lb_course.pack(side="left")

        r2 = self._row(f, "保存到")
        self.ent_out = self._entry(r2)
        self.ent_out.pack(side="left", fill="x", expand=True, ipady=4)
        self.ent_out.bind("<Key>", lambda e: setattr(self, "out_touched", True))
        HoverButton(r2, text="浏览…", command=self.pick_out, normal=BTN_BG, hover=BTN_HOVER,
                    fg=TEXT, font=F_SM, padx=12, pady=4).pack(side="left", padx=(8, 0))

        r3 = self._row(f, "只要标题含")
        self.ent_only = self._entry(r3)
        self.ent_only.pack(side="left", fill="x", expand=True, ipady=4)
        tk.Label(r3, text="留空 = 全部课时", bg=CARD, fg=FOOTER, font=F_SM).pack(side="left", padx=8)

        row = tk.Frame(f, bg=CARD)
        row.pack(fill="x", padx=26, pady=(14, 0))
        self.btn_go = self._btn(row, "开始导出", self.do_export, primary=True)
        self._btn(row, "中断", self.do_stop)
        self._link_btn(row, "打开输出文件夹", self.open_out).pack(side="left", padx=6)

        self.pbar = RoundBar(f, height=24)
        self.pbar.pack(fill="x", padx=26, pady=(8, 2))
        self.lb_prog = tk.Label(f, text="尚未开始", bg=CARD, fg=MUTED, font=F_SM)
        self.lb_prog.pack(anchor="w", padx=26)

        self.lb_stat = tk.Label(f, text="", bg=CARD, fg=OK_C, font=(FONT, F_BASE[1], "bold"))
        self.lb_stat.pack(anchor="w", padx=26, pady=(4, 0))
        tk.Label(f, text="导出过程中请不要关闭弹出的浏览器窗口；关掉只会中断当前这一节，"
                         "已经导出的文件不受影响。",
                 bg=CARD, fg=FOOTER, font=(FONT, F_SM[1])).pack(anchor="w", padx=26, pady=(10, 0))

    # ---------- 页 4：体检修补 ----------
    def _p_fix(self, f):
        self._card_title(f, "第 4 步 · 体检与修补（可选）",
                         "偶尔会有某几页的图片没加载出来，PDF 里就是白页（通常因为平台那边的图片链接过期）。"
                         "这里能把它们扫出来，并尽量用同一门课其他课时的同一页补上。")
        r = self._row(f, "课件目录", (14, 0))
        self.ent_dir = self._entry(r)
        self.ent_dir.pack(side="left", fill="x", expand=True, ipady=4)
        HoverButton(r, text="浏览…", command=lambda: self.pick_dir(self.ent_dir), normal=BTN_BG,
                    hover=BTN_HOVER, fg=TEXT, font=F_SM, padx=12, pady=4).pack(side="left", padx=(8, 0))

        row = tk.Frame(f, bg=CARD)
        row.pack(fill="x", padx=26, pady=(14, 0))
        self._btn(row, "检查空白页", self.do_check, primary=True)
        self._btn(row, "检查并出预览图", lambda: self.do_check(grid=True))
        self._btn(row, "试运行补页", lambda: self.do_fix(apply=False))
        self._btn(row, "真的补页", lambda: self.do_fix(apply=True))

        row1b = tk.Frame(f, bg=CARD)
        row1b.pack(fill="x", padx=26, pady=(4, 0))
        self._btn(row1b, "核对是否导全", self.do_verify)
        tk.Label(row1b, text="对照平台课时列表查有没有漏（要联网，用已登录的账号）",
                 bg=CARD, fg=FOOTER, font=(FONT, F_SM[1])).pack(side="left", padx=6)

        box = tk.Frame(f, bg=BOX_BG, highlightbackground=LINE, highlightthickness=1)
        box.pack(fill="x", padx=26, pady=(12, 0))
        tk.Label(box, text="说明", bg=BOX_BG, fg=TEXT, font=(FONT, F_SM[1], "bold")).pack(
            anchor="w", padx=14, pady=(8, 2))
        for line in [
            "· 「试运行补页」只列清单，不写文件；「真的补页」写到目录下 _fixed 子文件夹，不动原件。",
            "· 补页只认同一个讲义的其他课时：跨课程硬拼会把别的章节内容贴进来，宁可不补。",
            "· 报告写在目录里：02_空白页自检.txt / 00_课件清单.txt / 01_课时完整核对.txt。",
        ]:
            tk.Label(box, text=line, bg=BOX_BG, fg=MUTED, font=F_SM, wraplength=800,
                     justify="left").pack(anchor="w", padx=14)
        tk.Frame(box, bg=BOX_BG, height=8).pack()

    # ---------- 页 5：个性化 ----------
    def _p_personal(self, f):
        self._card_title(f, "个性化设置",
                         "换主题、换字体、调字号——点「应用」马上生效并记住（存在 ~\\.yxkt\\gui_config.json）。\n"
                         "布局也能随手拖：左侧栏、底部日志、中间页面之间的分隔条按住拖；顶栏按钮可以收起侧栏/日志。")
        tk.Label(f, text="主题", bg=CARD, fg=TEXT, font=(FONT, F_SM[1], "bold")).pack(
            anchor="w", padx=26, pady=(12, 4))
        sw = tk.Frame(f, bg=CARD)
        sw.pack(anchor="w", padx=(26, 0))
        self._swatches = []
        for idx, (key, th) in enumerate(THEMES.items()):
            cell = tk.Frame(sw, bg=CARD)
            cell.grid(row=idx // 3, column=idx % 3, padx=(0, 14), pady=(0, 8), sticky="w")
            cv = tk.Canvas(cell, width=104, height=58, bg=CARD, highlightthickness=0, cursor="hand2")
            cv.pack(anchor="w")
            cv.bind("<Button-1>", lambda e, k=key: self._pick_theme(k))
            tk.Label(cell, text=th["name"], bg=CARD, fg=MUTED, font=F_SM).pack(anchor="w")
            self._swatches.append((key, cv))

        row = tk.Frame(f, bg=CARD)
        row.pack(fill="x", padx=26, pady=(4, 0))
        tk.Label(row, text="界面字体", bg=CARD, fg=TEXT, font=F_BASE).pack(side="left")
        self._v_font = tk.StringVar(value=self._pending.get("font", FONT_CHOICES[0]))
        cmb_font = ttk.Combobox(row, state="readonly", width=20, font=F_BASE,
                                textvariable=self._v_font, values=FONT_CHOICES)
        cmb_font.pack(side="left", padx=(10, 16))
        cmb_font.bind("<<ComboboxSelected>>", lambda e: self._on_personal_change())
        tk.Label(row, text="正文字号", bg=CARD, fg=TEXT, font=F_BASE).pack(side="left")
        self._v_size = tk.StringVar(value=str(self._pending.get("size", 12)))
        cmb_size = ttk.Combobox(row, state="readonly", width=5, font=F_BASE,
                                textvariable=self._v_size, values=["11", "12", "13", "14", "15", "16"])
        cmb_size.pack(side="left", padx=(10, 16))
        cmb_size.bind("<<ComboboxSelected>>", lambda e: self._on_personal_change())
        tk.Label(row, text="日志字号", bg=CARD, fg=TEXT, font=F_BASE).pack(side="left")
        self._v_mono = tk.StringVar(value=str(self._pending.get("mono", 11)))
        cmb_mono = ttk.Combobox(row, state="readonly", width=4, font=F_BASE,
                                textvariable=self._v_mono, values=["10", "11", "12", "13"])
        cmb_mono.pack(side="left", padx=(10, 0))
        cmb_mono.bind("<<ComboboxSelected>>", lambda e: self._on_personal_change())

        tk.Label(f, text="预览（按当前选择实时显示，还没保存）", bg=CARD, fg=FOOTER,
                 font=(FONT, F_SM[1])).pack(anchor="w", padx=26, pady=(10, 2))
        self._prev = tk.Frame(f, bg=CARD, highlightbackground=LINE, highlightthickness=1)
        self._prev.pack(fill="x", padx=26)

        row2 = tk.Frame(f, bg=CARD)
        row2.pack(fill="x", padx=26, pady=(12, 0))
        self._btn(row2, "应用设置", self.do_apply_cfg, primary=True)
        self._btn(row2, "恢复默认", self.do_reset_cfg)
        tk.Label(row2, text="配置文件：%s" % CONFIG_PATH, bg=CARD, fg=FOOTER,
                 font=(FONT, F_SM[1])).pack(side="left", padx=6)
        self._draw_swatches()
        self._update_preview()

    def _pick_theme(self, key):
        self._pending["theme"] = key
        self._draw_swatches()
        self._update_preview()

    def _on_personal_change(self):
        self._pending["font"] = self._v_font.get()
        try:
            self._pending["size"] = int(self._v_size.get())
            self._pending["mono"] = int(self._v_mono.get())
        except Exception:
            pass
        self._update_preview()

    def _draw_swatches(self):
        for key, cv in self._swatches:
            try:
                cv.delete("all")
            except Exception:
                continue
            th = THEMES[key]
            sel = (key == self._pending.get("theme"))
            # 外框：选中用主题强调色描边
            _rrect(cv, 2, 2, 102, 56, 10, th["accent"] if sel else th["line"])
            _rrect(cv, 4, 4, 100, 54, 8, th["bg"])
            _rrect(cv, 9, 10, 26, 48, 5, th["card"])
            _rrect(cv, 32, 14, 60, 21, 3, th["text"])
            _rrect(cv, 32, 27, 92, 33, 3, th["muted"])
            _rrect(cv, 32, 38, 58, 46, 4, th["accent"])
            if sel:
                cv.create_oval(84, 6, 98, 20, fill=th["accent"], outline="")
                cv.create_text(91, 13, text="✓", fill="#ffffff", font=(FONT, 8, "bold"))

    def _update_preview(self):
        try:
            for w in self._prev.winfo_children():
                w.destroy()
        except Exception:
            return
        cc = compute_colors(self._pending.get("theme", "blue"))
        fam = self._pending.get("font") or FONT_CHOICES[0]
        try:
            sz = int(self._pending.get("size") or 12)
        except Exception:
            sz = 12
        self._prev.configure(bg=cc["card"], highlightbackground=cc["line"])
        inner = tk.Frame(self._prev, bg=cc["card"])
        inner.pack(fill="x", padx=16, pady=10)
        tk.Label(inner, text="第 3 步 · 导出课件", bg=cc["card"], fg=cc["text"],
                 font=(fam, sz + 4, "bold")).pack(anchor="w")
        tk.Label(inner, text="按课时逐个导出：打开课时 → 点「打印课件」→ 等整页图片加载完 → 生成 PDF。",
                 bg=cc["card"], fg=cc["desc"], font=(fam, sz)).pack(anchor="w", pady=(2, 0))
        r = tk.Frame(inner, bg=cc["card"])
        r.pack(anchor="w", pady=(8, 0))
        tk.Label(r, text=" 开始导出 ", bg=cc["accent"], fg="#ffffff",
                 font=(fam, sz, "bold"), padx=10, pady=4).pack(side="left")
        tk.Label(r, text=" 试运行补页 ", bg=cc["btn"], fg=cc["text"],
                 font=(fam, sz), padx=10, pady=4).pack(side="left", padx=(8, 0))
        tk.Label(r, text=" 次要说明文字", bg=cc["card"], fg=cc["muted"],
                 font=(fam, sz - 1)).pack(side="left", padx=(10, 0))

    def do_apply_cfg(self):
        self._on_personal_change()
        cfg = dict(self.cfg)
        cfg.update(self._pending)
        save_cfg(cfg)
        self.cfg = dict(cfg)
        self.rebuild()
        self.show(4, animate=False)
        self.log("已应用个性化设置：主题 %s · 字体 %s · 正文 %d · 日志 %d"
                 % (THEMES.get(cfg["theme"], {}).get("name", cfg["theme"]), cfg["font"],
                    int(cfg["size"]), int(cfg["mono"])), "ok")

    def do_reset_cfg(self):
        cfg = dict(DEFAULT_CFG)
        save_cfg(cfg)
        self.cfg = dict(cfg)
        self._pending = dict(cfg)
        self.side_on, self.log_on = True, True
        self.rebuild()
        self.show(4, animate=False)
        self.log("已恢复默认外观（清爽蓝 / 微软雅黑 UI / 12 号）。", "ok")

    # ---------- 页 6：说明 ----------
    def _p_help(self, f):
        self._card_title(f, "使用说明 / 常见问题", "先看这一页，遇事不慌。")
        wrap = tk.Frame(f, bg=CARD)
        wrap.pack(fill="both", expand=True, padx=26, pady=(12, 0))
        t = tk.Text(wrap, font=(FONT, F_BASE[1]), bg=ENTRY_BG, fg=TEXT, bd=0, wrap="word",
                    padx=16, pady=12, spacing1=2, spacing3=6)
        sb = ttk.Scrollbar(wrap, orient="vertical", command=t.yview)
        t.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        t.pack(side="left", fill="both", expand=True)
        t.insert("end", HELP_TEXT)
        t.configure(state="disabled")

        row = tk.Frame(f, bg=CARD)
        row.pack(fill="x", padx=26, pady=(10, 12))
        self._btn(row, "安装依赖", self.do_install, primary=True)
        self._btn(row, "打开数据目录", lambda: self.open_path(os.path.join(
            os.path.expanduser("~"), ".yxkt")))

    # ---------- 页面切换（带一点滑入动画）----------
    def show(self, i, animate=True):
        self.step = i
        for k, it in enumerate(self._nav_items):
            on = (k == i)
            it["bar"].configure(bg=ACCENT if on else CARD)
            it["row"].configure(bg=ACCENT_LT if on else CARD)
            it["btn"].set_colors(ACCENT_LT if on else CARD,
                                 ACCENT_LT if on else self._nav_hover,
                                 ACCENT_DK if on else TEXT)
            it["btn"].configure(font=(FONT, F_BASE[1], "bold" if on else "normal"))
        if not self.pages:
            return
        page = self.pages[i]
        page.tkraise()
        self._slide_token += 1
        tok = self._slide_token
        if not animate:
            page.place(x=0, y=0, relwidth=1, relheight=1)
            return
        steps = [22, 14, 8, 3, 0]
        page.place(x=steps[0], y=0, relwidth=1, relheight=1)

        def step(idx=[0]):
            try:
                if tok != self._slide_token:
                    return
                idx[0] += 1
                if idx[0] >= len(steps):
                    page.place_configure(x=0)
                    return
                page.place_configure(x=steps[idx[0]])
                self.after(16, step)
            except Exception:
                pass

        self.after(16, step)

    # ---------- 日志（双份：左侧全量 + 底部实时）----------
    def log(self, msg, tag="info"):
        line = "%s  %s\n" % (time.strftime("%H:%M:%S"), msg)
        self.history.append((line, tag))
        if len(self.history) > 5000:
            self.history = self.history[-4000:]
        for txt, auto in ((self.txt_all, False), (self.txt, True)):
            if txt is None:
                continue
            try:
                txt.configure(state="normal")
                txt.insert("end", line, tag)
                if auto:
                    txt.see("end")
                txt.configure(state="disabled")
            except Exception:
                pass
        # 限制长度，别让 Text 越滚越慢
        for txt, limit in ((getattr(self, "txt", None), 2600), (getattr(self, "txt_all", None), 6000)):
            if txt is None:
                continue
            try:
                n = int(txt.index("end-1c").split(".")[0])
                if n > limit:
                    txt.configure(state="normal")
                    txt.delete("1.0", "%d.0" % (n - limit + 600))
                    txt.configure(state="disabled")
            except Exception:
                pass

    def clear_log(self):
        self.history = []
        for txt in (getattr(self, "txt_all", None), getattr(self, "txt", None)):
            if txt is None:
                continue
            try:
                txt.configure(state="normal")
                txt.delete("1.0", "end")
                txt.configure(state="disabled")
            except Exception:
                pass

    def copy_all_log(self):
        try:
            txt = self.txt_all.get("1.0", "end-1c")
            self.clipboard_clear()
            self.clipboard_append(txt)
            self.set_status("全部日志已复制到剪贴板", OK_C)
        except Exception as e:
            self.set_status("复制失败：%s" % e, ERR_C)

    def set_status(self, text, color=MUTED):
        self.status.configure(text=text, fg=color)

    def site_args(self):
        try:
            return ["--site", SITE_PAIRS[self.cmb_site.current() or 0][1]]
        except Exception:
            return ["--site", "changjiang"]

    def set_busy(self, busy, text=""):
        self.busy = bool(busy)
        for b in self.actions:
            try:
                b.configure(state="disabled" if busy else "normal")
            except Exception:
                pass
        for b in getattr(self, "_head_btns", []):
            try:
                b.configure(state="disabled" if busy else "normal")
            except Exception:
                pass
        if busy:
            self.pill.configure(text="运行中", bg=WARN_C, fg="#ffffff")
            try:
                self.pbar.set(running=True)
            except Exception:
                pass
            if text:
                self.set_status(text)
        else:
            self.pill.configure(text="空闲", bg=CHIP_BG, fg=MUTED)
            try:
                self.pbar.set(running=False)
            except Exception:
                pass
            if text:
                self.set_status(text)

    # ---------- 子进程任务 ----------
    def run(self, args, kind, on_event=None, on_finish=None, busy_text=""):
        """跑一条 `python -m yxkt ...` 命令。"""
        return self._spawn([PY, "-u", "-m", "yxkt"] + args, kind,
                           on_event=on_event, on_finish=on_finish, busy_text=busy_text)

    def _spawn(self, argv, kind, on_event=None, on_finish=None, busy_text=""):
        if self.proc is not None and self.proc.poll() is None:
            messagebox.showinfo("正在忙", "上一个任务还没结束。\n等它跑完，或者点「中断」。")
            return False
        if kind != "pip" and missing_deps():
            messagebox.showwarning("缺依赖", "还没装运行库（playwright / pymupdf / numpy）。\n"
                                            "点「⑥ 使用说明」页里的「安装依赖」按钮。")
            return False
        self.job = {"kind": kind, "on_event": on_event, "on_finish": on_finish}
        self.set_busy(True, busy_text or "运行中…")
        self.log("▶ %s" % (busy_text or kind), "cmd")
        env = os.environ.copy()
        env["YXKT_EVENTS"] = "1"
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONUNBUFFERED"] = "1"
        try:
            self.proc = subprocess.Popen(
                argv, cwd=APP_DIR, env=env, stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, encoding="utf-8", errors="replace", bufsize=1,
                creationflags=NO_WINDOW,
            )
        except Exception as e:
            self.log("✗ 启动失败：%s" % e, "err")
            self.set_busy(False)
            self.proc = None
            return False
        threading.Thread(target=self._reader, args=(self.proc,), daemon=True).start()
        return True

    def _reader(self, proc):
        try:
            for line in proc.stdout:
                self.q.put(("line", line.rstrip("\r\n")))
        finally:
            self.q.put(("end", proc.wait()))

    def _pump(self):
        try:
            while True:
                kind, payload = self.q.get_nowait()
                if kind == "line":
                    self._on_line(payload)
                else:
                    self._on_end(payload)
        except queue.Empty:
            pass
        except Exception:
            pass
        self.after(80, self._pump)

    def _on_line(self, s):
        if s.startswith("@@EV "):
            try:
                ev = json.loads(s[5:])
            except Exception:
                return
            job = self.job or {}
            cb = job.get("on_event")
            if cb:
                try:
                    cb(ev)
                except Exception:
                    pass
            return
        if not s.strip():
            return
        s = re.sub(r"^\d{1,2}:\d{2}:\d{2}\s+", "", s.strip())
        tag = "info"
        if "✗" in s or "Traceback" in s or "出错" in s:
            tag = "err"
        elif "✓" in s:
            tag = "ok"
        elif "！" in s or "⚠" in s or "可补" in s:
            tag = "warn"
        self.log(s, tag)

    def _on_end(self, code):
        job = self.job or {}
        self.job = None
        self.proc = None
        self.set_busy(False)
        if code == 130:
            self.log("■ 已中断（已导出的文件都在）", "warn")
            self.set_status("已中断", WARN_C)
        elif code == 0:
            self.log("■ 完成", "ok")
            self.set_status("完成", OK_C)
            try:
                self.pill.configure(text="完成", bg=OK_C, fg="#ffffff")
                self.after(1400, lambda: (not self.busy) and self.pill.configure(
                    text="空闲", bg=CHIP_BG, fg=MUTED))
            except Exception:
                pass
        else:
            self.log("■ 结束（退出码 %s）：上面带 ✗ 的一行就是原因。看不懂就复制整段日志。" % code, "err")
            self.set_status("出错了，看日志最后几行", ERR_C)
        if job.get("on_finish"):
            try:
                job["on_finish"](code)
            except Exception:
                pass

    def do_stop(self):
        if self.proc and self.proc.poll() is None:
            self.log("… 正在中断（会结束子进程，浏览器窗口请手动关掉）", "warn")
            try:
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(self.proc.pid)],
                               creationflags=NO_WINDOW, capture_output=True)
            except Exception:
                try:
                    self.proc.kill()
                except Exception:
                    pass
        else:
            self.log("当前没有正在跑的任务。", "warn")

    # ---------- 动作：登录 ----------
    def do_login(self):
        self.login_state.configure(text="等待扫码…", fg=WARN_C)
        self.set_status("浏览器正在打开，请在窗口里扫码")

        def fin(code):
            if code == 0:
                self.login_state.configure(text="✓ 已登录", fg=OK_C)
                messagebox.showinfo("登录成功", "登录完成，状态已保存。\n接下来去第 2 步「读取课程列表」。")
            else:
                self.login_state.configure(text="未登录 / 超时", fg=ERR_C)

        self.run(self.site_args() + ["--timeout", "600", "login"], "login", on_finish=fin,
                 busy_text="打开浏览器等待扫码（最多 10 分钟）")

    # ---------- 动作：课程 ----------
    def do_courses(self):
        self.course_hint.configure(text="正在读取…", fg=MUTED)

        def ev(e):
            if e.get("k") == "courses":
                items = e.get("items") or []
                self.courses = items
                self.lst.delete(0, "end")
                for c in items:
                    self.lst.insert("end", "   %s" % c.get("name", ""))
                self.course_hint.configure(
                    text="共 %d 门课 · 点一行选中" % len(items),
                    fg=OK_C if items else WARN_C)
                if items and not self.sel_course:
                    self.lst.selection_set(0)
                    self._on_pick()
                if not items:
                    self.log("这个账号里没读到课程。确认一下这门课是不是在「我听的课」里。", "warn")

        def fin(code):
            if code != 0:
                self.course_hint.configure(text="读取失败，看日志", fg=ERR_C)
                return
            self.log("课程列表已刷新，去第 3 步开始导出。", "ok")
            if self.courses:
                self.show(2)

        self.run(self.site_args() + ["--timeout", "600", "courses"], "courses", on_event=ev,
                 on_finish=fin, busy_text="读取课程列表")

    def _on_pick(self, event=None):
        sel = self.lst.curselection()
        if not sel:
            return
        idx = sel[0]
        if idx >= len(self.courses):
            return
        c = self.courses[idx]
        self.sel_course = c
        self.picked.configure(text="已选择：%s" % c.get("name"), fg=OK_C)
        self.lb_course.configure(text=c.get("name"), fg=TEXT)
        if not self.out_touched:
            self.ent_out.delete(0, "end")
            self.ent_out.insert(0, os.path.join(desktop_dir(), "雨课堂课件", safe_name(c.get("name"))))
        self.set_status("已选课程：%s" % c.get("name"), TEXT)

    # ---------- 动作：导出 ----------
    def pick_out(self):
        d = filedialog.askdirectory(initialdir=self.ent_out.get() or desktop_dir(),
                                    title="选一个文件夹存放 PDF")
        if d:
            self.out_touched = True
            self.ent_out.delete(0, "end")
            self.ent_out.insert(0, os.path.normpath(d))

    def do_export(self):
        if not self.sel_course:
            messagebox.showinfo("还没选课", "先去第 2 步「读取课程列表」并选中一门课。")
            self.show(1)
            return
        out = self.ent_out.get().strip()
        if not out:
            messagebox.showinfo("缺输出目录", "选一个文件夹放导出的 PDF。")
            return
        try:
            os.makedirs(out, exist_ok=True)
        except Exception as e:
            messagebox.showerror("目录不可用", "这个文件夹建不了：%s\n换个位置（比如桌面）再试。" % e)
            return
        self.last_out = out
        self.pbar.set(value=0, maximum=100, text="正在打开浏览器…", running=True)
        self.lb_prog.configure(text="正在打开浏览器…")
        self.lb_stat.configure(text="")

        args = self.site_args() + ["--timeout", "900", "export",
                                   "--course", self.sel_course["name"], "--out", out]
        only = self.ent_only.get().strip()
        if only:
            args += ["--only", only]

        state = {"n": 0, "done": 0, "pages": 0, "broken": 0}

        def ev(e):
            k = e.get("k")
            if k == "total":
                state["n"] = e.get("n") or 0
                self.pbar.set(value=0, maximum=max(1, state["n"]),
                              text="0 / %d 个课时" % state["n"], running=True)
                self.lb_prog.configure(text="共 %d 个课时，开始导出…" % state["n"])
            elif k == "lesson":
                i, n = e.get("i", 0), e.get("n", 0)
                self.pbar.set(value=max(0, i - 1), maximum=max(1, n),
                              text="第 %d / %d 个" % (i, n), running=True)
                self.lb_prog.configure(text="第 %d/%d 个课时：%s" % (i, n, e.get("name", "")))
                self.set_status("导出中 %d/%d" % (i, n), TEXT)
            elif k == "file":
                state["done"] += 1
                state["pages"] += e.get("pages") or 0
                b = e.get("broken") or []
                if b:
                    state["broken"] += 1
                    self.log("  ⚠ %s 有 %d 页空白 %s（第 4 步可以补）" % (e.get("name"), len(b), b), "warn")
                self.lb_stat.configure(
                    text="已导出 %d 份 · %d 页%s" % (
                        state["done"], state["pages"],
                        ("  ·  %d 份有空白页" % state["broken"]) if state["broken"] else ""))
            elif k == "done":
                self.pbar.set(value=self.pbar.maximum, running=False, text="完成")
                self.lb_prog.configure(text="全部完成")
                self.set_status("导出完成", OK_C)
            elif k == "fatal":
                self.log("→ %s" % (e.get("hint") or ""), "warn")

        def fin(code):
            if code != 0:
                self.pbar.set(running=False)
                if self.last_out:
                    self.ent_dir.delete(0, "end")
                    self.ent_dir.insert(0, self.last_out)
                return
            self.ent_dir.delete(0, "end")
            self.ent_dir.insert(0, self.last_out or "")
            msg = "导出结束。\n\n文件在：\n%s\n\n要现在打开这个文件夹看看吗？" % (self.last_out or "")
            if state["broken"]:
                msg += "\n\n其中 %d 份有空白页，可以到第 4 步体检修补。" % state["broken"]
            if messagebox.askyesno("导出完成", msg):
                self.open_out()

        self.run(args, "export", on_event=ev, on_finish=fin,
                 busy_text="导出「%s」的课件" % self.sel_course["name"])

    def open_out(self):
        self.open_path(self.last_out or self.ent_out.get().strip())

    def open_path(self, p):
        if not p:
            return
        if not os.path.exists(p):
            messagebox.showinfo("还没生成", "这个文件夹还不存在：\n%s" % p)
            return
        try:
            if os.name == "nt":
                os.startfile(p)  # noqa: S606
            else:
                subprocess.Popen(["xdg-open", p])
        except Exception as e:
            messagebox.showwarning("打不开", "%s\n\n路径：%s" % (e, p))

    def pick_dir(self, entry):
        d = filedialog.askdirectory(initialdir=entry.get() or desktop_dir(), title="选课件所在文件夹")
        if d:
            entry.delete(0, "end")
            entry.insert(0, os.path.normpath(d))

    # ---------- 动作：体检 ----------
    def _dir(self):
        d = self.ent_dir.get().strip()
        if not d:
            messagebox.showinfo("缺目录", "先选课件所在的文件夹（就是第 3 步的导出目录）。")
            return None
        if not os.path.isdir(d):
            messagebox.showerror("目录不存在", "找不到这个文件夹：\n%s" % d)
            return None
        return d

    def do_check(self, grid=False):
        d = self._dir()
        if not d:
            return
        args = ["check", "--dir", d] + (["--grid"] if grid else [])
        self.set_status("正在扫描空白页…")

        def ev(e):
            if e.get("k") == "scan":
                hits = e.get("hits") or []
                self.log("共检查 %d 份 PDF，%d 份存在可疑空白页" % (e.get("total", 0), len(hits)),
                         "ok" if not hits else "warn")

        def fin(code):
            if code == 0:
                if messagebox.askyesno("体检完成", "报告已写入：\n02_空白页自检.txt\n\n打开文件夹看看？"):
                    self.open_path(d)

        self.run(args, "check", on_event=ev, on_finish=fin, busy_text="扫描空白页")

    def do_fix(self, apply=False):
        d = self._dir()
        if not d:
            return
        if apply and not messagebox.askyesno(
                "确认补页",
                "会用同一门课其他课时的同一页，补上空白页。\n\n"
                "· 不会改动原文件，结果写到 %s\\_fixed\n"
                "· 只合并能对得上的页，对不上就留空\n\n继续吗？" % d):
            return
        args = ["fix", "--dir", d] + (["--apply"] if apply else [])
        self.set_status("正在比对补页…" if apply else "试运行：只列清单")

        def fin(code):
            if code == 0 and apply:
                if messagebox.askyesno("补页完成", "结果在 %s\\_fixed\n\n打开看看？" % d):
                    self.open_path(os.path.join(d, "_fixed"))
            elif code == 0:
                self.log("这只是试运行。确认清单没问题后，点「真的补页」。", "warn")

        self.run(args, "fix", on_finish=fin, busy_text="补空白页")

    def do_verify(self):
        d = self._dir()
        if not d:
            return
        self.set_status("正在对照平台核对课时…")

        def fin(code):
            if code == 0:
                if messagebox.askyesno("核对完成", "报告写在目录里的 01_课时完整核对.txt\n\n打开文件夹看看？"):
                    self.open_path(d)

        self.run(self.site_args() + ["--timeout", "300", "verify", "--dir", d],
                 "verify", on_finish=fin, busy_text="核对课时是否导全")

    # ---------- 动作：装依赖 ----------
    def do_install(self):
        req = os.path.join(APP_DIR, "requirements.txt")
        if not os.path.exists(req):
            messagebox.showerror("文件缺失", "找不到 requirements.txt，压缩包可能解压不完整。")
            return
        self.log("开始安装依赖（首次 1-3 分钟，走清华镜像，输出见日志）……", "cmd")
        argv = [PY, "-u", "-m", "pip", "install", "-r", req,
                "-i", "https://pypi.tuna.tsinghua.edu.cn/simple"]

        def fin(code):
            if code == 0 and not missing_deps():
                self.log("依赖装好了。关掉本窗口重新打开，就能开始用了。", "ok")
                messagebox.showinfo("安装完成", "依赖装好了。\n请关掉这个窗口重新打开一次。")
            elif code == 0:
                self.log("pip 显示成功，但仍缺库：%s" % ", ".join(missing_deps()), "warn")
            else:
                messagebox.showerror(
                    "安装失败",
                    "自动安装没成功。可以试试手动执行：\n\n"
                    "pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple\n\n"
                    "或者在命令行窗口里跑 一键安装依赖.bat 看详细报错。")

        self._spawn(argv, "pip", on_finish=fin, busy_text="安装依赖（pip）")

    # ---------- 重建界面（应用主题/字体/字号时用，保留状态）----------
    def _snapshot(self):
        return dict(
            step=self.step,
            courses=list(self.courses),
            sel_course=self.sel_course,
            out_touched=self.out_touched,
            last_out=self.last_out,
            out_text=self.ent_out.get() if hasattr(self, "ent_out") else "",
            only_text=self.ent_only.get() if hasattr(self, "ent_only") else "",
            dir_text=self.ent_dir.get() if hasattr(self, "ent_dir") else "",
            login_text=self.login_state.cget("text") if hasattr(self, "login_state") else "尚未登录",
            login_fg=self.login_state.cget("fg") if hasattr(self, "login_state") else MUTED,
            history=list(self.history),
            site_idx=(self.cmb_site.current() if hasattr(self, "cmb_site") else 0),
        )

    def rebuild(self):
        """换主题/字号后整套重画，状态（选课、路径、日志）都保留。"""
        st = self._snapshot()
        try:
            self.unbind_all("<Control-MouseWheel>")
        except Exception:
            pass
        for w in self.winfo_children():
            try:
                w.destroy()
            except Exception:
                pass
        self.actions = []
        self._nav_items = []
        self._swatches = []
        apply_theme(self.cfg)
        self._pending = dict(self.cfg)
        self.configure(bg=BG)
        self._style()
        self._build()
        # 还原状态
        self.step = st["step"]
        self.courses = st["courses"]
        self.sel_course = st["sel_course"]
        self.out_touched = st["out_touched"]
        self.last_out = st["last_out"]
        if st["out_text"]:
            self.ent_out.delete(0, "end")
            self.ent_out.insert(0, st["out_text"])
        if st["only_text"]:
            self.ent_only.insert(0, st["only_text"])
        if st["dir_text"]:
            self.ent_dir.insert(0, st["dir_text"])
        try:
            self.login_state.configure(text=st["login_text"], fg=st["login_fg"])
            if st["site_idx"]:
                self.cmb_site.current(st["site_idx"])
        except Exception:
            pass
        if self.courses:
            self.lst.delete(0, "end")
            for c in self.courses:
                self.lst.insert("end", "   %s" % c.get("name", ""))
            self.course_hint.configure(text="共 %d 门课 · 点一行选中" % len(self.courses), fg=OK_C)
            if self.sel_course:
                names = [c.get("name") for c in self.courses]
                if self.sel_course.get("name") in names:
                    idx = names.index(self.sel_course.get("name"))
                    self.lst.selection_set(idx)
                    self.picked.configure(text="已选择：%s" % self.sel_course.get("name"), fg=OK_C)
                    self.lb_course.configure(text=self.sel_course.get("name"), fg=TEXT)
        # 恢复日志
        if self.history:
            for line, tag in self.history:
                for txt in (self.txt_all, self.txt):
                    try:
                        txt.configure(state="normal")
                        txt.insert("end", line, tag)
                        txt.configure(state="disabled")
                    except Exception:
                        pass
            try:
                self.txt.see("end")
            except Exception:
                pass
        # 侧栏/日志开关
        try:
            if not self.side_on:
                self.top_paned.forget(self.side)
            if not self.log_on:
                self.root_paned.forget(self.bottom)
        except Exception:
            pass
        self.show(self.step, animate=False)


def safe_name(name):
    s = re.sub(r'[\\/:*?"<>|\r\n\t]', "_", (name or "")).strip()
    return s[:80] or "课件"


HELP_TEXT = """【它是怎么工作的】

雨课堂网页上没有「下载 PPT 原文件」的入口，课件是平台按页渲染的图片。能拿到完整版式的唯一办法是：
课时页 → 点「课件」→ 点「打印课件」→ 平台打开一个打印预览页 → 把它存成 PDF。
本程序就是把这一串动作自动化：它开一个真实浏览器，替你去点、去等图片加载、再生成 PDF，
所以出来的版式和你手动「打印 → 另存为 PDF」完全一样。

【为什么第一次要扫码】

程序用的是独立的浏览器配置目录（%USERPROFILE%\\.yxkt\\profile），不碰你日常在用的 Edge/Chrome，
所以第一次需要你扫码登录一次。之后登录状态一直存在那里，除非平台让重新登录。

【标准流程】

1) 第 1 步 扫码登录；
2) 第 2 步 读取课程列表，选中要导出的课；
3) 第 3 步 选存放位置，点「开始导出」。剩下的可以不用管，去干别的事；
4) 第 4 步（可选）体检空白页并补页；还能「核对是否导全」，跟平台课时列表对一遍有没有漏。

【界面小技巧（v2.0 新增）】

· 左侧栏、底部实时日志、中间操作页之间都有分隔条：鼠标按住拖动就能拉大/缩小。
· 顶栏的「侧栏」「日志」按钮可以一键收起/展开；「A+」「A-」或 Ctrl+滚轮可以调字号。
· 「⑤ 个性化」里可以换主题色（6 套）、换界面字体、调正文/日志字号，点「应用」立即生效。
· 左侧「全部日志」保留完整历史、不会被自动滚走；底部「实时日志」才自动滚到最新。

【已知的坑，以及程序怎么绕过】

· 「打印课件」用新窗口打开，普通脚本点击会被浏览器拦截 → 程序发的是真实鼠标事件。
· 打印页先出骨架、图片后加载，不等图就存 PDF 会得到一整页空白 → 程序会逐张预载 + 重挂失败的图，
  直到图片全部就绪才生成 PDF，生成后还会自检一遍有没有空白页。
· 一次性并发几百张图会被课件 CDN 限速 → 程序改成小并发 + 间隔重试。
· 少数课件平台自己就挂了（图片链接过期 403），怎么等都出不来 → 第 4 步用同门课其他课时的同一页补，
  对不上就留空，绝不硬拼。

【常见报错对照】

· 「缺运行库」→ 第 6 页点「安装依赖」，或双击 一键安装依赖.bat。
· 「没能启动浏览器」→ 电脑上没装 Edge/Chrome。装一个 Microsoft Edge 即可（系统一般自带）。
· 「等待超时」→ 网络慢或登录失效。重试一次；还不行就回第 1 步重新扫码。
· 「浏览器窗口被关掉了」→ 导出中途别关那个浏览器窗口。重跑会跳过已完成的文件。
· 「配置目录正被另一个窗口占用」→ 把之前弹出的浏览器窗口全关掉再试。
· 「找不到课程」→ 课程名要对得上；回第 2 步列表里点选，别手打。
· 「课程列表是空的」→ 第 2 步把「站点」换成另一个（长江站 / 主站）再读一次，有的课挂在另一边。

【文件说明】

· PDF 命名：日期 + 课时名；一节课多份课件会加 _1_ _2_。
· 00_课件清单.txt：导出清单（页数/大小/空白页标记）。
· 01_课时完整核对.txt：跟平台课时表对账（第 4 步「核对是否导全」生成）。
· 02_空白页自检.txt：体检报告。
· _manifest.json：断点续传用的记录，别删，删了重跑会覆盖同名文件。
· _fixed 文件夹：补页后的新副本。

【合规提醒】

只导出你自己有权查看的课程内容，供个人学习使用；不要传播、不要公开分享他人课程材料。
"""


def _crash(exc_type, exc, tb):
    """界面级兜底：别让窗口无声消失，写日志 + 弹窗说人话。"""
    import traceback

    text = "".join(traceback.format_exception(exc_type, exc, tb))
    try:
        with open(os.path.join(APP_DIR, "崩溃日志.txt"), "a", encoding="utf-8") as f:
            f.write(time.strftime("\n===== %Y-%m-%d %H:%M:%S =====\n") + text + "\n")
    except Exception:
        pass
    try:
        messagebox.showerror(
            "程序遇到一个错误",
            "界面崩在了这里：\n\n%s\n\n"
            "详细信息已经写进程序目录的「崩溃日志.txt」。\n"
            "如果反复出现，把那个文件发出来就能定位。" % (str(exc)[:400] or exc_type.__name__))
    except Exception:
        pass


def main():
    sys.excepthook = _crash
    try:
        app = App()
    except Exception as e:
        _crash(type(e), e, e.__traceback__)
        return 1
    app.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
