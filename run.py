#!/usr/bin/env python3
"""双击即可运行的入口：没有参数时走交互向导。

有参数时等价于 `python -m yxkt <参数...>`，例如：
    python run.py export --course 马原 --out D:\\课件
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def wizard():
    from yxkt import cli

    print("=" * 58)
    print("  雨课堂课件导出向导（把课程里的 PPT 全部导出成 PDF）")
    print("=" * 58)
    print("提示：第一次会弹出一个浏览器窗口让你扫码登录，登录一次以后不用再登。\n")

    kw = input("要导出哪门课？（输入课程名里的一段字，如 马原 / 高等数学）：").strip()
    if not kw:
        print("没输入课程名，退出。")
        return 1

    default_out = os.path.join(os.path.expanduser("~"), "Desktop", "雨课堂课件")
    out = input("存到哪个文件夹？（直接回车 = %s）：" % default_out).strip() or default_out

    print("\n开始。第一次会先确认课程，然后逐个课时导出，页面会自动操作，请不要关浏览器。\n")
    return cli.main(["export", "--course", kw, "--out", out])


if __name__ == "__main__":
    if len(sys.argv) > 1:
        from yxkt import cli

        sys.exit(cli.main(sys.argv[1:]))
    try:
        sys.exit(wizard())
    except KeyboardInterrupt:
        print("\n已中断。")
        sys.exit(130)
