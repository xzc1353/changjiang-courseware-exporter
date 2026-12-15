"""单元测试：manifest 去重 + 报错翻译。"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from yxkt import cli  # noqa: E402


def test_dedupe():
    old = [
        {"file": "a.pdf", "name": "a.pdf", "bytes": 100},
        {"file": None, "lesson": "L1", "note": "没导出"},
        {"file": "b.pdf", "name": "b.pdf", "bytes": 200},
    ]
    new = [
        {"file": "a.pdf", "name": "a.pdf", "bytes": 999},     # 重导，应覆盖旧的
        {"file": None, "lesson": "L1", "note": "还是没导出"},   # 同课重复失败，只留一条
        {"file": "c.pdf", "name": "c.pdf", "bytes": 300},
    ]
    got = cli._dedupe_records(old + new)
    files = [r["file"] for r in got]
    ok = True
    checks = [
        ("条数=4", len(got), 4),
        ("顺序按首次出现", files, ["a.pdf", None, "b.pdf", "c.pdf"]),
        ("a.pdf 取最新", got[0]["bytes"], 999),
        ("无 file 的按 lesson 去重", got[1]["note"], "还是没导出"),
        ("b.pdf 保留", got[2]["bytes"], 200),
        ("c.pdf 追加", got[3]["bytes"], 300),
    ]
    for label, x, want in checks:
        good = x == want
        ok = ok and good
        print("%s %-22s got=%r" % ("ok  " if good else "FAIL", label, x))
    return ok


def test_friendly_error():
    cases = [
        (FileNotFoundError("x"), "找不到"),
        (TimeoutError("Timeout 30000ms exceeded"), "超时"),
        (PermissionError("denied"), "权限"),
        (RuntimeError("启动浏览器失败：no channel"), "浏览器"),
        (Exception("Target page, context or browser has been closed"), "关"),
        (Exception("user data directory is already in use"), "占用"),
        (Exception("something totally unknown"), None),
    ]
    ok = True
    for exc, want in cases:
        got = cli.friendly_error(exc)
        good = (want is None and got is None) or (got is not None and want in got)
        ok = ok and good
        print("%s %-40s -> %s" % ("ok  " if good else "FAIL", type(exc).__name__ + ": " + str(exc)[:26],
                                  (got or "None")[:46]))
    return ok


if __name__ == "__main__":
    ok = test_dedupe() and test_friendly_error()
    print("\n结果：", "通过" if ok else "未通过")
    sys.exit(0 if ok else 1)
