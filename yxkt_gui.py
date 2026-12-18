# -*- coding: utf-8 -*-
"""雨课堂课件下载器 · 图形界面（Tkinter，无需额外安装）

直接双击「雨课堂下载器.bat」就会打开这个窗口；也可以在命令行跑：
    python yxkt_gui.py

界面本身不做浏览器操作，只负责：收集选项 → 调 `python -m yxkt ...` 子进程 →
把子进程的日志/进度事件实时显示出来。好处是界面卡死不影响导出，
中断时直接结束子进程，已导出的文件也不会丢。

v2.1 视觉改版：渐变横幅 + 云朵 Logo + 圆角卡片 + 彩色步骤徽章 + 终端风日志面板。
所有圆角、渐变、图标都是 Canvas 现画的，不引入任何第三方 UI 依赖。
v2.2 起默认外观：正文思源黑体（Noto Sans SC Medium）14 号，标题/横幅用优设标题黑
（本机没装这些字体时按 BODY_FONT_PREFS / DISPLAY_FONT_PREFS 顺位回退，不写死）。
v2.3 新增游戏式新手引导：整窗压暗 + 聚光高亮目标 + 箭头 + 注释卡片；只在第一次打开时
自动放一次（tutorial_done 记在配置里），之后默认不再出现，「个性化」页有「重看新手引导」按钮可随时重放。

布局（都可以用鼠标拖分隔条调大小）：
    顶栏   : 渐变横幅 + Logo + 侧栏/日志开关 + 字号加减 + 状态胶囊
    左栏   : 六步导航（彩色徽章）+ 「全部日志」（完整历史，不动滚动位置）
    中间   : 当前步骤的操作页（可滚动）
    底栏   : 「实时日志」（自动滚到最新）
"""
import json
import os
import queue
import re
import subprocess
import sys
import tempfile
import threading
import time
import tkinter as tk
import tkinter.font as tkfont
from tkinter import filedialog, messagebox, ttk

try:  # 新手引导要抓窗口截图做「压暗 + 聚光」，Pillow 已在 requirements 里；没装就退化成普通卡片
    from PIL import Image, ImageDraw, ImageFilter, ImageGrab, ImageTk
except Exception:  # pragma: no cover
    Image = ImageDraw = ImageFilter = ImageGrab = ImageTk = None

from yxkt import __version__ as VERSION
from yxkt import updater
from yxkt.paths import data_home, data_home_info, profile_dir

APP_DIR = os.path.dirname(os.path.abspath(__file__))
PY = sys.executable
NO_WINDOW = 0x08000000 if os.name == "nt" else 0

# 数据目录：默认 ~/.yxkt；用户目录不可写时自动回退到 LOCALAPPDATA / 程序目录 / TEMP（见 yxkt/paths.py）
CONFIG_PATH = os.path.join(data_home(), "gui_config.json")
# cfg_ver=2：v2.2 起默认字体换成思源黑体（Noto Sans SC Medium）、标题用优设标题黑，默认字号 14
# tutorial_done：新手引导只在第一次打开时自动播放一次，之后默认不再出现（可在个性化里重放）
DEFAULT_CFG = {"theme": "blue", "font": "", "mono_font": "", "size": 14,
               "mono": 12, "side": True, "log": True, "cfg_ver": 2,
               "tutorial_done": False}

# 字体候选（按优先级挑本机装了的第一个，没装就顺位回退，不写死某一台电脑）
BODY_FONT_PREFS = ["Noto Sans SC Medium", "Noto Sans SC", "HarmonyOS Sans SC", "MiSans",
                   "Source Han Sans SC", "Microsoft YaHei UI", "微软雅黑", "Segoe UI"]
DISPLAY_FONT_PREFS = ["优设标题黑", "Smiley Sans", "ZCOOL KuaiLe", "Noto Sans SC Medium", "Noto Sans SC"]
MONO_FONT_PREFS = ["JetBrains Mono", "Cascadia Mono", "Maple Mono", "Consolas", "Courier New"]
FONT_CHOICES_PREFS = ["Noto Sans SC Medium", "Noto Sans SC", "汉仪中黑 197", "华文细黑",
                      "微软雅黑", "Microsoft YaHei UI", "等线", "Segoe UI", "黑体", "宋体", "幼圆"]
DEFAULT_FONT = "Microsoft YaHei UI"
DISPLAY_FONT = "Microsoft YaHei UI"
DEFAULT_MONO = "Consolas"
FONT_CHOICES = ["Microsoft YaHei UI", "微软雅黑", "Segoe UI", "等线", "黑体", "宋体"]
MONO_CHOICES = ["Consolas", "Cascadia Mono", "Courier New"]
SIZE_MIN, SIZE_MAX = 11, 18

# 配色由 apply_theme() 按主题填充（这些全局量在运行期一直有效）
BG = CARD = LINE = TEXT = MUTED = ACCENT = ACCENT_DK = ACCENT_LT = "#000000"
OK_C = WARN_C = ERR_C = DESC = FOOTER = BOX_BG = ENTRY_BG = "#000000"
BTN_BG = BTN_HOVER = BTN_PRESS = TRACK = HILITE = CHIP_BG = "#000000"
ACCENT2 = ACCENT2_LT = ACCENT_TXT = "#000000"
TIP_BG = TIP_FG = INFO_BG = SHADOW = "#000000"
HERO1 = HERO2 = HERO_MUTED = "#000000"
LOG_BG, LOG_FG, LOG_DIM = "#151d33", "#dbe4f3", "#8ea0bd"
DARK = False
THEME = {}
FONT = "Microsoft YaHei UI"
FONT_MONO = "Consolas"
F_SM = F_BASE = F_H = F_TITLE = F_MONO = F_CARD = F_BANNER = F_BIG = F_TINY = ()

HERO_H = 108

# 侧栏六步：图标、标题、副标题、徽章颜色（糖果色，跟主题色搭配）
NAV_ITEMS = [
    ("🔑", "登录", "微信扫码登录", "#3b82f6"),
    ("📚", "选择课程", "读取我听的课", "#14b8a6"),
    ("📦", "导出课件", "整门课一键导出", "#f59e0b"),
    ("🩹", "体检修补", "空白页扫描修补", "#f4726b"),
    ("🎨", "个性化", "主题字体字号", "#8b5cf6"),
    ("💡", "使用说明", "常见问题速查", "#64748b"),
]

# 支持的站点。课程可能在长江站，也可能在主站，读不到课时换一下这里。
SITE_PAIRS = [
    ("长江雨课堂（changjiang.yuketang.cn）", "changjiang"),
    ("雨课堂主站（www.yuketang.cn）", "www"),
]

THEMES = {
    "blue": {"name": "清爽蓝", "bg": "#f3f5f9", "card": "#ffffff", "line": "#dfe4ed",
             "text": "#1f2937", "muted": "#6b7280", "accent": "#3b82f6", "accent2": "#22b8e6",
             "hero1": "#3f86f7", "hero2": "#3fc4ee",
             "ok": "#16a34a", "warn": "#f59e0b", "err": "#ef4444", "dark": False},
    "emerald": {"name": "薄荷绿", "bg": "#eef5ef", "card": "#ffffff", "line": "#d6e4d9",
                "text": "#1d2a21", "muted": "#5d6f63", "accent": "#0e9f6e", "accent2": "#14b8a6",
                "hero1": "#10b981", "hero2": "#2bc9b2",
                "ok": "#16a34a", "warn": "#d97706", "err": "#ef4444", "dark": False},
    "amber": {"name": "暖阳橙", "bg": "#faf4ea", "card": "#fffdf9", "line": "#ecdfca",
              "text": "#2c2417", "muted": "#7b6a53", "accent": "#d46b08", "accent2": "#f59e0b",
              "hero1": "#e07b0a", "hero2": "#f7a23b",
              "ok": "#16a34a", "warn": "#b45309", "err": "#ef4444", "dark": False},
    "violet": {"name": "香芋紫", "bg": "#f4f1fb", "card": "#ffffff", "line": "#e2dbf2",
               "text": "#241f33", "muted": "#6b6480", "accent": "#7457ea", "accent2": "#a78bfa",
               "hero1": "#7457ea", "hero2": "#a78bfa",
               "ok": "#16a34a", "warn": "#d97706", "err": "#ef4444", "dark": False},
    "rose": {"name": "樱花粉", "bg": "#fbf1f4", "card": "#ffffff", "line": "#f0d9e0",
             "text": "#2e1f25", "muted": "#7d6670", "accent": "#d94a7f", "accent2": "#f472b6",
             "hero1": "#e0588a", "hero2": "#f78fb8",
             "ok": "#16a34a", "warn": "#d97706", "err": "#ef4444", "dark": False},
    "dark": {"name": "深夜模式", "bg": "#0f141b", "card": "#161d27", "line": "#2a3441",
             "text": "#e6edf5", "muted": "#8b98a8", "accent": "#3d7bf0", "accent2": "#38bdf8",
             "hero1": "#233f73", "hero2": "#1d5f8a",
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
    accent2 = th.get("accent2") or accent
    th["accent2"] = accent2
    th["accent_dk"] = darken(accent, 0.16)
    th["accent_lt"] = mix(accent, card, 0.84 if not dark else 0.78)
    th["accent2_lt"] = mix(accent2, card, 0.84 if not dark else 0.78)
    th["accent_txt"] = th["accent_dk"] if not dark else mix(accent, "#ffffff", 0.55)
    th["desc"] = mix(text, card, 0.24)
    th["footer"] = mix(muted, card, 0.24)
    th["box"] = mix(card, bg, 0.55)
    th["entry"] = mix(card, bg, 0.34)
    th["btn"] = mix(card, bg, 0.55)
    th["btn_hover"] = mix(th["btn"], accent, 0.14)
    th["btn_press"] = mix(th["btn"], "#000000", 0.08)
    th["track"] = mix(line, card, 0.3)
    th["hilite"] = mix(accent, "#ffffff", 0.45)
    th["chip"] = mix(bg, text, 0.06 if not dark else 0.12)
    th["hero1"] = th.get("hero1") or accent
    th["hero2"] = th.get("hero2") or accent2
    th["hero_muted"] = mix(th["hero2"], "#ffffff", 0.74)
    th["shadow"] = mix(bg, "#000000", 0.07) if not dark else mix(bg, "#000000", 0.45)
    th["tip_bg"] = mix(th["warn"], card, 0.88 if not dark else 0.85)
    th["tip_fg"] = darken(th["warn"], 0.18) if not dark else mix(th["warn"], "#ffffff", 0.15)
    th["info_bg"] = mix(accent, card, 0.88 if not dark else 0.82)
    th["log_bg"] = "#151d33" if not dark else "#0a1017"
    th["log_fg"] = "#dbe4f3" if not dark else "#c9d4e3"
    th["log_dim"] = "#8ea0bd" if not dark else "#7f8ea3"
    return th


def _installed_families():
    try:
        return set(tkfont.families())
    except Exception:
        return set()


def _first_installed(prefs, fallback):
    fams = _installed_families()
    for f in prefs:
        if f in fams:
            return f
    return fallback


def refresh_font_choices():
    """按本机实际装的字体决定默认字体与可选列表（需要 Tk 根窗口已存在）。"""
    global DEFAULT_FONT, DISPLAY_FONT, DEFAULT_MONO, FONT_CHOICES, MONO_CHOICES
    fams = _installed_families()
    DEFAULT_FONT = _first_installed(BODY_FONT_PREFS, "Microsoft YaHei UI")
    DISPLAY_FONT = _first_installed(DISPLAY_FONT_PREFS, DEFAULT_FONT)
    DEFAULT_MONO = _first_installed(MONO_FONT_PREFS, "Consolas")
    FONT_CHOICES = [f for f in FONT_CHOICES_PREFS if f in fams]
    if DEFAULT_FONT not in FONT_CHOICES:
        FONT_CHOICES.insert(0, DEFAULT_FONT)
    MONO_CHOICES = [f for f in MONO_FONT_PREFS if f in fams] or [DEFAULT_MONO]


def apply_theme(cfg):
    """把 cfg 里的主题/字体写进全局量。重建界面前调用。"""
    global BG, CARD, LINE, TEXT, MUTED, ACCENT, ACCENT_DK, ACCENT_LT
    global ACCENT2, ACCENT2_LT, ACCENT_TXT, OK_C, WARN_C, ERR_C, DESC, FOOTER, BOX_BG, ENTRY_BG
    global BTN_BG, BTN_HOVER, BTN_PRESS, TRACK, HILITE, CHIP_BG, DARK, THEME
    global TIP_BG, TIP_FG, INFO_BG, SHADOW, HERO1, HERO2, HERO_MUTED, LOG_BG, LOG_FG, LOG_DIM
    global FONT, FONT_MONO, F_SM, F_BASE, F_H, F_TITLE, F_MONO, F_CARD, F_BANNER, F_BIG, F_TINY
    global HERO_H
    THEME = compute_colors(cfg.get("theme", "blue"))
    BG, CARD, LINE = THEME["bg"], THEME["card"], THEME["line"]
    TEXT, MUTED, ACCENT = THEME["text"], THEME["muted"], THEME["accent"]
    ACCENT2, ACCENT2_LT, ACCENT_TXT = THEME["accent2"], THEME["accent2_lt"], THEME["accent_txt"]
    ACCENT_DK, ACCENT_LT = THEME["accent_dk"], THEME["accent_lt"]
    OK_C, WARN_C, ERR_C = THEME["ok"], THEME["warn"], THEME["err"]
    DESC, FOOTER, BOX_BG, ENTRY_BG = THEME["desc"], THEME["footer"], THEME["box"], THEME["entry"]
    BTN_BG, BTN_HOVER, BTN_PRESS = THEME["btn"], THEME["btn_hover"], THEME["btn_press"]
    TRACK, HILITE, CHIP_BG = THEME["track"], THEME["hilite"], THEME["chip"]
    TIP_BG, TIP_FG, INFO_BG, SHADOW = THEME["tip_bg"], THEME["tip_fg"], THEME["info_bg"], THEME["shadow"]
    HERO1, HERO2, HERO_MUTED = THEME["hero1"], THEME["hero2"], THEME["hero_muted"]
    LOG_BG, LOG_FG, LOG_DIM = THEME["log_bg"], THEME["log_fg"], THEME["log_dim"]
    DARK = bool(THEME.get("dark"))
    FONT = cfg.get("font") or DEFAULT_FONT
    FONT_MONO = cfg.get("mono_font") or DEFAULT_MONO
    s = max(SIZE_MIN, min(SIZE_MAX, int(cfg.get("size") or DEFAULT_CFG["size"])))
    ms = max(10, min(16, int(cfg.get("mono") or DEFAULT_CFG["mono"])))
    # 默认搭配：正文思源黑体 + 标题优设标题黑；用户手动换了正文字体就全界面统一用他选的
    disp = DISPLAY_FONT if FONT == DEFAULT_FONT else FONT
    disp_w = "bold" if disp == FONT else "normal"
    HERO_H = 104 + max(0, s - 12) * 5
    F_TINY = (FONT, max(10, s - 2))
    F_SM = (FONT, max(10, s - 1))
    F_BASE = (FONT, s)
    F_CARD = (FONT, s + 1, "bold")
    F_BIG = (FONT, s + 3, "bold")
    F_H = (FONT, s + 4, "bold")
    F_BANNER = (disp, s + 6, disp_w)
    F_TITLE = (disp, s + 10, disp_w)
    F_MONO = (FONT_MONO, ms)


def load_cfg():
    cfg = dict(DEFAULT_CFG)
    data = {}
    try:
        with open(CONFIG_PATH, encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        data = {}
    if isinstance(data, dict):
        for k in cfg:
            if k in data and data[k] not in (None, ""):
                cfg[k] = data[k]
        # 老版本配置（没有 cfg_ver）：字体/字号升级成新版默认，主题、侧栏/日志开关保留
        try:
            ver = int(data.get("cfg_ver", 1))
        except Exception:
            ver = 1
        if ver < DEFAULT_CFG["cfg_ver"]:
            cfg["font"] = DEFAULT_FONT
            cfg["mono_font"] = DEFAULT_MONO
            cfg["size"] = DEFAULT_CFG["size"]
            cfg["mono"] = DEFAULT_CFG["mono"]
        cfg["cfg_ver"] = DEFAULT_CFG["cfg_ver"]
    if not cfg.get("font"):
        cfg["font"] = DEFAULT_FONT
    if not cfg.get("mono_font"):
        cfg["mono_font"] = DEFAULT_MONO
    if cfg.get("theme") not in THEMES:
        cfg["theme"] = "blue"
    fams = _installed_families()
    if fams:
        if cfg.get("font") not in fams:
            cfg["font"] = DEFAULT_FONT
        if cfg.get("mono_font") not in fams:
            cfg["mono_font"] = DEFAULT_MONO
    return cfg


def save_cfg(cfg):
    try:
        os.makedirs(os.path.dirname(CONFIG_PATH), exist_ok=True)
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


# ---------------------------------------------------------------- 字体量尺
_FONT_CACHE = {}


def _tkfont(spec):
    key = tuple(spec)
    f = _FONT_CACHE.get(key)
    if f is None:
        f = tkfont.Font(font=spec)
        _FONT_CACHE[key] = f
    return f


def _measure(spec, text):
    try:
        return _tkfont(spec).measure(text)
    except Exception:
        return len(text) * 12


def _linespace(spec):
    try:
        return _tkfont(spec).metrics("linespace")
    except Exception:
        return 20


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

    prof = profile_dir()
    rows.append(("登录缓存：%s" % ("已有记录，可能不需要重新扫码"
                               if os.path.isdir(prof) else "还没有，第一次需要扫一次码"), True))
    return rows


def _make_icon(size=32):
    """画一个 32×32 的小图标（渐变圆角底 + 白云 + 雨滴），换掉默认的 Tk 羽毛。"""
    try:
        img = tk.PhotoImage(width=size, height=size)
        img.blank()
        r = 7.0
        h1, h2 = THEMES["blue"]["hero1"], THEMES["blue"]["hero2"]
        for y in range(size):
            for x in range(size):
                dx, dy = min(x, size - 1 - x), min(y, size - 1 - y)
                if dx < r and dy < r and (r - dx) ** 2 + (r - dy) ** 2 > r * r:
                    continue
                col = mix(h1, h2, (x + y) / float(2 * size - 2))
                in_cloud = (((x - 11.5) ** 2 + (y - 14.5) ** 2 <= 4.4 ** 2) or
                            ((x - 16.0) ** 2 + (y - 12.0) ** 2 <= 5.4 ** 2) or
                            ((x - 20.5) ** 2 + (y - 14.5) ** 2 <= 4.2 ** 2) or
                            (10 <= x <= 22 and 14 <= y <= 18))
                if in_cloud:
                    col = "#ffffff"
                for rx in (11, 16, 21):
                    if abs((x + (y - 21) * 0.35) - rx) < 1.0 and 21 <= y <= 26:
                        col = "#e0f2fe"
                img.put(col, (x, y))
        return img
    except Exception:
        return None


# ---------------------------------------------------------------- 画布小部件
def _rrect(cv, x1, y1, x2, y2, r, fill, outline="", width=1, tags=()):
    """Canvas 上的圆角矩形（用 smooth 多边形近似）。"""
    r = max(0.0, min(r, (x2 - x1) / 2.0, (y2 - y1) / 2.0))
    if r < 1:
        return cv.create_rectangle(x1, y1, x2, y2, fill=fill, outline=outline, width=width, tags=tags)
    pts = [x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y2 - r, x2, y2,
           x2 - r, y2, x1 + r, y2, x1, y2, x1, y2 - r, x1, y1 + r, x1, y1]
    return cv.create_polygon(pts, smooth=True, fill=fill, outline=outline, width=width,
                             splinesteps=16, tags=tags)


class PillButton(tk.Canvas):
    """胶囊按钮：悬停/按下变色、可禁用，纯 Canvas 绘制所以是圆角。"""

    def __init__(self, master, text="", command=None, kind="secondary", icon="",
                 bg=None, fg=None, font=None, padx=16, pady=8, min_w=0, **kw):
        self._bg = bg or master.cget("bg")
        super().__init__(master, bg=self._bg, highlightthickness=0, bd=0, **kw)
        self._text, self._icon, self._cmd, self._kind = text, icon, command, kind
        self._state = "normal"
        self._hover = False
        self._press = False
        self._font = font or F_BASE
        self._padx, self._pady, self._min_w = padx, pady, min_w
        self._fg_override = fg
        self._size()
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<ButtonPress-1>", self._on_press)
        self.bind("<ButtonRelease-1>", self._on_release)
        self._redraw()

    # -- 尺寸 / 配色
    def _label(self):
        return (self._icon + " " + self._text) if self._icon else self._text

    def _fspec(self):
        f = self._font
        if self._kind == "primary" and len(f) < 3:
            return (f[0], f[1], "bold")
        return f

    def _size(self):
        f = self._fspec()
        w = max(self._min_w, _measure(f, self._label()) + 2 * self._padx)
        h = _linespace(f) + 2 * self._pady
        tk.Canvas.configure(self, width=int(w), height=int(h))

    def _palette(self):
        k = self._kind
        if k == "primary":
            return ACCENT, ACCENT_DK, darken(ACCENT_DK, 0.12), "#ffffff"
        if k == "soft":
            return ACCENT_LT, mix(ACCENT_LT, ACCENT, 0.16), mix(ACCENT_LT, ACCENT, 0.28), ACCENT_TXT
        if k == "ghost":
            fg = self._fg_override or ACCENT_TXT
            return self._bg, mix(self._bg, fg, 0.12), mix(self._bg, fg, 0.22), fg
        if k == "danger":
            base = mix(ERR_C, CARD, 0.86 if not DARK else 0.80)
            return base, mix(base, ERR_C, 0.18), mix(base, ERR_C, 0.30), ERR_C
        return BTN_BG, BTN_HOVER, BTN_PRESS, TEXT

    def _enabled(self):
        return self._state != "disabled"

    def _redraw(self):
        try:
            self.delete("all")
        except Exception:
            return
        w = int(float(self.cget("width")))
        h = int(float(self.cget("height")))
        fill, hover, press, fg = self._palette()
        if not self._enabled():
            fill = mix(fill, self._bg, 0.58)
            fg = mix(fg, self._bg, 0.48)
        elif self._press:
            fill = press
        elif self._hover:
            fill = hover
        _rrect(self, 0, 0, w, h, h / 2.0, fill)
        self.create_text(w / 2.0, h / 2.0, text=self._label(), fill=fg, font=self._fspec())

    # -- 事件
    def _on_enter(self, _e=None):
        self._hover = True
        if self._enabled():
            try:
                self.configure(cursor="hand2")
            except Exception:
                pass
            self._redraw()

    def _on_leave(self, _e=None):
        self._hover = False
        self._press = False
        try:
            self.configure(cursor="")
        except Exception:
            pass
        self._redraw()

    def _on_press(self, _e=None):
        if self._enabled():
            self._press = True
            self._redraw()

    def _on_release(self, _e=None):
        if self._enabled() and self._press:
            self._press = False
            self._redraw()
            if self._hover and self._cmd:
                self._cmd()

    # -- 兼容 tk 风格接口
    def configure(self, **kw):
        redraw = False
        if "state" in kw:
            self._state = kw.pop("state")
            if self._state == "disabled":
                self._hover = False
                self._press = False
            redraw = True
        if "text" in kw:
            self._text = kw.pop("text")
            redraw = True
        if "icon" in kw:
            self._icon = kw.pop("icon")
            redraw = True
        if "command" in kw:
            self._cmd = kw.pop("command")
        if "fg" in kw:
            self._fg_override = kw.pop("fg")
            redraw = True
        if redraw:
            self._size()
            self._redraw()
        if kw:
            super().configure(**kw)

    config = configure

    def cget(self, key):
        if key == "state":
            return self._state
        if key == "text":
            return self._text
        return super().cget(key)


class Chip(tk.Canvas):
    """小圆角标签（可带一个彩色圆点），用来显示「已登录 / 已选择」这类状态。"""

    def __init__(self, master, text="", bg=None, fill=None, fg=None, dot=None, font=None,
                 padx=12, pady=5, **kw):
        self._bg = bg or master.cget("bg")
        super().__init__(master, bg=self._bg, highlightthickness=0, bd=0, **kw)
        self._text = text
        self._fill = fill or CHIP_BG
        self._fg = fg or MUTED
        self._dot = dot
        self._font = font or F_SM
        self._padx, self._pady = padx, pady
        self._layout()
        self._redraw()

    def _layout(self):
        tw = _measure(self._font, self._text)
        lh = _linespace(self._font)
        dw = 14 if self._dot else 0
        tk.Canvas.configure(self, width=int(tw + dw + 2 * self._padx), height=int(lh + 2 * self._pady))

    def _redraw(self):
        try:
            self.delete("all")
        except Exception:
            return
        w = int(float(self.cget("width")))
        h = int(float(self.cget("height")))
        _rrect(self, 0, 0, w, h, h / 2.0, self._fill)
        x = self._padx
        if self._dot:
            cy = h / 2.0
            self.create_oval(x, cy - 4, x + 8, cy + 4, fill=self._dot, outline="")
            x += 14
        self.create_text(x, h / 2.0, text=self._text, anchor="w", fill=self._fg, font=self._font)

    def configure(self, **kw):
        changed = False
        if "text" in kw:
            self._text = kw.pop("text")
            changed = True
        if "fg" in kw:
            self._fg = kw.pop("fg")
            changed = True
        if "fill" in kw:
            self._fill = kw.pop("fill")
            changed = True
        if "dot" in kw:
            self._dot = kw.pop("dot")
            changed = True
        if "bg" in kw:
            self._bg = kw.pop("bg")
            super().configure(bg=self._bg)
        if changed:
            self._layout()
            self._redraw()
        if kw:
            super().configure(**kw)

    config = configure

    def cget(self, key):
        if key == "text":
            return self._text
        if key == "fg":
            return self._fg
        if key == "fill":
            return self._fill
        return super().cget(key)


class Card(tk.Canvas):
    """圆角卡片：Canvas 画圆角底 + 轻阴影，内部嵌一个 .body Frame 放内容。

    - 默认按内容自动算高（body 变了会自动重新撑开）
    - stretch=True 时高度交给外层（pack fill=both/expand 或 PanedWindow），
      内部 body 跟着卡片一起伸缩（日志面板就用这个模式）
    """

    def __init__(self, master, bg=None, fill=None, radius=18, pad=16, shadow=3,
                 outline=None, stretch=False, height=None, **kw):
        self._bg = bg or master.cget("bg")
        super().__init__(master, bg=self._bg, highlightthickness=0, bd=0, **kw)
        self.fill = fill or CARD
        self.radius = radius
        self.pad = pad
        self.shadow = shadow
        self.outline = outline
        self.stretch = stretch
        self._wrap = []           # [(label, reserve)]
        self.body = tk.Frame(self, bg=self.fill)
        self._win = self.create_window(pad, pad, window=self.body, anchor="nw")
        if height:
            self.configure(height=height)
        self.bind("<Configure>", self._on_conf)
        if stretch:
            self.body.pack_propagate(False)
        else:
            self.body.bind("<Configure>", self._on_body)

    def auto_wrap(self, label, reserve=0):
        """登记一个自动换行的 Label：宽度随卡片变化，reserve 是旁边图标占掉的像素。"""
        self._wrap.append((label, reserve))
        self._apply_wrap()
        return label

    def _apply_wrap(self):
        w = self.winfo_width()
        if w < 60:
            return
        for lb, res in self._wrap:
            try:
                lb.configure(wraplength=max(180, w - 2 * self.pad - res - 8))
            except Exception:
                pass

    def _need_h(self):
        return int(self.body.winfo_reqheight() + 2 * self.pad + self.shadow)

    def _on_body(self, _e=None):
        if self.stretch:
            return
        try:
            h = self._need_h()
            if abs(int(float(self.cget("height"))) - h) > 0:
                self.configure(height=h)
        except Exception:
            pass

    def _on_conf(self, _e=None):
        try:
            w = max(self.winfo_width(), 1)
            h = max(self.winfo_height(), 1)
            self.coords(self._win, self.pad, self.pad)
            if self.stretch:
                self.itemconfigure(self._win, width=max(1, w - 2 * self.pad),
                                   height=max(1, h - 2 * self.pad))
            else:
                self.itemconfigure(self._win, width=max(1, w - 2 * self.pad))
                need = self._need_h()
                if abs(int(float(self.cget("height"))) - need) > 0:
                    self.configure(height=need)
        except Exception:
            pass
        self._apply_wrap()
        self.redraw()

    def redraw(self):
        try:
            self.delete("bg")
        except Exception:
            return
        w, h = self.winfo_width(), self.winfo_height()
        if w < 10 or h < 10:
            return
        r = self.radius
        if self.outline:
            _rrect(self, 0, 0, w, h - self.shadow, r, self.outline, tags="bg")
            _rrect(self, 1.5, 1.5, w - 1.5, h - self.shadow - 1.5, max(0.0, r - 1.5), self.fill, tags="bg")
        elif self.shadow:
            _rrect(self, 1, self.shadow, w - 1, h, r, SHADOW, tags="bg")
            _rrect(self, 0, 0, w, h - self.shadow, r, self.fill, tags="bg")
        else:
            _rrect(self, 0, 0, w, h, r, self.fill, tags="bg")
        self.tag_lower("bg")


class RoundEntry(tk.Canvas):
    """圆角输入框：Canvas 画圆角底和描边，里面嵌真正的 tk.Entry（.entry）。"""

    def __init__(self, master, bg=None, fill=None, height=38, radius=12, font=None, **kw):
        self._bg = bg or master.cget("bg")
        super().__init__(master, bg=self._bg, height=height, highlightthickness=0, bd=0, **kw)
        self._fill = fill or ENTRY_BG
        self._radius = radius
        self._focus = False
        self.entry = tk.Entry(self, font=font or F_BASE, relief="flat", bg=self._fill, fg=TEXT,
                              insertbackground=TEXT, highlightthickness=0, bd=0)
        self._win = self.create_window(12, height / 2.0, window=self.entry, anchor="w")
        self.bind("<Configure>", self._on_conf)
        self.entry.bind("<FocusIn>", self._focus_in, add="+")
        self.entry.bind("<FocusOut>", self._focus_out, add="+")

    def _focus_in(self, _e=None):
        self._focus = True
        self._draw()

    def _focus_out(self, _e=None):
        self._focus = False
        self._draw()

    def _on_conf(self, _e=None):
        try:
            w = max(self.winfo_width(), 20)
            h = int(float(self.cget("height")))
            self.coords(self._win, 12, h / 2.0)
            self.itemconfigure(self._win, width=max(10, w - 24))
        except Exception:
            pass
        self._draw()

    def _draw(self):
        try:
            self.delete("bg")
            w = max(self.winfo_width(), 20)
            h = int(float(self.cget("height")))
        except Exception:
            return
        border = ACCENT if self._focus else LINE
        _rrect(self, 0, 0, w, h, self._radius, border, tags="bg")
        _rrect(self, 1.5, 1.5, w - 1.5, h - 1.5, max(0.0, self._radius - 1.5), self._fill, tags="bg")
        self.tag_lower("bg")


class RoundBar(tk.Canvas):
    """圆角进度条：跑动时带流动高光 / 不确定进度时来回滑动。"""

    def __init__(self, master, height=26, **kw):
        bg = kw.pop("bg", CARD)
        super().__init__(master, height=height, highlightthickness=0, bd=0, bg=bg, **kw)
        self._h = height
        self.value = 0.0
        self.maximum = 100.0
        self.running = False
        self._text = ""
        self._phase = 0
        self._strip = 0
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
                self._tick()
        self._draw()

    def _tick(self):
        if not self.running:
            return
        self._phase = (self._phase + 9) % 200
        self._strip = (self._strip + 4) % 26
        self._draw()
        try:
            self.after(55, self._tick)
        except Exception:
            pass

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
        inner = h - 2 * pad
        if self.running and ratio <= 0.001:
            chunk = max(48.0, (w - 2 * pad) * 0.24)
            span = max(1.0, (w - 2 * pad) - chunk)
            t = self._phase / 200.0
            pos = (1 - abs(2 * t - 1)) * span
            x1 = pad + pos
            _rrect(self, x1, pad, x1 + chunk, h - pad, inner / 2.0, ACCENT)
            _rrect(self, x1 + 5, pad + 5, x1 + chunk - 5, h - pad - 5, max(1.0, (inner - 10) / 2.0),
                   mix(ACCENT, "#ffffff", 0.34))
        elif ratio > 0:
            fw = (w - 2 * pad) * ratio
            _rrect(self, pad, pad, pad + fw, h - pad, min(inner / 2.0, fw / 2.0), ACCENT)
            if fw > 26:
                _rrect(self, pad + 4, pad + 4, pad + fw - 4, pad + inner * 0.46,
                       max(1.0, inner * 0.2), mix(ACCENT, "#ffffff", 0.24))
            if self.running and fw > 18:
                x = pad + self._strip - 8
                while x < pad + fw - 2:
                    a, b = max(pad + 4, x), min(pad + fw - 4, x + 9)
                    if b - a > 1.5:
                        _rrect(self, a, pad + inner * 0.3, b, h - pad - inner * 0.3,
                               max(0.5, inner * 0.2), HILITE)
                    x += 26
        if self._text:
            tf = (FONT, max(9, F_BASE[1] - 1), "bold" if ratio > 0.5 else "normal")
            tw = _measure(tf, self._text)
            t_l, t_r = w / 2.0 - tw / 2.0, w / 2.0 + tw / 2.0
            fw_end = pad + ((w - 2 * pad) * ratio if ratio > 0 else 0)
            if ratio > 0 and fw_end >= t_r and not (self.running and ratio <= 0.001):
                fg = "#ffffff"
            elif ratio > 0 and t_l < fw_end < t_r:
                # 进度正好切在文字中间：垫一个小白底保证看得清
                ch = min(h - 6, _linespace(tf) + 2)
                _rrect(self, t_l - 9, (h - ch) / 2.0, t_r + 9, (h + ch) / 2.0, ch / 2.0, CARD)
                fg = TEXT
            else:
                fg = TEXT
            self.create_text(w / 2.0, h / 2.0, text=self._text, fill=fg, font=tf)


class NavList(tk.Canvas):
    """左侧六步导航：彩色圆徽章 + 标题 + 一行小字，选中项有浅色圆角底和指示条。"""

    def __init__(self, master, items, on_pick, **kw):
        super().__init__(master, bg=CARD, highlightthickness=0, bd=0, **kw)
        self.items = items
        self.on_pick = on_pick
        self.sel = 0
        self.hover = None
        self.configure(height=self._calc_h() * len(items) + 8)
        self.bind("<Configure>", lambda e: self._draw())
        for i in range(len(items)):
            tag = "nav%d" % i
            self.tag_bind(tag, "<Button-1>", lambda e, idx=i: self._click(idx))
            self.tag_bind(tag, "<Enter>", lambda e, idx=i: self._set_hover(idx))
            self.tag_bind(tag, "<Leave>", lambda e, idx=i: self._set_hover(None))
        self._draw()

    def _calc_h(self):
        return int(_linespace((FONT, F_BASE[1], "bold")) + _linespace(F_SM) + 22)

    def _click(self, i):
        if self.on_pick:
            self.on_pick(i)

    def _set_hover(self, i):
        if i != self.hover:
            self.hover = i
            try:
                self.configure(cursor="hand2" if i is not None else "")
            except Exception:
                pass
            self._draw()

    def select(self, i):
        self.sel = i
        self._draw()

    def _draw(self):
        try:
            self.delete("all")
        except Exception:
            return
        w = max(self.winfo_width(), 140)
        ih = self._calc_h()
        try:
            self.configure(height=ih * len(self.items) + 8)
        except Exception:
            pass
        lh1 = _linespace((FONT, F_BASE[1], "bold"))
        lh2 = _linespace(F_SM)
        gsize = max(11, F_BASE[1] - 1)
        for i, (glyph, title, sub, col) in enumerate(self.items):
            y0 = 4 + i * ih
            cy = y0 + ih / 2.0
            tag = "nav%d" % i
            active = (i == self.sel)
            # 整行热区（透明不行，用卡片底色垫一层，保证点空白也能点中）
            self.create_rectangle(4, y0 + 3, w - 4, y0 + ih - 3, fill=CARD, outline="", tags=tag)
            if active:
                _rrect(self, 4, y0 + 3, w - 4, y0 + ih - 3, 14, ACCENT_LT, tags=tag)
                _rrect(self, 4, y0 + 15, 8, y0 + ih - 15, 2, ACCENT, tags=tag)
            elif self.hover == i:
                _rrect(self, 4, y0 + 3, w - 4, y0 + ih - 3, 14, mix(CARD, ACCENT, 0.07), tags=tag)
            # 徽章
            bx = 36
            if DARK:
                badge_bg = col if active else mix(col, CARD, 0.78)
                glyph_fg = "#ffffff" if active else mix(col, "#ffffff", 0.35)
            else:
                badge_bg = col if active else mix(col, CARD, 0.85)
                glyph_fg = "#ffffff" if active else darken(col, 0.08)
            self.create_oval(bx - 16, cy - 16, bx + 16, cy + 16, fill=badge_bg, outline="", tags=tag)
            self.create_text(bx, cy, text=glyph, fill=glyph_fg, font=(FONT, gsize), tags=tag)
            # 文字
            total = lh1 + lh2 + 2
            ty = cy - total / 2.0 + lh1 / 2.0
            self.create_text(62, ty, text=title, anchor="w",
                             fill=ACCENT_TXT if active else TEXT,
                             font=(FONT, F_BASE[1], "bold" if active else "normal"), tags=tag)
            self.create_text(62, ty + lh1 / 2.0 + lh2 / 2.0 + 2, text=sub, anchor="w",
                             fill=DESC if active else MUTED, font=F_SM, tags=tag)


class ScrollPage(tk.Frame):
    """可滚动的页面：Canvas + 内嵌 Frame，内容超出时右侧自动出现滚动条。

    滚轮监听挂在全局，但只处理「指针正停在本页上」的事件：
    页面是叠在一起用 tkraise 切换的，靠 winfo_containing 判断当前可见页，
    这样指针停在卡片/按钮/文字上都能滚，又不会误滚到别的页或日志框。
    """

    def __init__(self, master, bg=None):
        super().__init__(master, bg=bg or BG)
        self._bg = bg or BG
        self.canvas = tk.Canvas(self, bg=self._bg, highlightthickness=0, bd=0)
        self.vsb = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.inner = tk.Frame(self.canvas, bg=self._bg)
        self._win = self.canvas.create_window(0, 0, window=self.inner, anchor="nw")
        self.canvas.configure(yscrollcommand=self._on_scroll_set)
        self.canvas.pack(side="left", fill="both", expand=True)
        self._sb_on = False
        self.inner.bind("<Configure>", self._sync)
        self.canvas.bind("<Configure>", self._on_canvas)
        try:
            self.bind_all("<MouseWheel>", self._wheel, add="+")
        except Exception:
            pass

    def _on_scroll_set(self, lo, hi):
        try:
            if float(lo) <= 0.0 and float(hi) >= 1.0:
                if self._sb_on:
                    self.vsb.pack_forget()
                    self._sb_on = False
            else:
                if not self._sb_on:
                    self.vsb.pack(side="right", fill="y")
                    self._sb_on = True
                self.vsb.set(lo, hi)
        except Exception:
            pass

    def _sync(self, _e=None):
        try:
            self.canvas.configure(scrollregion=(0, 0,
                                                max(self.inner.winfo_reqwidth(), self.canvas.winfo_width()),
                                                max(self.inner.winfo_reqheight(), self.canvas.winfo_height())))
        except Exception:
            pass

    def _on_canvas(self, e):
        try:
            self.canvas.itemconfigure(self._win, width=e.width)
        except Exception:
            pass
        self._sync()

    def _is_mine(self, w):
        while w is not None:
            if w is self:
                return True
            try:
                w = w.master
            except Exception:
                return False
        return False

    def _wheel(self, e):
        try:
            w = self.winfo_containing(*self.winfo_pointerxy())
            if w is None or not self._is_mine(w):
                return
            if w.winfo_class() in ("Text", "Listbox", "TCombobox", "TScrollbar"):
                return
            lo, hi = self.canvas.yview()
            if lo <= 0.0 and hi >= 1.0:
                return
            step = int(-e.delta / 120)
            self.canvas.yview_scroll(step if step else (-1 if e.delta > 0 else 1), "units")
        except Exception:
            pass


def _traffic_dots(parent, bg):
    """终端卡片标题栏上的三个小圆点（红黄绿）。"""
    cv = tk.Canvas(parent, width=42, height=14, bg=bg, highlightthickness=0, bd=0)
    for i, c in enumerate(("#ff5f57", "#febc2e", "#28c840")):
        cv.create_oval(2 + i * 13, 2, 12 + i * 13, 12, fill=c, outline="")
    cv.pack(side="left")
    return cv


# ---------------------------------------------------------------- 新手引导（游戏式聚光教程）
def _grab_app(app):
    """抓当前窗口客户区截图（Pillow 没装 / 抓取失败返回 None）。"""
    if ImageGrab is None:
        return None
    try:
        app.update_idletasks()
        x, y = app.winfo_rootx(), app.winfo_rooty()
        w, h = app.winfo_width(), app.winfo_height()
        if w < 10 or h < 10:
            return None
        img = ImageGrab.grab(bbox=(x, y, x + w, y + h))
        if img.size != (w, h):
            img = img.resize((w, h))
        return img.convert("RGB")
    except Exception:
        return None


class Tutorial:
    """游戏式新手引导：整窗截图压暗 + 聚光抠出目标 + 发光描边 + 箭头 + 注释卡片。

    · 第一次打开自动播放一次；之后默认不再出现，可在「个性化 → 重看新手引导」重放
    · 每张注释卡片底部都写着「没看懂？随时去个性化重放一次」
    · 键盘 ← → 翻页、回车下一步、Esc 跳过；也可以点卡片上的按钮
    · Pillow 抓图失败时退化成居中卡片（依然能翻完所有步骤）
    """

    def __init__(self, app):
        self.app = app
        self.steps = self._make_steps()
        self.idx = 0
        self.cur_rect = None
        self._hole = None
        self._bg_img = None
        self._photo = None
        self._hover = None
        self._phase = 0
        self._arrow = None
        self._after_id = None
        self._resize_job = None
        self._alive = True
        self._closed = False
        self._last_w = 0
        self._last_h = 0
        self.cv = tk.Canvas(app, bg="#0d1424", highlightthickness=0, bd=0)
        self.cv.place(x=0, y=0, relwidth=1, relheight=1)
        tk.Misc.lift(self.cv)   # Canvas.lift 被 tag_raise 占用了，这里要的是窗口层级
        for tag, fn in (("tut_next", self.next), ("tut_prev", self.prev), ("tut_skip", self.skip)):
            self.cv.tag_bind(tag, "<Button-1>", lambda e, f=fn: f())
            self.cv.tag_bind(tag, "<Enter>", lambda e, t=tag: self._hover_to(t))
            self.cv.tag_bind(tag, "<Leave>", lambda e, t=tag: self._hover_to(None))
        self.cv.bind("<Configure>", self._on_conf)
        self._key_seqs = ["<Right>", "<Return>", "<space>", "<Left>", "<Escape>"]
        try:
            app.bind_all("<Right>", lambda e: self.next(), add="+")
            app.bind_all("<Return>", lambda e: self.next(), add="+")
            app.bind_all("<space>", lambda e: self.next(), add="+")
            app.bind_all("<Left>", lambda e: self.prev(), add="+")
            app.bind_all("<Escape>", lambda e: self.skip(), add="+")
            self.cv.focus_set()
        except Exception:
            pass
        self._anim()

    # ---------- 步骤表 ----------
    def _make_steps(self):
        app = self.app
        return [
            dict(title="👋 欢迎使用雨课堂课件下载器",
                 body="把每节课的 PPT 原样收进文件夹，一次导出整门课。\n跟着箭头花 30 秒逛一圈就会用，马上开始吧！",
                 target=lambda: self._r_hero_left(), place="below"),
            dict(title="① 先扫码登录",
                 body="点左侧「登录」，在弹出的浏览器里微信扫码就行。\n登录状态会保存在本机，下次打开不用再扫。",
                 target=lambda: self._r_nav(0), place="right"),
            dict(title="② 读取并选择课程",
                 body="点「读取课程列表」，把你账号里「我听的课」全部拉出来，再点一行选中要导出的那门课。",
                 target=lambda: self._r_nav(1), place="right"),
            dict(title="③ 一键导出课件",
                 body="确认保存位置后点「开始导出」，就可以去喝口水了。\n中途能中断，已经导出的文件会保留，下次接着导。",
                 target=lambda: self._r_nav(2), place="right"),
            dict(title="④ 体检修补（可选）",
                 body="扫一扫有没有空白页，能补的自动补；还能对照平台核对有没有漏课时。不放心就点一下试试。",
                 target=lambda: self._r_nav(3), place="right"),
            dict(title="🎨 个性化：主题、字体、字号",
                 body="主题色、字体、字号都在这儿换，点「应用」立刻生效。\n这里还藏着「重看新手引导」按钮——没看懂、过几天忘了，回来点一下就能重放。",
                 target=lambda: self._r_nav(4), place="right"),
            dict(title="🔁 没看懂？这里能重看",
                 page=4,
                 body="「重看新手引导」按钮就在个性化页底部。\n没看懂、忘了步骤、或者想给同学演示，随时点它就能把这段引导从头再放一次。",
                 target=lambda: app.btn_tut, place="above"),
            dict(title="🧾 全部日志：完整历史都在这",
                 page=0,
                 body="左侧「全部日志」保留完整记录、不会被自动滚走；遇到问题点「复制」发出来就能排查。",
                 target=lambda: app.all_card, place="right"),
            dict(title="📡 实时日志：自动跟到最新",
                 body="底部「实时日志」会自己滚到最新一行，导出进度和报错都在这儿看。",
                 target=lambda: app.log_card, place="above"),
            dict(title="🎛 右上角的小工具",
                 body="收起 / 展开侧栏和日志、调字号（A− / A+，Ctrl+滚轮也行）都在这儿；页面内容长时，鼠标放中间直接滚轮翻看。\n🎉 就这些！现在从左边的「登录」开始吧。",
                 target=lambda: self._r_hero_ctrl(), place="below-left"),
        ]

    # ---------- 目标区域（返回窗口客户区坐标）----------
    def _r_widget(self, w):
        app = self.app
        x = w.winfo_rootx() - app.winfo_rootx()
        y = w.winfo_rooty() - app.winfo_rooty()
        return (float(x), float(y), float(x + w.winfo_width()), float(y + w.winfo_height()))

    def _r_nav(self, i):
        nl = self.app.nav_list
        ih = nl._calc_h()
        x = nl.winfo_rootx() - self.app.winfo_rootx()
        y = nl.winfo_rooty() - self.app.winfo_rooty() + 4 + i * ih
        return (float(x + 2), float(y), float(x + nl.winfo_width() - 2), float(y + ih))

    def _r_hero_left(self):
        hero = self.app.hero
        hx = hero.winfo_rootx() - self.app.winfo_rootx()
        hy = hero.winfo_rooty() - self.app.winfo_rooty()
        h = hero.winfo_height()
        tx = 22 + 58 + 16
        tw = _measure(F_TITLE, "雨课堂课件下载器")
        sw = _measure(F_SM, "把每节课的 PPT 原样收进文件夹 · 一次导出整门课")
        right = tx + max(tw + 76, sw) + 16
        return (hx + 10.0, hy + 10.0, hx + right, hy + h - 10.0)

    def _r_hero_ctrl(self):
        hero = self.app.hero
        r = getattr(self.app, "_hero_ctrl_rect", None)
        if not r:
            return None
        hx = hero.winfo_rootx() - self.app.winfo_rootx()
        hy = hero.winfo_rooty() - self.app.winfo_rooty()
        return (hx + r[0], hy + r[1], hx + r[2], hy + r[3])

    def _resolve_target(self, st):
        try:
            t = st["target"]()
        except Exception:
            return None
        if t is None:
            return None
        if isinstance(t, (tuple, list)):
            return tuple(float(v) for v in t) if len(t) == 4 else None
        try:
            return self._r_widget(t)
        except Exception:
            return None

    # ---------- 翻页 ----------
    def start(self):
        self._goto(0)

    def next(self):
        if not self._alive:
            return
        if self.idx >= len(self.steps) - 1:
            self.close(skipped=False)
            return
        self._goto(self.idx + 1)

    def prev(self):
        if not self._alive or self.idx <= 0:
            return
        self._goto(self.idx - 1)

    def skip(self):
        if self._alive:
            self.close(skipped=True)

    def close(self, skipped=False, silent=False):
        if self._closed:
            return
        self._closed = True
        self._alive = False
        for seq in self._key_seqs:
            try:
                self.app.unbind_all(seq)
            except Exception:
                pass
        if self._after_id is not None:
            try:
                self.app.after_cancel(self._after_id)
            except Exception:
                pass
            self._after_id = None
        if self._resize_job is not None:
            try:
                self.app.after_cancel(self._resize_job)
            except Exception:
                pass
            self._resize_job = None
        try:
            self.cv.destroy()
        except Exception:
            pass
        if getattr(self.app, "tut", None) is self:
            self.app.tut = None
        if not silent:
            try:
                self.app._end_tutorial(skipped)
            except Exception:
                pass

    def abort(self):
        self.close(silent=True)

    def _goto(self, i):
        if not self._alive:
            return
        i = max(0, min(len(self.steps) - 1, i))
        self.idx = i
        self._hover = None
        st = self.steps[i]
        page = st.get("page")
        if page is not None:
            try:
                self.app.show(page, animate=False)
                self.app.update_idletasks()
                self.app.update()
            except Exception:
                pass
        self._ensure_target_visible(st)
        self._show_step()

    def _ensure_target_visible(self, st):
        """目标如果藏在滚动页可视区外，先把页面滚到能看见它的位置。"""
        try:
            t = st["target"]()
        except Exception:
            return
        if t is None or isinstance(t, (tuple, list)):
            return
        page = None
        w = t
        while w is not None:
            if isinstance(w, ScrollPage):
                page = w
                break
            w = getattr(w, "master", None)
        if page is None:
            return
        try:
            page.update_idletasks()
            y = t.winfo_rooty() - page.inner.winfo_rooty()
            h = t.winfo_height()
            ch = page.canvas.winfo_height()
            total = max(page.inner.winfo_reqheight(), 1)
            if ch < 60:
                return
            if y + h + 28 > ch:
                top = min(max(0, y + h + 28 - ch), max(0, total - ch))
                page.canvas.yview_moveto(top / float(total))
                page.update_idletasks()
                self.app.update()
            elif y < 20:
                page.canvas.yview_moveto(max(0, y - 20) / float(total))
                page.update_idletasks()
                self.app.update()
        except Exception:
            pass

    # ---------- 截图压暗 + 聚光 ----------
    def _show_step(self):
        app = self.app
        W = max(app.winfo_width(), 400)
        H = max(app.winfo_height(), 300)
        st = self.steps[self.idx]
        rect = self._resolve_target(st)
        self.cur_rect = rect
        hole = None
        if rect:
            x1, y1, x2, y2 = rect
            pad = 10
            x1 = max(4, int(x1 - pad))
            y1 = max(4, int(y1 - pad))
            x2 = min(W - 4, int(x2 + pad))
            y2 = min(H - 4, int(y2 + pad))
            if x2 - x1 > 16 and y2 - y1 > 16:
                hole = (x1, y1, x2, y2, 16)
        self._hole = hole
        self._capture_bg(W, H)
        try:
            self._last_w = self.cv.winfo_width()
            self._last_h = self.cv.winfo_height()
        except Exception:
            self._last_w, self._last_h = W, H
        self._paint()

    def _capture_bg(self, W, H):
        cv = self.cv
        try:
            cv.place_forget()
        except Exception:
            pass
        try:
            self.app.update_idletasks()
            self.app.update()
        except Exception:
            pass
        img = _grab_app(self.app)
        try:
            cv.place(x=0, y=0, relwidth=1, relheight=1)
            tk.Misc.lift(cv)
            cv.focus_set()
        except Exception:
            pass
        if img is not None and img.size != (W, H):
            try:
                img = img.resize((W, H))
            except Exception:
                img = None
        self._bg_img = self._compose(img, self._hole, W, H) if img is not None else None

    def _compose(self, img, hole, W, H):
        if Image is None or ImageDraw is None:
            return None
        try:
            img = img.convert("RGB")
            if img.size != (W, H):
                img = img.resize((W, H))
            w, h = img.size
            dark = Image.new("RGB", (w, h), (9, 14, 26))
            dimmed = Image.blend(img, dark, 0.68)
            if not hole:
                return dimmed
            x1, y1, x2, y2, r = hole
            mask = Image.new("L", (w, h), 0)
            ImageDraw.Draw(mask).rounded_rectangle([x1, y1, x2, y2], radius=r, fill=255)
            dimmed.paste(img, (0, 0), mask)
            ac = _rgb(ACCENT)
            glow = Image.new("RGBA", (w, h), (0, 0, 0, 0))
            ImageDraw.Draw(glow).rounded_rectangle(
                [x1, y1, x2, y2], radius=r, outline=(ac[0], ac[1], ac[2], 240), width=5)
            if ImageFilter is not None:
                glow = glow.filter(ImageFilter.GaussianBlur(8))
            base = Image.alpha_composite(dimmed.convert("RGBA"), glow)
            d = ImageDraw.Draw(base)
            d.rounded_rectangle([x1, y1, x2, y2], radius=r, outline=(255, 255, 255, 245), width=3)
            d.rounded_rectangle([x1 + 4, y1 + 4, x2 - 4, y2 - 4], radius=max(1, r - 4),
                                outline=(ac[0], ac[1], ac[2], 255), width=2)
            return base.convert("RGB")
        except Exception:
            return img

    # ---------- 画注释卡片 / 箭头 ----------
    def _hover_to(self, tag):
        if self._hover == tag:
            return
        self._hover = tag
        try:
            self.cv.configure(cursor="hand2" if tag else "")
        except Exception:
            pass
        self._paint()

    def _anim(self):
        if not self._alive:
            return
        try:
            if self._arrow:
                ids, sx, sy, bx, by, ux, uy = self._arrow
                self._phase = (self._phase + 1) % 16
                k = self._phase / 16.0
                off = 4.0 * (1 - abs(2 * k - 1))      # 0 → 4 → 0 来回轻轻点头
                ex, ey = bx + ux * off, by + uy * off
                for lid in ids:
                    self.cv.coords(lid, sx, sy, ex, ey)
        except Exception:
            pass
        try:
            self._after_id = self.app.after(70, self._anim)
        except Exception:
            pass

    def _paint(self):
        cv = self.cv
        try:
            cv.delete("all")
        except Exception:
            return
        self._arrow = None
        app = self.app
        W = max(app.winfo_width(), 400)
        H = max(app.winfo_height(), 300)
        st = self.steps[self.idx]
        n = len(self.steps)
        if self._bg_img is not None and ImageTk is not None:
            try:
                self._photo = ImageTk.PhotoImage(self._bg_img)
                cv.create_image(0, 0, anchor="nw", image=self._photo)
            except Exception:
                pass

        card_w = max(360, min(480, int(W * 0.32)))
        if W < 980:
            card_w = min(card_w, W - 36)
        pad = 20
        wrap_w = card_w - 2 * pad
        hint_text = "💡 没看懂？随时去「个性化」→「重看新手引导」重放"
        f_title = F_BIG
        f_body = F_BASE
        f_hint = F_SM
        f_chip = (FONT, max(10, F_SM[1] - 1), "bold")
        f_btn = F_BASE
        f_btn_b = (FONT, F_BASE[1], "bold")

        def th(text, font, width):
            it = cv.create_text(-5000, -5000, text=text, font=font, width=width,
                                anchor="nw", justify="left")
            bb = cv.bbox(it)
            cv.delete(it)
            return (bb[3] - bb[1]) if bb else 0

        chip_h = _linespace(f_chip) + 10
        title_h = th(st["title"], f_title, wrap_w)
        body_h = th(st["body"], f_body, wrap_w)
        hint_h = th(hint_text, f_hint, wrap_w)
        btn_h = _linespace(f_btn) + 16
        total_h = pad + chip_h + 10 + title_h + 8 + body_h + 12 + hint_h + 14 + btn_h + pad

        hole = self._hole
        place = st.get("place", "below")
        if hole:
            x1, y1, x2, y2, _r = hole
            cx, cy = (x1 + x2) / 2.0, (y1 + y2) / 2.0
            if place == "right":
                x, y = x2 + 58, cy - total_h / 2.0
            elif place == "left":
                x, y = x1 - 58 - card_w, cy - total_h / 2.0
            elif place == "above":
                x, y = cx - card_w / 2.0, y1 - 58 - total_h
            elif place == "below-left":
                x, y = x2 - card_w, y2 + 58
            elif place == "below-right":
                x, y = x1, y2 + 58
            else:
                x, y = cx - card_w / 2.0, y2 + 58
        else:
            x, y = (W - card_w) / 2.0, (H - total_h) / 2.0
        x = max(14, min(W - card_w - 14, x))
        y = max(14, min(H - total_h - 14, y))

        # 卡片阴影 + 圆角底
        _rrect(cv, x + 2, y + 6, x + card_w + 2, y + total_h + 6, 20, "#060b16")
        _rrect(cv, x, y, x + card_w, y + total_h, 20, mix(LINE, ACCENT, 0.45))
        _rrect(cv, x + 1.5, y + 1.5, x + card_w - 1.5, y + total_h - 1.5, 18.5, CARD)

        # 步骤胶囊 + 进度圆点
        chip_txt = "🎓 新手引导 · %d / %d" % (self.idx + 1, n)
        cw = _measure(f_chip, chip_txt) + 22
        cy0 = y + pad
        _rrect(cv, x + pad, cy0, x + pad + cw, cy0 + chip_h, chip_h / 2.0, ACCENT_LT)
        cv.create_text(x + pad + cw / 2.0, cy0 + chip_h / 2.0, text=chip_txt,
                       fill=ACCENT_TXT, font=f_chip)
        dr, step_gap = 3.5, 11
        dx0 = x + card_w - pad - n * step_gap + step_gap / 2.0
        cyk = cy0 + chip_h / 2.0
        for k in range(n):
            cxk = dx0 + k * step_gap
            if k == self.idx:
                cv.create_oval(cxk - dr - 1, cyk - dr - 1, cxk + dr + 1, cyk + dr + 1,
                               fill=ACCENT, outline="")
            elif k < self.idx:
                cv.create_oval(cxk - dr + 0.5, cyk - dr + 0.5, cxk + dr - 0.5, cyk + dr - 0.5,
                               fill=mix(ACCENT, CARD, 0.45), outline="")
            else:
                cv.create_oval(cxk - dr + 0.5, cyk - dr + 0.5, cxk + dr - 0.5, cyk + dr - 0.5,
                               fill=LINE, outline="")

        # 标题 / 正文 / 底部固定提示
        yy = cy0 + chip_h + 10
        cv.create_text(x + pad, yy, text=st["title"], anchor="nw", fill=TEXT, font=f_title,
                       width=wrap_w, justify="left")
        yy += title_h + 8
        cv.create_text(x + pad, yy, text=st["body"], anchor="nw", fill=DESC, font=f_body,
                       width=wrap_w, justify="left")
        yy += body_h + 12
        cv.create_text(x + pad, yy, text=hint_text, anchor="nw", fill=MUTED, font=f_hint,
                       width=wrap_w, justify="left")

        # 底部按钮
        by = y + total_h - pad - btn_h

        def pbtn(bx, text, tag, fill, hover, fg, font, padx=18):
            bw = _measure(font, text) + 2 * padx
            cur = hover if self._hover == tag else fill
            tags = (tag, "tutbtn")
            _rrect(cv, bx, by, bx + bw, by + btn_h, btn_h / 2.0, cur, tags=tags)
            cv.create_text(bx + bw / 2.0, by + btn_h / 2.0, text=text, fill=fg, font=font, tags=tags)
            return bw

        last = (self.idx >= n - 1)
        nxt_txt = "完成 🎉" if last else "下一步 →"
        w_next = _measure(f_btn_b, nxt_txt) + 40
        bx_next = x + card_w - pad - w_next
        pbtn(bx_next, nxt_txt, "tut_next", ACCENT, ACCENT_DK, "#ffffff", f_btn_b, 20)
        if self.idx > 0:
            w_prev = _measure(f_btn, "← 上一步") + 32
            pbtn(bx_next - 8 - w_prev, "← 上一步", "tut_prev", BTN_BG, BTN_HOVER, TEXT, f_btn, 16)
        pbtn(x + pad, "跳过引导", "tut_skip", CARD, mix(CARD, MUTED, 0.12), MUTED, f_btn, 12)

        if hole:
            self._draw_arrow(cv, hole, (x, y, card_w, total_h))

    def _draw_arrow(self, cv, hole, card):
        x1, y1, x2, y2, _r = hole
        cx, cy = card[0] + card[2] / 2.0, card[1] + card[3] / 2.0
        tcx, tcy = (x1 + x2) / 2.0, (y1 + y2) / 2.0
        dx, dy = tcx - cx, tcy - cy
        if abs(dx) >= abs(dy):
            sy = max(card[1] + 30, min(card[1] + card[3] - 30, tcy))
            ey = tcy
            if dx > 0:      # 卡片在左，目标在右
                sx, ex = card[0] + card[2] + 4, x1 - 14
            else:           # 卡片在右，目标在左
                sx, ex = card[0] - 4, x2 + 14
        else:
            sx = max(card[0] + 36, min(card[0] + card[2] - 36, tcx))
            ex = tcx
            if dy > 0:      # 卡片在上，目标在下
                sy, ey = card[1] + card[3] + 4, y1 - 14
            else:           # 卡片在下，目标在上
                sy, ey = card[1] - 4, y2 + 14
        W, H = max(self.app.winfo_width(), 400), max(self.app.winfo_height(), 300)
        ex = max(16.0, min(W - 16.0, ex))
        ey = max(16.0, min(H - 16.0, ey))
        vx, vy = ex - sx, ey - sy
        dist = max((vx * vx + vy * vy) ** 0.5, 1.0)
        ux, uy = vx / dist, vy / dist
        try:
            halo = cv.create_line(sx, sy, ex, ey, fill=mix(ACCENT, "#0b1322", 0.35),
                                  width=13, capstyle="round")
        except Exception:
            halo = None
        main = cv.create_line(sx, sy, ex, ey, fill=ACCENT, width=6, capstyle="round",
                              arrow="last", arrowshape=(20, 24, 10))
        ids = [i for i in (halo, main) if i is not None]
        self._arrow = (ids, sx, sy, ex, ey, ux, uy)

    def _on_conf(self, e):
        if not self._alive:
            return
        if abs(e.width - self._last_w) < 3 and abs(e.height - self._last_h) < 3:
            return
        try:
            if self._resize_job is not None:
                self.app.after_cancel(self._resize_job)
        except Exception:
            pass
        try:
            self._resize_job = self.app.after(160, self._relayout)
        except Exception:
            pass

    def _relayout(self):
        self._resize_job = None
        if not self._alive:
            return
        self._ensure_target_visible(self.steps[self.idx])
        self._show_step()


# ---------------------------------------------------------------- 主窗口
class App(tk.Tk):
    def __init__(self):
        super().__init__()
        sc = enable_dpi()
        refresh_font_choices()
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
        self._empty_hint = None
        self._pill = {"text": "空闲", "bg": None, "fg": "#ffffff"}
        self.tut = None
        self._hero_ctrl_rect = None
        self._upd = {"busy": False, "checking": False, "info": None, "last_q": -1}

        self._style()
        self._build()
        self._icon = _make_icon(32)
        if self._icon is not None:
            try:
                self.iconphoto(True, self._icon)
            except Exception:
                pass
        self.after(80, self._pump)
        self.after(120, self._animate)

        miss = missing_deps()
        if miss:
            self.log("缺少运行库：%s" % ", ".join(miss), "err")
            self.log("点左侧「使用说明」页的「安装依赖」按钮（或双击 一键安装依赖.bat），装完重启本窗口。", "warn")
            self.after(400, lambda: messagebox.showwarning(
                "还差一步",
                "第一次用要先装依赖（playwright / pymupdf / numpy）。\n\n"
                "去左侧「使用说明」页点「安装依赖」即可，装完重新打开本窗口。\n"
                "如果装不上，检查网络或换用 一键安装依赖.bat。"))
        else:
            self.log("环境就绪。建议先点左侧「登录」扫码一次，然后读取课程列表。", "ok")
            info = data_home_info()
            if info.get("fallback"):
                self.log("提示：默认数据目录 %s 不可写，已自动改用 %s" % (info["default"], info["path"]), "warn")
            if self._tutorial_auto():
                self.after(750, self._maybe_auto_tutorial)
        # 后台静默检查更新（连不上 GitHub 就跳过；测试用 YXKT_NO_UPDATE_CHECK=1 关掉）
        if not os.environ.get("YXKT_NO_UPDATE_CHECK"):
            self.after(2200, lambda: self._start_update_check(manual=False))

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
        st.configure("TCombobox", padding=(10, 6), arrowsize=13, fieldbackground=ENTRY_BG,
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
        st.configure("Vertical.TScrollbar", background=mix(LINE, TEXT, 0.12), troughcolor=CARD,
                     bordercolor=CARD, arrowcolor=MUTED, lightcolor=mix(LINE, TEXT, 0.12),
                     darkcolor=mix(LINE, TEXT, 0.12), relief="flat")
        st.map("Vertical.TScrollbar", background=[("active", mix(LINE, TEXT, 0.25))])
        st.configure("Dark.Vertical.TScrollbar", background=mix(LOG_BG, "#ffffff", 0.16),
                     troughcolor=LOG_BG, bordercolor=LOG_BG, arrowcolor=LOG_DIM,
                     lightcolor=mix(LOG_BG, "#ffffff", 0.16), darkcolor=mix(LOG_BG, "#ffffff", 0.16),
                     relief="flat")
        st.map("Dark.Vertical.TScrollbar", background=[("active", mix(LOG_BG, "#ffffff", 0.30))])
        try:
            self.option_add("*TCombobox*Listbox.font", F_BASE)
            self.option_add("*TCombobox*Listbox.background", CARD)
            self.option_add("*TCombobox*Listbox.foreground", TEXT)
            self.option_add("*TCombobox*Listbox.selectBackground", ACCENT_LT)
            self.option_add("*TCombobox*Listbox.selectForeground", ACCENT_TXT)
        except Exception:
            pass

    # ---------- 顶栏（渐变横幅）----------
    def _hero_click(self, tag):
        for b in self._hero_btns:
            if b["tag"] == tag:
                if b.get("enabled", True) and b.get("cmd"):
                    b["cmd"]()
                return

    def _hero_hover_to(self, tag):
        if self._hero_hover == tag:
            return
        self._hero_hover = tag
        try:
            self.hero.configure(cursor="hand2" if tag else "")
        except Exception:
            pass
        self._draw_hero()

    def _set_pill(self, text=None, bg=None, fg=None):
        if text is not None:
            self._pill["text"] = text
        self._pill["bg"] = bg
        self._pill["fg"] = fg or "#ffffff"
        self._draw_hero()

    def _draw_hero(self):
        cv = self.hero
        try:
            cv.delete("all")
        except Exception:
            return
        w = max(cv.winfo_width(), 10)
        h = max(cv.winfo_height(), HERO_H)

        # 横向渐变
        n = max(24, w // 24)
        for i in range(n):
            c = mix(HERO1, HERO2, i / float(n - 1))
            cv.create_rectangle(int(i * w / n), 0, int((i + 1) * w / n) + 1, h, fill=c, outline=c)

        # 柔光气泡
        cv.create_oval(w - 120, -80, w + 100, 140, fill=mix(HERO2, "#ffffff", 0.10), outline="")
        cv.create_oval(w - 310, 46, w - 180, 176, fill=mix(HERO1, "#ffffff", 0.07), outline="")
        cv.create_oval(int(w * 0.52), -110, int(w * 0.52) + 200, 90,
                       fill=mix(HERO2, "#ffffff", 0.06), outline="")

        # Logo 白底圆角块 + 云朵雨滴
        ls = 58
        lx = 22
        ly = (h - ls) // 2
        _rrect(cv, lx, ly + 3, lx + ls, ly + ls + 3, 16, mix(HERO1, "#000000", 0.16))
        _rrect(cv, lx, ly, lx + ls, ly + ls, 16, "#ffffff")
        cx, cy = lx + ls / 2.0, ly + ls / 2.0
        cloud = ACCENT
        cv.create_oval(cx - 17, cy - 10, cx - 1, cy + 6, fill=cloud, outline="")
        cv.create_oval(cx - 7, cy - 17, cx + 11, cy + 1, fill=cloud, outline="")
        cv.create_oval(cx + 3, cy - 9, cx + 18, cy + 6, fill=cloud, outline="")
        _rrect(cv, cx - 13, cy - 2, cx + 15, cy + 8, 5, cloud)
        for rx in (-9, 0, 9):
            cv.create_line(cx + rx, cy + 13, cx + rx - 2, cy + 19, fill=ACCENT2, width=3,
                           capstyle="round")

        # 标题 + 副标题 + 版本胶囊（按字体行高动态排，字号放大也不会挤）
        tx = lx + ls + 16
        tlh = _linespace(F_TITLE)
        slh = _linespace(F_SM)
        gap = max(4, int(tlh * 0.08))
        top = h / 2.0 - (tlh + gap + slh) / 2.0
        ty = top + tlh / 2.0
        sy = top + tlh + gap + slh / 2.0
        cv.create_text(tx, ty, text="雨课堂课件下载器", anchor="w", fill="#ffffff", font=F_TITLE)
        cv.create_text(tx, sy, text="把每节课的 PPT 原样收进文件夹 · 一次导出整门课",
                       anchor="w", fill=HERO_MUTED, font=F_SM)
        tw = _measure(F_TITLE, "雨课堂课件下载器")
        vf = (FONT, max(10, F_SM[1] - 2), "bold")
        vtxt = "v%s" % VERSION
        vw = _measure(vf, vtxt) + 16
        vx = tx + tw + 14
        vy = ty
        _rrect(cv, vx, vy - 11, vx + vw, vy + 11, 11, mix(HERO2, "#ffffff", 0.24))
        cv.create_text(vx + vw / 2.0, vy, text=vtxt, fill="#ffffff", font=vf)

        # 右侧：状态胶囊 + 四个小按钮（从右往左排）
        right = w - 18
        pf = (FONT, max(10, F_BASE[1] - 2), "bold")
        ptext = self._pill["text"]
        pw = _measure(pf, ptext) + 42
        ph = 30
        px1 = right - pw
        pfill = self._pill["bg"] or mix(HERO1, "#000000", 0.18)
        _rrect(cv, px1, h / 2.0 - ph / 2.0, px1 + pw, h / 2.0 + ph / 2.0, ph / 2.0, pfill)
        dot_c = self._pill.get("dot") or ("#a7f3d0" if not self._pill["bg"] else "#ffffff")
        cv.create_oval(px1 + 13, h / 2.0 - 4, px1 + 21, h / 2.0 + 4, fill=dot_c, outline="")
        cv.create_text(px1 + 27, h / 2.0, text=ptext, anchor="w",
                       fill=self._pill["fg"] or "#ffffff", font=pf)
        pill_right = px1 + pw
        right = px1 - 10

        bf = (FONT, max(10, F_BASE[1] - 2), "bold")
        ctrl_left = px1 - 10
        for b in reversed(self._hero_btns):
            bw = _measure(bf, b["text"]) + 26
            bx1 = right - bw
            by1 = h / 2.0 - 15
            enabled = b.get("enabled", True)
            hovered = (self._hero_hover == b["tag"]) and enabled
            if enabled:
                fill = mix(HERO2, "#ffffff", 0.34 if hovered else 0.16)
                fg = "#ffffff"
            else:
                fill = mix(HERO2, "#ffffff", 0.08)
                fg = mix(HERO2, "#ffffff", 0.55)
            tags = (b["tag"], "hbtn")
            _rrect(cv, bx1, by1, bx1 + bw, by1 + 30, 15, fill, tags=tags)
            cv.create_text(bx1 + bw / 2.0, h / 2.0, text=b["text"], fill=fg, font=bf, tags=tags)
            ctrl_left = bx1
            right = bx1 - 6
        # 给新手引导用：右上角「侧栏/日志/A−/A+/状态」这一整块的范围（相对 hero 画布）
        self._hero_ctrl_rect = (ctrl_left - 8, h / 2.0 - 23, pill_right + 8, h / 2.0 + 23)

    # ---------- 搭界面 ----------
    def _build(self):
        self.actions = []
        self._swatches = []
        self._swatch_labels = []
        self._hero_hover = None
        self._empty_hint = None
        self._hero_btns = [
            {"tag": "hb_side", "text": "侧栏", "cmd": self.toggle_side, "enabled": True},
            {"tag": "hb_log", "text": "日志", "cmd": self.toggle_log, "enabled": True},
            {"tag": "hb_zo", "text": "A−", "cmd": lambda: self.zoom(-1), "enabled": True},
            {"tag": "hb_zi", "text": "A+", "cmd": lambda: self.zoom(1), "enabled": True},
        ]
        if not hasattr(self, "_pill") or not isinstance(self._pill, dict):
            self._pill = {"text": "空闲", "bg": None, "fg": "#ffffff"}

        # 顶栏：渐变横幅
        self.hero = tk.Canvas(self, height=HERO_H, bg=BG, highlightthickness=0, bd=0)
        self.hero.pack(fill="x", side="top")
        self.hero.bind("<Configure>", lambda e: self._draw_hero())
        for b in self._hero_btns:
            tag = b["tag"]
            self.hero.tag_bind(tag, "<Button-1>", lambda e, t=tag: self._hero_click(t))
            self.hero.tag_bind(tag, "<Enter>", lambda e, t=tag: self._hero_hover_to(t))
            self.hero.tag_bind(tag, "<Leave>", lambda e, t=tag: self._hero_hover_to(None))

        # 底部状态栏
        bar = tk.Frame(self, bg=BG, height=34)
        bar.pack(fill="x", side="bottom")
        bar.pack_propagate(False)
        self._status_dot = tk.Canvas(bar, width=10, height=10, bg=BG, highlightthickness=0, bd=0)
        self._status_dot.pack(side="left", padx=(20, 6))
        self._dot_id = self._status_dot.create_oval(1, 1, 9, 9, fill=OK_C, outline="")
        self.status = tk.Label(bar, text="准备就绪", bg=BG, fg=MUTED, font=F_SM)
        self.status.pack(side="left")
        tk.Label(bar, text="只导出自己有权查看的课程内容 · 请勿传播他人课程材料",
                 bg=BG, fg=FOOTER, font=F_TINY).pack(side="right", padx=20)

        # 主分栏：上（侧栏 + 页面）/ 下（实时日志）
        self.root_paned = tk.PanedWindow(
            self, orient="vertical", bg=BG, sashwidth=8, sashrelief="flat",
            sashpad=0, bd=0, opaqueresize=True, sashcursor="sb_v_double_arrow")
        self.root_paned.pack(fill="both", expand=True)
        self.top_paned = tk.PanedWindow(
            self.root_paned, orient="horizontal", bg=BG, sashwidth=8, sashrelief="flat",
            sashpad=0, bd=0, opaqueresize=True, sashcursor="sb_h_double_arrow")

        # 侧栏：六步导航 + 全部日志
        self.side = tk.Frame(self.top_paned, bg=BG)
        self.nav_card = Card(self.side, bg=BG, fill=CARD, radius=18, pad=10, shadow=3)
        self.nav_card.pack(fill="x", padx=(10, 6), pady=(8, 4))
        self.nav_list = NavList(self.nav_card.body, items=NAV_ITEMS, on_pick=self.show)
        self.nav_list.pack(fill="x")

        self.all_card = Card(self.side, bg=BG, fill=LOG_BG, radius=16, pad=12, shadow=3,
                             stretch=True, height=120)
        self.all_card.pack(fill="both", expand=True, padx=(10, 6), pady=(4, 8))
        ab = self.all_card.body
        lh = tk.Frame(ab, bg=LOG_BG)
        lh.pack(fill="x", pady=(0, 4))
        _traffic_dots(lh, LOG_BG)
        tk.Label(lh, text="全部日志", bg=LOG_BG, fg="#e8eefb",
                 font=(FONT, F_SM[1], "bold")).pack(side="left", padx=(8, 0))
        self._link_btn(lh, "复制", self.copy_all_log, dark=True).pack(side="right")
        self._link_btn(lh, "清空", self.clear_log, dark=True).pack(side="right", padx=(0, 4))
        wrap = tk.Frame(ab, bg=LOG_BG)
        wrap.pack(fill="both", expand=True)
        self.txt_all = self._make_log(wrap, height=6)
        self._scroll_all = ttk.Scrollbar(wrap, orient="vertical", command=self.txt_all.yview,
                                         style="Dark.Vertical.TScrollbar")
        self.txt_all.configure(yscrollcommand=self._scroll_all.set)
        self._scroll_all.pack(side="right", fill="y")
        self.txt_all.pack(side="left", fill="both", expand=True)

        # 中间：六个操作页（每页可滚动）
        self.area = tk.Frame(self.top_paned, bg=BG)
        self.pages = []
        for build in (self._p_login, self._p_courses, self._p_export, self._p_fix,
                      self._p_personal, self._p_help):
            page = ScrollPage(self.area, bg=BG)
            page.place(x=0, y=0, relwidth=1, relheight=1)
            build(page.inner)
            self.pages.append(page)

        # 底部：实时日志
        self.bottom = tk.Frame(self.root_paned, bg=BG)
        self.log_card = Card(self.bottom, bg=BG, fill=LOG_BG, radius=16, pad=12, shadow=3,
                             stretch=True, height=150)
        self.log_card.pack(fill="both", expand=True, padx=12, pady=(2, 8))
        bb = self.log_card.body
        bh = tk.Frame(bb, bg=LOG_BG)
        bh.pack(fill="x", pady=(0, 4))
        _traffic_dots(bh, LOG_BG)
        tk.Label(bh, text="实时日志", bg=LOG_BG, fg="#e8eefb",
                 font=(FONT, F_SM[1], "bold")).pack(side="left", padx=(8, 0))
        tk.Label(bh, text="自动滚到最新 · 回看历史用左侧「全部日志」", bg=LOG_BG, fg=LOG_DIM,
                 font=(FONT, max(9, F_SM[1] - 1))).pack(side="left", padx=(10, 0))
        self._link_btn(bh, "清空", self.clear_log, dark=True).pack(side="right")
        wrap2 = tk.Frame(bb, bg=LOG_BG)
        wrap2.pack(fill="both", expand=True)
        self.txt = self._make_log(wrap2, height=5)
        sb2 = ttk.Scrollbar(wrap2, orient="vertical", command=self.txt.yview,
                            style="Dark.Vertical.TScrollbar")
        self.txt.configure(yscrollcommand=sb2.set)
        sb2.pack(side="right", fill="y")
        self.txt.pack(side="left", fill="both", expand=True)

        # 填进分栏
        self.root_paned.add(self.top_paned, minsize=320, stretch="always")
        self.root_paned.add(self.bottom, minsize=96, height=182, stretch="never")
        self.top_paned.add(self.side, minsize=180, width=272, stretch="never")
        self.top_paned.add(self.area, minsize=460, stretch="always")

        self.show(self.step, animate=False)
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
                self.root_paned.configure(bg=mix(BG, ACCENT, 0.5) if v_on else BG)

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
                self.top_paned.configure(bg=mix(BG, ACCENT, 0.5) if h_on else BG)
        except Exception:
            pass

    def _animate(self):
        """状态胶囊的呼吸动画（运行中才动）+ 分隔条靠近高亮。"""
        try:
            if self.busy:
                self._pulse = (self._pulse + 1) % 20
                k = abs(10 - self._pulse) / 10.0
                self._set_pill("运行中", mix(WARN_C, "#ffffff", k * 0.45), "#ffffff")
            elif self._pill["text"] != "空闲":
                self._set_pill("空闲", None, "#ffffff")
        except Exception:
            pass
        self._sash_hover()
        self.after(110, self._animate)

    def _make_log(self, parent, height):
        t = tk.Text(parent, height=height, bg=LOG_BG, fg=LOG_FG, insertbackground=LOG_FG,
                    font=F_MONO, bd=0, wrap="none", padx=8, pady=4, highlightthickness=0,
                    selectbackground=mix(ACCENT, LOG_BG, 0.5), selectforeground="#ffffff")
        t.tag_config("info", foreground=LOG_FG)
        t.tag_config("ok", foreground="#6ee7a8")
        t.tag_config("warn", foreground="#ffd166")
        t.tag_config("err", foreground="#ff9090")
        t.tag_config("cmd", foreground="#93c5fd")
        t.configure(state="disabled")
        return t

    def _link_btn(self, parent, text, cmd, dark=False):
        if dark:
            return PillButton(parent, text=text, command=cmd, kind="ghost", bg=LOG_BG,
                              fg="#cbd5e1", font=(FONT, min(11, max(9, F_SM[1] - 1))), padx=8, pady=2)
        return PillButton(parent, text=text, command=cmd, kind="ghost", bg=parent.cget("bg"),
                          fg=MUTED, font=F_SM, padx=8, pady=3)

    def toggle_side(self):
        try:
            if self.side_on:
                self.top_paned.forget(self.side)
            else:
                self.top_paned.add(self.side, minsize=180, width=272, stretch="never", before=self.area)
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
                self.root_paned.add(self.bottom, minsize=96, height=182, stretch="never")
            self.log_on = not self.log_on
            self.cfg["log"] = self.log_on
            save_cfg(self.cfg)
        except Exception:
            pass

    def zoom(self, delta):
        """改正文字号并立即重建界面。"""
        if getattr(self, "tut", None) is not None:
            return
        if getattr(self, "_upd", {}).get("busy"):
            return
        size = int(self.cfg.get("size") or DEFAULT_CFG["size"]) + delta
        size = max(SIZE_MIN, min(SIZE_MAX, size))
        if size == int(self.cfg.get("size") or DEFAULT_CFG["size"]):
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
    def _page_head(self, parent, icon, title, desc, tint=None):
        """页面顶部的彩色横幅：白圆图标 + 标题 + 一句说明 + 右侧淡色水印图标。"""
        pastel = tint or INFO_BG
        card = Card(parent, bg=BG, fill=pastel, radius=20, pad=18, shadow=3)
        card.pack(fill="x", padx=14, pady=(10, 4))
        b = card.body
        row = tk.Frame(b, bg=pastel)
        row.pack(fill="x")
        badge = tk.Canvas(row, width=60, height=60, bg=pastel, highlightthickness=0, bd=0)
        badge.pack(side="left", padx=(0, 14))
        badge.create_oval(2, 2, 58, 58, fill="#ffffff", outline="")
        badge.create_text(30, 30, text=icon, font=(FONT, 19), fill=ACCENT)
        txt = tk.Frame(row, bg=pastel)
        txt.pack(side="left", fill="x", expand=True)
        tk.Label(txt, text=title, bg=pastel, fg=ACCENT_TXT, font=F_BANNER).pack(anchor="w")
        d = tk.Label(txt, text=desc, bg=pastel, fg=DESC, font=F_BASE, justify="left")
        d.pack(anchor="w", pady=(3, 0))
        card.auto_wrap(d, reserve=170)
        tk.Label(row, text=icon, bg=pastel, fg=mix(ACCENT, pastel, 0.62),
                 font=(FONT, 30)).pack(side="right", padx=(10, 4))
        return card

    def _card(self, parent, fill=None, pad=18, radius=18, pady=(6, 6), padx=14, **kw):
        c = Card(parent, bg=BG, fill=fill or CARD, radius=radius, pad=pad, shadow=3, **kw)
        c.pack(fill="x", padx=padx, pady=pady)
        return c

    def _ctitle(self, card, icon, text, color=None, pady=(0, 6)):
        b = card.body
        bgc = b.cget("bg")
        r = tk.Frame(b, bg=bgc)
        r.pack(fill="x", anchor="w", pady=pady)
        tk.Label(r, text=icon, bg=bgc, fg=color or ACCENT, font=(FONT, F_BASE[1] + 1)).pack(side="left")
        tk.Label(r, text=text, bg=bgc, fg=TEXT, font=F_CARD).pack(side="left", padx=(6, 0))
        return r

    def _bullets(self, card, lines, bg, dot_color=None):
        for line in lines:
            r = tk.Frame(card.body, bg=bg)
            r.pack(fill="x", anchor="w", pady=2)
            tk.Label(r, text="•", bg=bg, fg=dot_color or ACCENT,
                     font=(FONT, F_BASE[1], "bold")).pack(side="left", anchor="n")
            lb = tk.Label(r, text=line, bg=bg, fg=DESC, font=F_SM, justify="left")
            lb.pack(side="left", anchor="w", padx=(6, 0))
            card.auto_wrap(lb, reserve=28)

    def _btn(self, parent, text, command, kind="secondary", icon="", pad=(0, 8),
             small=False, **kw):
        bgc = parent.cget("bg")
        font = F_SM if small else F_BASE
        padx, pady = (12, 6) if small else (17, 8)
        b = PillButton(parent, text=text, command=command, kind=kind, icon=icon, bg=bgc,
                       font=font, padx=padx, pady=pady, **kw)
        b.pack(side="left", padx=pad, pady=(0, 4))
        self.actions.append(b)
        return b

    def _form_row(self, parent, label, pady=(0, 10)):
        bgc = parent.cget("bg")
        r = tk.Frame(parent, bg=bgc)
        r.pack(fill="x", pady=pady)
        tk.Label(r, text=label, bg=bgc, fg=TEXT, font=F_CARD, width=9,
                 anchor="w").pack(side="left")
        return r

    def _hide_empty(self):
        try:
            if self._empty_hint is not None:
                self._empty_hint.place_forget()
        except Exception:
            pass

    def _show_empty(self):
        try:
            if self._empty_hint is not None:
                self._empty_hint.place(relx=0.5, rely=0.5, anchor="center")
        except Exception:
            pass

    # ---------- 页 1：登录 ----------
    def _p_login(self, f):
        self._page_head(f, "🔑", "第 1 步·扫码登录",
                        "第一次用，微信扫一次码就好；登录状态会留在本机，以后打开直接下一步。")
        c = self._card(f)
        self._ctitle(c, "☁", "为什么要开浏览器？")
        d = tk.Label(c.body, text="雨课堂没有「下载 PPT 原文件」的入口，课件只能从「打印课件」整页导出。"
                                  "所以这里会开一个浏览器，替你在课程里点按钮、等图片加载完，再存成 PDF"
                                  "——版式和你手动「打印 → 另存为 PDF」一模一样。",
                     bg=CARD, fg=DESC, font=F_BASE, justify="left")
        d.pack(anchor="w", pady=(0, 12))
        c.auto_wrap(d)
        row = tk.Frame(c.body, bg=CARD)
        row.pack(fill="x")
        self._btn(row, "打开登录窗口（扫码）", self.do_login, kind="primary", icon="🔑")
        self.login_state = Chip(row, text="尚未登录", bg=CARD, fill=CHIP_BG, fg=MUTED, dot=FOOTER,
                                font=(FONT, F_SM[1], "bold"))
        self.login_state.pack(side="left", padx=(10, 0))
        tk.Label(c.body, text="登录状态保存在  %s" % profile_dir(), bg=CARD, fg=FOOTER,
                 font=F_TINY).pack(anchor="w", pady=(10, 0))

        t = self._card(f, fill=TIP_BG)
        self._ctitle(t, "💡", "小提示", color=TIP_FG)
        self._bullets(t, [
            "浏览器窗口弹出后如果没跳到最前面，去任务栏点一下 Edge 图标。",
            "扫完码等页面进到「我听的课」就说明登录成功，窗口会自动关掉。",
            "已经登录过的话，直接去第 2 步就行。",
        ], TIP_BG, dot_color=TIP_FG)

        e = self._card(f)
        self._ctitle(e, "🧩", "环境自检")
        for text, ok in env_report():
            r = tk.Frame(e.body, bg=CARD)
            r.pack(fill="x", pady=2)
            dot = tk.Canvas(r, width=18, height=18, bg=CARD, highlightthickness=0, bd=0)
            dot.pack(side="left")
            dot.create_oval(1, 1, 17, 17, fill=OK_C if ok else ERR_C, outline="")
            dot.create_text(9, 9, text="✓" if ok else "!", fill="#ffffff", font=(FONT, 8, "bold"))
            tk.Label(r, text=text, bg=CARD, fg=TEXT if ok else ERR_C,
                     font=F_BASE).pack(side="left", padx=(8, 0))

    # ---------- 页 2：课程 ----------
    def _p_courses(self, f):
        self._page_head(f, "📚", "第 2 步·选择课程",
                        "点「读取课程列表」，把你账号里「我听的课」全部拉出来，点一行选中就行。")
        c = self._card(f)
        b = c.body
        r = tk.Frame(b, bg=CARD)
        r.pack(fill="x")
        tk.Label(r, text="站点", bg=CARD, fg=TEXT, font=F_CARD).pack(side="left", padx=(0, 10))
        self.cmb_site = ttk.Combobox(r, state="readonly", width=36, font=F_BASE,
                                     values=[a for a, _b in SITE_PAIRS])
        self.cmb_site.current(0)
        self.cmb_site.pack(side="left")
        self.cmb_site.bind("<<ComboboxSelected>>",
                           lambda e: self.log("站点切到「%s」，点「读取课程列表」重新读一次。"
                                              % self.cmb_site.get().split("（")[0], "warn"))
        tk.Label(b, text="列表是空的？把「站点」换成另一个再读一次——有的课挂在主站，不在长江站。",
                 bg=CARD, fg=FOOTER, font=F_TINY).pack(anchor="w", pady=(8, 12))
        row = tk.Frame(b, bg=CARD)
        row.pack(fill="x")
        self._btn(row, "读取课程列表", self.do_courses, kind="primary", icon="📚")
        self.course_hint = tk.Label(row, text="还没读取", bg=CARD, fg=MUTED, font=F_SM)
        self.course_hint.pack(side="left", padx=(10, 0))

        lc = self._card(f, pady=(0, 8))
        lb = lc.body
        hd = tk.Frame(lb, bg=CARD)
        hd.pack(fill="x", pady=(0, 8))
        tk.Label(hd, text="📖", bg=CARD, fg=ACCENT, font=(FONT, F_BASE[1] + 1)).pack(side="left")
        tk.Label(hd, text="课程列表", bg=CARD, fg=TEXT, font=F_CARD).pack(side="left", padx=(6, 0))

        wrap = tk.Frame(lb, bg=ENTRY_BG, highlightthickness=0)
        wrap.pack(fill="both", expand=True)
        self.lst = tk.Listbox(wrap, font=(FONT, F_BASE[1]), bd=0, bg=ENTRY_BG, fg=TEXT,
                              selectbackground=ACCENT_LT, selectforeground=ACCENT_TXT,
                              highlightthickness=0, activestyle="none", exportselection=False,
                              height=8)
        sb = ttk.Scrollbar(wrap, orient="vertical", command=self.lst.yview)
        self.lst.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.lst.pack(side="left", fill="both", expand=True, padx=8, pady=8)
        self.lst.bind("<<ListboxSelect>>", self._on_pick)
        self._empty_hint = tk.Label(wrap, text="📭  还没有课程\n点上面的「读取课程列表」试试",
                                    bg=ENTRY_BG, fg=FOOTER, font=F_BASE, justify="center")
        if not self.courses:
            self._empty_hint.place(relx=0.5, rely=0.5, anchor="center")

        self.picked = tk.Label(lb, text="还没选课 · 点上面列表里的一行", bg=CARD, fg=MUTED,
                               font=(FONT, F_BASE[1], "bold"))
        self.picked.pack(anchor="w", pady=(10, 0))

    # ---------- 页 3：导出 ----------
    def _p_export(self, f):
        self._page_head(f, "📦", "第 3 步·导出课件",
                        "确认一下保存位置，点「开始导出」就可以去喝口水了。中途能中断，已经导出的文件会保留。")
        c = self._card(f)
        b = c.body
        r1 = self._form_row(b, "课程")
        self.lb_course = tk.Label(r1, text="（回第 2 步选一门课）", bg=CARD, fg=MUTED,
                                  font=(FONT, F_BASE[1], "bold"))
        self.lb_course.pack(side="left")

        r2 = self._form_row(b, "保存到")
        box = RoundEntry(r2, bg=CARD)
        box.pack(side="left", fill="x", expand=True)
        self.ent_out = box.entry
        self.ent_out.bind("<Key>", lambda e: setattr(self, "out_touched", True))
        self._btn(r2, "浏览…", self.pick_out, kind="soft", icon="📁", pad=(8, 0), small=True)

        r3 = self._form_row(b, "只要标题含", pady=(0, 4))
        box2 = RoundEntry(r3, bg=CARD)
        box2.pack(side="left", fill="x", expand=True)
        self.ent_only = box2.entry
        tk.Label(r3, text="留空 = 全部课时", bg=CARD, fg=FOOTER, font=F_TINY).pack(side="left", padx=(8, 0))

        row = tk.Frame(b, bg=CARD)
        row.pack(fill="x", pady=(10, 0))
        self.btn_go = self._btn(row, "开始导出", self.do_export, kind="primary", icon="🚀")
        self._btn(row, "中断", self.do_stop, kind="danger", icon="■")
        self._btn(row, "打开输出文件夹", self.open_out, kind="ghost", icon="📂", fg=ACCENT_TXT)

        pc = self._card(f, pady=(0, 8))
        pb = pc.body
        self.pbar = RoundBar(pb, height=26, bg=CARD)
        self.pbar.pack(fill="x")
        pr = tk.Frame(pb, bg=CARD)
        pr.pack(fill="x", pady=(8, 0))
        self.lb_prog = tk.Label(pr, text="还没开始 · 等你点「开始导出」", bg=CARD, fg=MUTED, font=F_SM)
        self.lb_prog.pack(side="left")
        self.lb_stat = tk.Label(pr, text="", bg=CARD, fg=OK_C, font=(FONT, F_BASE[1], "bold"))
        self.lb_stat.pack(side="right")
        tk.Label(pb, text="导出时别关弹出的浏览器窗口；关掉只会中断当前这一节，已导出的文件不受影响。",
                 bg=CARD, fg=FOOTER, font=F_TINY).pack(anchor="w", pady=(8, 0))

    # ---------- 页 4：体检修补 ----------
    def _p_fix(self, f):
        self._page_head(f, "🩹", "第 4 步·体检修补（可选）",
                        "偶尔有几页图片没加载出来会变成白页，这里能扫出来，还能用同门课其他课时的同一页补上。")
        c = self._card(f)
        b = c.body
        r = self._form_row(b, "课件目录", pady=(0, 10))
        box = RoundEntry(r, bg=CARD)
        box.pack(side="left", fill="x", expand=True)
        self.ent_dir = box.entry
        self._btn(r, "浏览…", lambda: self.pick_dir(self.ent_dir), kind="soft", icon="📁",
                  pad=(8, 0), small=True)

        row = tk.Frame(b, bg=CARD)
        row.pack(fill="x", pady=(8, 0))
        self._btn(row, "检查空白页", self.do_check, kind="primary", icon="🔍")
        self._btn(row, "检查并出预览图", lambda: self.do_check(grid=True), icon="🖼")
        self._btn(row, "试运行补页", lambda: self.do_fix(apply=False), icon="🧪")
        self._btn(row, "真的补页", lambda: self.do_fix(apply=True), icon="🩹")

        row1b = tk.Frame(b, bg=CARD)
        row1b.pack(fill="x", pady=(2, 0))
        self._btn(row1b, "核对是否导全", self.do_verify, icon="📋")
        tk.Label(row1b, text="对照平台课时列表查有没有漏（要联网，用已登录的账号）",
                 bg=CARD, fg=FOOTER, font=F_TINY).pack(side="left", padx=(6, 0))

        t = self._card(f, fill=INFO_BG, pady=(0, 8))
        self._ctitle(t, "🧾", "小说明", color=ACCENT_TXT)
        self._bullets(t, [
            "「试运行补页」只列清单、不写文件；「真的补页」写到目录下的 _fixed 子文件夹，不动原件。",
            "补页只认同一个讲义的其他课时：跨课程硬拼会把别的章节贴进来，宁可不补。",
            "报告写在目录里：02_空白页自检.txt / 00_课件清单.txt / 01_课时完整核对.txt。",
        ], INFO_BG, dot_color=ACCENT)

    # ---------- 页 5：个性化 ----------
    def _p_personal(self, f):
        self._page_head(f, "🎨", "个性化",
                        "挑一个顺眼的主题色、字体和字号，点「应用」立刻生效；没看懂新手引导？点底部「重看新手引导」随时再放一次。")
        c = self._card(f)
        self._ctitle(c, "🎨", "主题色", pady=(0, 10))
        sw = tk.Frame(c.body, bg=CARD)
        sw.pack(anchor="w")
        for idx, (key, th) in enumerate(THEMES.items()):
            cell = tk.Frame(sw, bg=CARD)
            cell.grid(row=idx // 3, column=idx % 3, padx=(0, 18), pady=(0, 10), sticky="w")
            cv = tk.Canvas(cell, width=132, height=84, bg=CARD, highlightthickness=0, cursor="hand2")
            cv.pack()
            lb = tk.Label(cell, text=th["name"], bg=CARD, fg=MUTED, font=F_SM, cursor="hand2")
            lb.pack(anchor="w", pady=(4, 0))
            cv.bind("<Button-1>", lambda e, k=key: self._pick_theme(k))
            lb.bind("<Button-1>", lambda e, k=key: self._pick_theme(k))
            self._swatches.append((key, cv))
            self._swatch_labels.append((key, lb))

        c2 = self._card(f)
        self._ctitle(c2, "🔤", "字体与字号", pady=(0, 10))
        row = tk.Frame(c2.body, bg=CARD)
        row.pack(fill="x")
        tk.Label(row, text="界面字体", bg=CARD, fg=TEXT, font=F_BASE).pack(side="left")
        self._v_font = tk.StringVar(value=self._pending.get("font") or FONT_CHOICES[0])
        cmb_font = ttk.Combobox(row, state="readonly", width=18, font=F_BASE,
                                textvariable=self._v_font, values=FONT_CHOICES)
        cmb_font.pack(side="left", padx=(8, 22))
        cmb_font.bind("<<ComboboxSelected>>", lambda e: self._on_personal_change())
        tk.Label(row, text="正文字号", bg=CARD, fg=TEXT, font=F_BASE).pack(side="left")
        self._v_size = tk.StringVar(value=str(self._pending.get("size", DEFAULT_CFG["size"])))
        cmb_size = ttk.Combobox(row, state="readonly", width=4, font=F_BASE,
                                textvariable=self._v_size,
                                values=[str(x) for x in range(SIZE_MIN, SIZE_MAX + 1)])
        cmb_size.pack(side="left", padx=(8, 22))
        cmb_size.bind("<<ComboboxSelected>>", lambda e: self._on_personal_change())
        tk.Label(row, text="日志字号", bg=CARD, fg=TEXT, font=F_BASE).pack(side="left")
        self._v_mono = tk.StringVar(value=str(self._pending.get("mono", DEFAULT_CFG["mono"])))
        cmb_mono = ttk.Combobox(row, state="readonly", width=3, font=F_BASE,
                                textvariable=self._v_mono, values=["10", "11", "12", "13", "14"])
        cmb_mono.pack(side="left", padx=(8, 0))
        cmb_mono.bind("<<ComboboxSelected>>", lambda e: self._on_personal_change())

        tk.Label(f, text="实时预览（按当前选择显示，还没保存）", bg=BG, fg=MUTED,
                 font=(FONT, F_SM[1], "bold")).pack(anchor="w", padx=22, pady=(4, 2))
        self._prev = Card(f, bg=BG, fill=CARD, radius=18, pad=16, shadow=3)
        self._prev.pack(fill="x", padx=14, pady=(0, 4))

        row2 = tk.Frame(f, bg=BG)
        row2.pack(fill="x", padx=14, pady=(6, 6))
        self._btn(row2, "应用设置", self.do_apply_cfg, kind="primary", icon="✨")
        self._btn(row2, "恢复默认", self.do_reset_cfg, kind="secondary", icon="↩")
        self.btn_tut = self._btn(row2, "重看新手引导", self.start_tutorial, kind="soft", icon="🧭")
        tk.Label(row2, text="配置文件：%s" % CONFIG_PATH, bg=BG, fg=FOOTER,
                 font=F_TINY).pack(side="left", padx=8)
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
            th = compute_colors(key)
            sel = (key == self._pending.get("theme"))
            w, h = 132, 84
            # 外框：选中用主题强调色描边
            _rrect(cv, 1, 1, w - 1, h - 1, 16, th["accent"] if sel else th["line"])
            inset = 3 if sel else 2
            _rrect(cv, inset, inset, w - inset, h - inset, 14, th["bg"])
            # 迷你渐变横幅
            _rrect(cv, 8, 8, w - 8, 30, 9, th["hero1"])
            cv.create_oval(w - 34, 12, w - 12, 34, fill=mix(th["hero2"], "#ffffff", 0.22), outline="")
            cv.create_oval(w - 50, 8, w - 26, 32, fill=th["hero2"], outline="")
            cv.create_oval(14, 14, 22, 22, fill="#ffffff", outline="")
            # 迷你侧栏卡
            _rrect(cv, 8, 36, 40, h - 8, 6, th["card"])
            _rrect(cv, 12, 41, 36, 45, 2, th["accent"])
            _rrect(cv, 12, 49, 32, 52, 1.5, th["line"])
            _rrect(cv, 12, 56, 34, 59, 1.5, th["line"])
            # 迷你主内容卡
            _rrect(cv, 46, 36, w - 8, h - 8, 6, th["card"])
            _rrect(cv, 52, 42, 88, 47, 2.5, th["text"])
            _rrect(cv, 52, 51, w - 16, 54, 1.5, th["muted"])
            _rrect(cv, 52, 59, 80, 68, 4.5, th["accent"])
            _rrect(cv, 84, 59, 106, 68, 4.5, th["btn"])
            if sel:
                cv.create_oval(w - 26, 4, w - 6, 24, fill=th["accent"], outline=th["card"], width=2)
                cv.create_text(w - 16, 13, text="✓", fill="#ffffff", font=(FONT, 8, "bold"))
        for key, lb in self._swatch_labels:
            sel = (key == self._pending.get("theme"))
            lb.configure(fg=ACCENT_TXT if sel else MUTED,
                         font=(FONT, F_SM[1], "bold" if sel else "normal"))

    def _update_preview(self):
        try:
            card = self._prev
        except Exception:
            return
        cc = compute_colors(self._pending.get("theme", "blue"))
        fam = self._pending.get("font") or DEFAULT_FONT
        try:
            sz = int(self._pending.get("size") or DEFAULT_CFG["size"])
        except Exception:
            sz = DEFAULT_CFG["size"]
        dfam = DISPLAY_FONT if fam == DEFAULT_FONT else fam
        dw = "bold" if dfam == fam else "normal"
        card.fill = cc["card"]
        card.body.configure(bg=cc["card"])
        card._wrap = []
        for w in card.body.winfo_children():
            w.destroy()
        b = card.body
        ban = tk.Frame(b, bg=cc["accent_lt"])
        ban.pack(fill="x")
        inner = tk.Frame(ban, bg=cc["accent_lt"])
        inner.pack(fill="x", padx=14, pady=10)
        tk.Label(inner, text="第 3 步·导出课件", bg=cc["accent_lt"], fg=cc["accent_txt"],
                 font=(dfam, sz + 5, dw)).pack(anchor="w")
        tk.Label(inner, text="按课时逐个导出：点「打印课件」→ 等图片加载完 → 生成 PDF。",
                 bg=cc["accent_lt"], fg=cc["desc"], font=(fam, sz)).pack(anchor="w", pady=(2, 0))
        r = tk.Frame(b, bg=cc["card"])
        r.pack(anchor="w", pady=(10, 0))
        tk.Label(r, text="  开始导出  ", bg=cc["accent"], fg="#ffffff",
                 font=(fam, sz, "bold"), padx=10, pady=5).pack(side="left")
        tk.Label(r, text="  试运行补页  ", bg=cc["btn"], fg=cc["text"],
                 font=(fam, sz), padx=10, pady=5).pack(side="left", padx=(8, 0))
        tk.Label(r, text="  次要说明文字", bg=cc["card"], fg=cc["muted"],
                 font=(fam, sz - 1)).pack(side="left", padx=(10, 0))
        card.redraw()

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
        cfg["font"] = DEFAULT_FONT
        cfg["mono_font"] = DEFAULT_MONO
        # 「恢复默认外观」不重置新手引导标记：看过了就别再自动弹
        cfg["tutorial_done"] = bool(self.cfg.get("tutorial_done", True))
        save_cfg(cfg)
        self.cfg = dict(cfg)
        self._pending = dict(cfg)
        self.side_on, self.log_on = True, True
        self.rebuild()
        self.show(4, animate=False)
        self.log("已恢复默认外观（清爽蓝 / %s / %d 号）。" % (DEFAULT_FONT, int(cfg["size"])), "ok")

    # ---------- 新手引导 ----------
    def _tutorial_auto(self):
        """只有第一次打开（配置里 tutorial_done 还是 False）才自动放；测试可用环境变量关掉。"""
        if os.environ.get("YXKT_NO_TUTORIAL"):
            return False
        return not bool(self.cfg.get("tutorial_done", False))

    def _maybe_auto_tutorial(self):
        if self.tut is None and not self.busy and self._tutorial_auto():
            self.start_tutorial()

    def start_tutorial(self):
        """打开新手引导（首次自动调用；之后由「个性化 → 重看新手引导」按钮调用）。"""
        if getattr(self, "tut", None) is not None:
            return
        if self.busy:
            return
        try:
            self.tut = Tutorial(self)
            self.tut.start()
        except Exception as e:
            self.tut = None
            self.log("新手引导打开失败：%s" % e, "warn")

    def _end_tutorial(self, skipped=False):
        """教程结束/跳过：记住「已看过」，之后默认不再自动出现。"""
        self.cfg["tutorial_done"] = True
        save_cfg(self.cfg)
        if skipped:
            self.log("已跳过新手引导。之后想再看：左侧「个性化」→「重看新手引导」。", "warn")
        else:
            self.log("✓ 新手引导完成。之后想再看：左侧「个性化」→「重看新手引导」。", "ok")
        # 引导期间没做的后台检查更新，这里补上
        if not os.environ.get("YXKT_NO_UPDATE_CHECK"):
            try:
                self.after(1500, lambda: self._start_update_check(manual=False))
            except Exception:
                pass

    # ---------- 自动更新（检查 GitHub Release → 下载 → 覆盖程序文件 → 重启）----------
    def _refresh_update_btn(self):
        b = getattr(self, "btn_update", None)
        if b is None:
            return
        try:
            busy = bool(self._upd.get("busy") or self._upd.get("checking"))
            b.configure(state="disabled" if busy else "normal")
        except Exception:
            pass

    def _start_update_check(self, manual=True):
        """检查 GitHub 最新版本。manual=True 来自「检查更新」按钮；False 是启动后台静默检查。"""
        if os.environ.get("YXKT_NO_UPDATE_CHECK"):
            return
        if self._upd.get("busy") or self._upd.get("checking"):
            if manual and self._upd.get("busy"):
                self.log("正在更新中，请稍等…", "warn")
            return
        if not manual:
            if getattr(self, "tut", None) is not None:
                return          # 新手引导正在放，等它结束再查（_end_tutorial 里会再排一次）
            if self._upd.get("prompted"):
                return          # 本次已经问过/提示过，不重复打扰
        if manual and self.busy:
            messagebox.showinfo("正在忙", "当前有任务在跑（登录/导出/体检），等它结束再检查更新。")
            return
        if manual:
            self.log("正在检查更新（GitHub）……", "cmd")
            self.set_status("正在检查更新…", ACCENT_TXT)
        self._upd["checking"] = True
        self._refresh_update_btn()

        def work():
            try:
                info = updater.fetch_latest()
                self.q.put(("upd_info", {"info": info, "manual": manual}))
            except Exception as e:
                self.q.put(("upd_err", {"stage": "check", "manual": manual, "msg": str(e)}))

        threading.Thread(target=work, daemon=True).start()

    def _on_update_event(self, kind, payload):
        if kind == "upd_info":
            self._upd["checking"] = False
            self._refresh_update_btn()
            info = payload["info"]
            manual = payload["manual"]
            cur = VERSION
            if updater.is_newer(info.get("version"), cur):
                self._upd["info"] = info
                if not manual:
                    if getattr(self, "tut", None) is not None:
                        return
                    if self.busy:
                        if not self._upd.get("prompted"):
                            self._upd["prompted"] = True
                            self.log("发现新版本 %s（当前 v%s）；手头任务结束后，可到「使用说明」→「检查更新」一键升级。"
                                     % (info.get("tag"), cur), "warn")
                        return
                self.log("发现新版本 %s（当前 v%s）：%s" % (info.get("tag"), cur, info.get("name") or ""), "ok")
                self.set_status("发现新版本 %s" % info.get("tag"), OK_C)
                self._ask_update(info, manual)
            elif manual:
                self.log("✓ 已是最新版本 v%s，不用更新。" % cur, "ok")
                self.set_status("已是最新版本 v%s" % cur, OK_C)
        elif kind == "upd_err":
            self._upd["checking"] = False
            self._refresh_update_btn()
            msg = payload.get("msg") or ""
            if payload.get("stage") == "check":
                if payload.get("manual"):
                    self.log("✗ 检查更新失败：%s" % msg, "err")
                    self.log("  → 连不上 GitHub 的话可以手动下载 zip 覆盖解压：%s" % updater.RELEASES_PAGE, "warn")
                    self.set_status("检查更新失败（网络）", WARN_C)
                    messagebox.showinfo(
                        "检查更新失败",
                        "连不上 GitHub，暂时检查不了更新（不影响正常使用）。\n\n"
                        "可以手动到 Releases 页面下载最新 zip 覆盖解压：\n%s\n\n错误信息：%s"
                        % (updater.RELEASES_PAGE, msg[:200]))
                else:
                    self.log("（后台检查更新没成功：%s；不影响使用，可稍后在「使用说明」→「检查更新」重试）" % msg[:120])
            else:
                self._upd["busy"] = False
                self.set_busy(False)
                self.log("✗ 更新失败：%s" % msg, "err")
                self.set_status("更新失败，旧版本仍可用", ERR_C)
                messagebox.showerror(
                    "更新失败",
                    "自动更新没成功：\n%s\n\n旧版本仍然可以正常使用。\n也可以手动下载 zip 覆盖解压：\n%s"
                    % (msg[:300], updater.RELEASES_PAGE))
        elif kind == "upd_prog":
            got, total = payload
            pct = int(got * 100 / total) if total else -1
            if pct >= 0:
                self.set_status("正在下载更新 %d%%…" % pct, ACCENT_TXT)
                q = pct // 25
                if q != self._upd.get("last_q"):
                    self._upd["last_q"] = q
                    self.log("  下载更新包 %d%%（%.0f / %.0f KB）" % (pct, got / 1024.0, total / 1024.0), "cmd")
            else:
                self.set_status("正在下载更新（%.0f KB）…" % (got / 1024.0), ACCENT_TXT)
        elif kind == "upd_done":
            self._upd["busy"] = False
            self.set_busy(False)
            info, count, bak = payload["info"], payload["count"], payload["bak"]
            self.log("✓ 更新完成：%s 已覆盖 %d 个程序文件，旧文件备份在 %s" % (info.get("tag"), count, bak), "ok")
            self.set_status("更新完成，重启后生效", OK_C)
            self._set_pill("更新完成", OK_C, "#ffffff")
            self.after(1400, lambda: (not self.busy) and self._set_pill("空闲", None, "#ffffff"))
            if messagebox.askyesno(
                    "更新完成",
                    "已更新到 %s（覆盖 %d 个程序文件）。\n\n"
                    "登录状态、界面设置和 Python 环境都没有动；旧文件备份在：\n%s\n\n"
                    "现在重启软件让新版本生效吗？" % (info.get("tag"), count, bak)):
                self._restart_app()
            else:
                self.log("下次重新打开软件就是新版本。", "warn")

    def _ask_update(self, info, manual=True):
        notes = (info.get("notes") or "").strip()
        if len(notes) > 480:
            notes = notes[:480] + "……"
        msg = ("发现新版本 %s（当前 v%s）\n\n%s\n\n"
               "要现在自动下载并覆盖更新吗？\n"
               "· 只覆盖程序文件，不动登录状态、界面设置和 Python 环境\n"
               "· 旧文件会先备份到程序目录 .update_backup\n"
               "· 更新完自动重启生效") % (info.get("tag"), VERSION, notes or "（这个版本没有写更新说明）")
        if not manual:
            self._upd["prompted"] = True
        if messagebox.askyesno("发现新版本", msg):
            self._start_update_download(info)
        else:
            self.log("已跳过这次更新；之后可点「使用说明」→「检查更新」再升级。", "warn")

    def _start_update_download(self, info):
        if self.busy:
            messagebox.showinfo("正在忙", "当前有任务在跑（登录/导出/体检），等它结束再更新。")
            return
        if self._upd.get("busy"):
            return
        if not info.get("zip_url"):
            messagebox.showinfo("没有更新包", "这个版本没有附带 zip 更新包，请手动下载：\n%s"
                                % (info.get("html_url") or updater.RELEASES_PAGE))
            return
        self._upd.update(busy=True, last_q=-1)
        self.set_busy(True, "正在下载更新 %s" % info.get("tag"))
        self._refresh_update_btn()
        self.log("▶ 开始下载更新 %s（%s）……" % (info.get("tag"), info.get("zip_name") or "zip"), "cmd")
        tmp = os.path.join(tempfile.gettempdir(), "yxkt-update-%s.zip" % (info.get("version") or "new"))

        def work():
            try:
                updater.download(info["zip_url"], tmp,
                                 progress=lambda got, total: self.q.put(("upd_prog", (got, total))))
                count, bak = updater.apply_zip(tmp, app_dir=APP_DIR)
                self.q.put(("upd_done", {"info": info, "count": count, "bak": bak}))
            except Exception as e:
                self.q.put(("upd_err", {"stage": "apply", "manual": True, "msg": str(e)}))
            finally:
                try:
                    os.remove(tmp)
                except Exception:
                    pass

        threading.Thread(target=work, daemon=True).start()

    def _restart_app(self):
        """用同一个 Python 解释器重新拉起界面，然后关掉当前窗口。"""
        try:
            self.log("正在重启软件……", "cmd")
            subprocess.Popen([PY, os.path.join(APP_DIR, "yxkt_gui.py")], cwd=APP_DIR,
                             creationflags=NO_WINDOW)
        except Exception as e:
            self.log("自动重启失败，请手动重新打开软件：%s" % e, "warn")
            return
        try:
            self.after(180, self.destroy)
        except Exception:
            pass

    # ---------- 页 6：说明 ----------
    def _p_help(self, f):
        self._page_head(f, "💡", "使用说明·常见问题", "先看这一页，遇事不慌。")
        c = self._card(f)
        b = c.body
        t = tk.Text(b, font=(FONT, F_BASE[1]), bg=ENTRY_BG, fg=TEXT, bd=0, wrap="word",
                    padx=14, pady=12, spacing1=2, spacing3=6, height=20, highlightthickness=0,
                    insertbackground=TEXT)
        sb = ttk.Scrollbar(b, orient="vertical", command=t.yview)
        t.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        t.pack(side="left", fill="both", expand=True)
        t.insert("end", HELP_TEXT)
        t.configure(state="disabled")

        row = tk.Frame(f, bg=BG)
        row.pack(fill="x", padx=14, pady=(6, 10))
        self._btn(row, "安装依赖", self.do_install, kind="primary", icon="📦")
        self._btn(row, "打开数据目录", lambda: self.open_path(data_home()), kind="secondary", icon="📂")
        self.btn_update = self._btn(row, "检查更新", lambda: self._start_update_check(manual=True),
                                    kind="soft", icon="🔄")
        tk.Label(row, text="当前 v%s · 有新版本可一键下载覆盖并重启" % VERSION, bg=BG, fg=FOOTER,
                 font=F_TINY).pack(side="left", padx=8)

    # ---------- 页面切换（带一点滑入动画）----------
    def show(self, i, animate=True):
        self.step = i
        try:
            self.nav_list.select(i)
        except Exception:
            pass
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
        try:
            self._status_dot.itemconfigure(self._dot_id, fill=color)
        except Exception:
            pass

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
        for b in getattr(self, "_hero_btns", []):
            b["enabled"] = not busy
        self._draw_hero()
        if busy:
            self._set_pill("运行中", WARN_C, "#ffffff")
            try:
                self.pbar.set(running=True)
            except Exception:
                pass
            if text:
                self.set_status(text, ACCENT_TXT)
        else:
            self._set_pill("空闲", None, "#ffffff")
            try:
                self.pbar.set(running=False)
            except Exception:
                pass
            if text:
                self.set_status(text)

    # ---------- 子进程任务 ----------
    def run(self, args, kind, on_event=None, on_finish=None, busy_text=""):
        """跑一条 `python -m yxkt ...` 命令（显式带上数据目录，保证和界面配置用的是同一处）。"""
        return self._spawn([PY, "-u", "-m", "yxkt", "--profile", profile_dir()] + args, kind,
                           on_event=on_event, on_finish=on_finish, busy_text=busy_text)

    def _spawn(self, argv, kind, on_event=None, on_finish=None, busy_text=""):
        if self.proc is not None and self.proc.poll() is None:
            messagebox.showinfo("正在忙", "上一个任务还没结束。\n等它跑完，或者点「中断」。")
            return False
        if self._upd.get("busy"):
            messagebox.showinfo("正在更新", "正在下载更新，等它完成（或重启）后再操作。")
            return False
        if kind != "pip" and missing_deps():
            messagebox.showwarning("缺依赖", "还没装运行库（playwright / pymupdf / numpy）。\n"
                                            "点左侧「使用说明」页里的「安装依赖」按钮。")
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
                elif kind == "end":
                    self._on_end(payload)
                elif kind.startswith("upd_"):
                    self._on_update_event(kind, payload)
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
                self._set_pill("完成", OK_C, "#ffffff")
                self.after(1400, lambda: (not self.busy) and self._set_pill("空闲", None, "#ffffff"))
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
                if items:
                    self._hide_empty()
                else:
                    self._show_empty()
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
        self.set_status("已选课程：%s" % c.get("name"), ACCENT_TXT)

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
        if getattr(self, "tut", None) is not None:
            try:
                self.tut.abort()
            except Exception:
                pass
        try:
            self.unbind_all("<Control-MouseWheel>")
            self.unbind_all("<MouseWheel>")
        except Exception:
            pass
        for w in self.winfo_children():
            try:
                w.destroy()
            except Exception:
                pass
        self.actions = []
        self._swatches = []
        self._swatch_labels = []
        self._empty_hint = None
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
            self._hide_empty()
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
        if self.busy:
            for b in self.actions:
                try:
                    b.configure(state="disabled")
                except Exception:
                    pass
            for b in self._hero_btns:
                b["enabled"] = False
            self._draw_hero()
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

程序用的是独立的浏览器配置目录（默认 %USERPROFILE%\\.yxkt\\profile），不碰你日常在用的 Edge/Chrome，
所以第一次需要你扫码登录一次。之后登录状态一直存在那里，除非平台让重新登录。
如果 %USERPROFILE%\\.yxkt 没权限创建（例如报 [WinError 5] 拒绝访问），程序会自动改用
%LOCALAPPDATA%\\yxkt、程序目录下的 .yxkt-data 或 %TEMP%\\yxkt；也可以用环境变量 YXKT_HOME 指定位置。

【标准流程】

1) 第 1 步 扫码登录；
2) 第 2 步 读取课程列表，选中要导出的课；
3) 第 3 步 选存放位置，点「开始导出」。剩下的可以不用管，去干别的事；
4) 第 4 步（可选）体检空白页并补页；还能「核对是否导全」，跟平台课时列表对一遍有没有漏。

【界面小技巧】

· 第一次打开会自动放一遍「新手引导」：整窗压暗 + 聚光高亮 + 箭头注释，跟着点「下一步」就行。
  之后默认不再出现；想再看（或者没看懂），去左侧「个性化」页点「重看新手引导」就能随时重放。
· 左侧栏、底部实时日志、中间操作页之间都有分隔条：鼠标按住拖动就能拉大/缩小。
· 顶栏右侧的「侧栏」「日志」可以一键收起/展开；「A+」「A-」或 Ctrl+滚轮可以调字号。
· 页面内容较长时（比如个性化页），鼠标放在中间区域滚轮上下翻看即可。
· 「个性化」里可以换主题色（6 套）、换界面字体、调正文/日志字号，点「应用」立即生效。
· 左侧「全部日志」保留完整历史、不会被自动滚走；底部「实时日志」才自动滚到最新。

【自动更新】

· 「使用说明」页点「检查更新」：发现新版本会下载 zip 并自动覆盖程序文件，旧文件备份在程序目录的
  .update_backup 里；登录状态、界面设置和 .venv 环境都不会动，更新完自动重启生效。
· 每次打开软件也会在后台静默检查一次（连不上 GitHub 就跳过，不影响使用）。
· 连不上 GitHub 时：手动下载 Release 里的 zip，解压到旧版同一个文件夹并选「替换目标中的文件」即可，
  不需要先删除旧版；.venv 和登录状态都会保留。

【已知的坑，以及程序怎么绕过】

· 「打印课件」用新窗口打开，普通脚本点击会被浏览器拦截 → 程序发的是真实鼠标事件。
· 打印页先出骨架、图片后加载，不等图就存 PDF 会得到一整页空白 → 程序会逐张预载 + 重挂失败的图，
  直到图片全部就绪才生成 PDF，生成后还会自检一遍有没有空白页。
· 一次性并发几百张图会被课件 CDN 限速 → 程序改成小并发 + 间隔重试。
· 少数课件平台自己就挂了（图片链接过期 403），怎么等都出不来 → 第 4 步用同门课其他课时的同一页补，
  对不上就留空，绝不硬拼。

【常见报错对照】

· 「缺运行库」→ 左侧「使用说明」页点「安装依赖」，或双击 一键安装依赖.bat。
· 「[WinError 5] 拒绝访问 …\\.yxkt」→ 杀毒软件/权限策略拦了数据目录；新版会自动换到可写目录，
  仍不行就把程序目录加白名单，或设环境变量 YXKT_HOME 指向 D 盘目录后重开。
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
