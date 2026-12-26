#!/usr/bin/env python3
"""aoqi-gui.py 文本定位与掉线检测的轻量回归测试。"""
from __future__ import annotations

import importlib.util
import os

HERE = os.path.dirname(os.path.abspath(__file__))


def load_gui_module():
    path = os.path.join(HERE, "aoqi-gui.py")
    spec = importlib.util.spec_from_file_location("aoqi_gui_for_test", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_text_selection(mod):
    nodes = [
        {"text": "升级", "x": 65, "y": 196, "w": 203, "h": 41, "order": 67},
        {"text": "升级", "x": 982, "y": 705, "w": 290, "h": 53, "order": 63},
        {"text": "元魂", "x": 1147, "y": 815, "w": 88, "h": 41, "order": 51},
    ]
    sess = object.__new__(mod.VisualSession)
    # 默认取最上层同名节点；同名歧义可用 within 限定到右侧面板
    assert sess.find_text_node("升级", nodes)["x"] == 65
    assert sess.find_text_node("升级", nodes, within=[900, 650, 400, 200])["x"] == 982
    # index 取同名匹配中的第二个
    assert sess.find_text_node("升级", nodes, index=1)["x"] == 982
    # 部分匹配同样受区域约束
    assert sess.find_text_node("魂", nodes, within=[1100, 780, 200, 100])["x"] == 1147
    assert sess.find_text_node("魂", nodes, within=[0, 0, 100, 100]) is None
    assert sess.find_text_node("不存在", nodes) is None


def test_helpers(mod):
    assert mod.compact_text(" 星 神\n槽 ") == "星神槽"
    assert mod.detect_kickout("你的账号在其他地方登录")
    assert mod.detect_kickout("你被一股神秘的力量带出了奥奇世界")
    assert not mod.detect_kickout("星神槽全满级")


def main():
    mod = load_gui_module()
    test_text_selection(mod)
    test_helpers(mod)
    print("aoqi-gui tests ok")


if __name__ == "__main__":
    main()
