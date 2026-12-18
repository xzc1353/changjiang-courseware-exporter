"""数据目录解析：优先 ~/.yxkt；用户目录不可写时自动回退到其他可写位置。

背景：部分 Windows 电脑上 C:\\Users\\<用户>\\.yxkt 会被杀毒软件 / 权限策略拦住
（[WinError 5] 拒绝访问），之前登录会在第一步创建配置目录时直接失败。现在按顺序探测：

  1. 环境变量 YXKT_HOME（显式指定，最高优先级）
  2. %USERPROFILE%\\.yxkt（默认位置，老用户路径不变）
  3. %LOCALAPPDATA%\\yxkt
  4. %APPDATA%\\yxkt
  5. 程序目录下的 .yxkt-data（解压到桌面 / D 盘时通常可写）
  6. %TEMP%\\yxkt

第一个「能建目录 + 能写探针文件 + 能删掉」的目录就作为本次的数据目录；
登录态（profile）、界面配置（gui_config.json）都放在它下面。CLI 与 GUI 共用同一套解析。
"""
import os
import tempfile

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_CACHE = {}


def _writable_dir(path):
    """能创建、能写入、能删除探针文件，才算可用。"""
    if not path:
        return False
    try:
        os.makedirs(path, exist_ok=True)
        probe = os.path.join(path, ".yxkt_write_test_%d" % os.getpid())
        with open(probe, "w", encoding="utf-8") as f:
            f.write("ok")
        os.remove(probe)
        return True
    except Exception:
        return False


def candidates(home=None, env=None, app_dir=None):
    """按优先级列出候选数据目录（去重保序）。"""
    env = os.environ if env is None else env
    home = home or os.path.expanduser("~")
    app_dir = app_dir or _APP_DIR
    out = []
    if env.get("YXKT_HOME"):
        out.append(os.path.abspath(env["YXKT_HOME"]))
    out.append(os.path.join(home, ".yxkt"))
    if env.get("LOCALAPPDATA"):
        out.append(os.path.join(env["LOCALAPPDATA"], "yxkt"))
    if env.get("APPDATA"):
        out.append(os.path.join(env["APPDATA"], "yxkt"))
    out.append(os.path.join(app_dir, ".yxkt-data"))
    out.append(os.path.join(tempfile.gettempdir(), "yxkt"))
    seen, uniq = set(), []
    for p in out:
        k = os.path.normcase(os.path.abspath(p))
        if k not in seen:
            seen.add(k)
            uniq.append(os.path.abspath(p))
    return uniq


def resolve_data_home(home=None, env=None, app_dir=None):
    """返回 (采用的目录, 默认目录, 是否发生回退)。显式指定 YXKT_HOME 不算回退。"""
    env = os.environ if env is None else env
    home = home or os.path.expanduser("~")
    default = os.path.abspath(os.path.join(home, ".yxkt"))
    explicit = os.path.abspath(env["YXKT_HOME"]) if env.get("YXKT_HOME") else None
    cands = candidates(home=home, env=env, app_dir=app_dir)
    for p in cands:
        if _writable_dir(p):
            if explicit and os.path.normcase(p) == os.path.normcase(explicit):
                return p, default, False
            return p, default, os.path.normcase(p) != os.path.normcase(default)
    return cands[-1], default, True


def data_home():
    """本进程统一使用的数据目录（带缓存）。"""
    if "path" not in _CACHE:
        p, default, fell = resolve_data_home()
        _CACHE.update(path=p, default=default, fallback=fell)
    return _CACHE["path"]


def data_home_info():
    """{'path': 实际使用, 'default': 默认, 'fallback': 是否自动回退}"""
    data_home()
    return dict(_CACHE)


def reset_cache():
    """清掉缓存（测试用）。"""
    _CACHE.clear()


def profile_dir():
    """浏览器配置目录（登录态存在这里）。"""
    return os.path.join(data_home(), "profile")


def config_path():
    """界面配置文件路径。"""
    return os.path.join(data_home(), "gui_config.json")
