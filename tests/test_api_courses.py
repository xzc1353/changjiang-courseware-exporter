"""回归测试：课程列表走接口解析（不需要真实账号）。

起因：原来靠「监听 XHR + 点我听的课标签」，页面走缓存/时机不对就读到 0 门课；
改成直接调 /v2/api/web/courses/list?identity=2，这里用假 page 喂真实结构的 JSON 验解析。
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from yxkt import discover  # noqa: E402

FIXTURE = {
    "errcode": 0, "errmsg": "Success",
    "data": {"list": [
        {"term": 0, "name": "2308501", "classroom_id": 26916262, "role": 5},
        {"term": 202601, "name": "2026秋复变下午班", "short_name": "2026秋复变下午班",
         "classroom_id": 25398030, "role": 5},
        {"term": 202601, "name": "重复项", "classroom_id": 111},
        {"term": 202601, "name": "重复项", "classroom_id": 111},
        {"term": 202601, "name": "", "classroom_id": 222},
        {"term": 202601, "name": "没有classroom", "classroom_id": None},
    ]},
}


class FakePage:
    def __init__(self, payload, status=200, url_seen=None):
        self.payload, self.status, self.url_seen = payload, status, url_seen

    def evaluate(self, js, arg):
        if self.url_seen is not None:
            self.url_seen.append(arg)
        return {"s": self.status, "t": json.dumps(self.payload, ensure_ascii=False)}


def main():
    seen = []
    items = discover.api_courses(FakePage(FIXTURE, url_seen=seen), identity=2)
    print("请求:", seen)
    print("解析:", items)
    ok = True
    checks = [
        ("请求的是 identity=2", seen and "identity=2" in seen[0], True),
        ("条数=3（去重+过滤空名/空id）", len(items), 3),
        ("第一个", items[0]["name"] if items else None, "2308501"),
        ("c_id 转成字符串", items[1]["classroom_id"] if len(items) > 1 else None, "25398030"),
        ("能找到复变", any("复变" in x["name"] for x in items), True),
    ]
    for label, got, want in checks:
        good = got == want
        ok = ok and good
        print("%s %-26s got=%r" % ("ok  " if good else "FAIL", label, got))

    # 非 200 / 异常结构 → 返回空列表而不是抛异常
    for bad in (FakePage(FIXTURE, status=401), FakePage({"data": None}), FakePage([])):
        r = discover.api_courses(bad)
        print("异常输入 ->", r, "ok" if r == [] else "FAIL")
        ok = ok and r == []

    print("\n结果：", "通过" if ok else "未通过")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
