# -*- coding: utf-8 -*-
"""活动领取 JS 模板。

从 `aoqi/activity/activity_data.py` 拆出的静态宏模板，按片段拆分为 `activity_templates_part*.py` 后拼接；
活动数据模块静态再导出以保持兼容。
"""
from __future__ import annotations

from aoqi.activity.activity_templates_part1 import TEMPLATE_PART as _PART1
from aoqi.activity.activity_templates_part2 import TEMPLATE_PART as _PART2
from aoqi.activity.activity_templates_part3 import TEMPLATE_PART as _PART3

ACTIVITY_JS_TEMPLATE = _PART1 + _PART2 + _PART3
