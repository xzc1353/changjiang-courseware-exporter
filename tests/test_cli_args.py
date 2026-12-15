"""回归测试：界面拼出来的命令行必须能被 CLI 解析。

起因：界面的「登录」按钮把 `--timeout 600` 写在了 `login` 后面，
argparse 全局参数只认写在子命令前面的位置，点一下就直接报
`unrecognized arguments: --timeout 600`。
（2026-12-15 修：GUI 改成前置；同时让 login/courses 也容忍写在后面的写法。）

跑法：.venv\\Scripts\\python.exe tests\\test_cli_args.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from yxkt import cli

CASES = [
    ["--site", "changjiang", "--timeout", "600", "login"],
    ["--site", "www", "--timeout", "600", "login"],
    ["--site", "changjiang", "--timeout", "600", "courses"],
    ["--site", "changjiang", "--timeout", "900", "export", "--course", "复变函数",
     "--out", "D:/tmp", "--only", "第3讲"],
    ["check", "--dir", "D:/tmp"],
    ["check", "--dir", "D:/tmp", "--grid"],
    ["--site", "changjiang", "--timeout", "300", "verify", "--dir", "D:/tmp"],
    ["verify", "--dir", "D:/tmp", "--course", "复变"],
    ["fix", "--dir", "D:/tmp"],
    ["fix", "--dir", "D:/tmp", "--apply"],
    ["report", "--dir", "D:/tmp"],
    # 容错：写在子命令后面也要能解析
    ["login", "--timeout", "600"],
    ["courses", "--site", "www", "--timeout", "30"],
]


def main():
    ap = cli.build_parser()
    bad = 0
    for c in CASES:
        try:
            a = ap.parse_args(c)
            assert getattr(a, "cmd", None), c
        except SystemExit:
            bad += 1
            print("FAIL", c)
        else:
            print("ok  ", " ".join(c[:6]) + (" ..." if len(c) > 6 else ""))
    print("\n%d / %d 通过" % (len(CASES) - bad, len(CASES)))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
