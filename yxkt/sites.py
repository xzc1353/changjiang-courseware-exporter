"""站点定义（内置默认 + 可选 sites.json 覆盖）。"""
import json
import os

DEFAULTS = {
    "changjiang": {
        "label": "长江雨课堂",
        "base": "https://changjiang.yuketang.cn",
        "login_hint": "请用微信/雨课堂 App 扫码登录（登录一次即可，配置文件会记住）",
        "paths": {
            "index": "/v2/web/index",
            "logs": "/v2/api/web/logs/learn/{classroom_id}?actype=-1&page={page}&offset=20&sort=-1",
            "lesson_report": "/v2/web/student-lesson-report/{classroom_id}/{courseware_id}/{activity_id}",
            "lesson_cards": "/v2/web/studentCards/{classroom_id}/{courseware_id}/{activity_id}/ppt",
        },
    },
    "www": {
        "label": "雨课堂（主站）",
        "base": "https://www.yuketang.cn",
        "login_hint": "请用微信/雨课堂 App 扫码登录（登录一次即可，配置文件会记住）",
        "experimental": True,
        "paths": {
            "index": "/v2/web/index",
            "logs": "/v2/api/web/logs/learn/{classroom_id}?actype=-1&page={page}&offset=20&sort=-1",
            "lesson_report": "/v2/web/student-lesson-report/{classroom_id}/{courseware_id}/{activity_id}",
            "lesson_cards": "/v2/web/studentCards/{classroom_id}/{courseware_id}/{activity_id}/ppt",
        },
    },
}

CONFIG_NAME = "sites.json"


def load(extra_path=None):
    """读 sites.json（若与程序同目录或用户指定），合并进内置默认。"""
    sites = {k: dict(v) for k, v in DEFAULTS.items()}
    cands = [extra_path,
             os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), CONFIG_NAME),
             os.path.join(os.getcwd(), CONFIG_NAME)]
    for p in cands:
        if not p or not os.path.exists(p):
            continue
        try:
            with open(p, encoding="utf-8") as f:
                data = json.load(f)
        except Exception:
            continue
        for k, v in (data.get("sites") or {}).items():
            sites.setdefault(k, {}).update(v)
        break
    return sites
