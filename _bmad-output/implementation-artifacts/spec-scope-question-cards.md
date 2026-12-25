---
title: '五项研究范围逐题填写'
type: 'feature'
created: '2026-12-25'
status: 'done'
route: 'oneshot'
review_loop_iteration: 0
context: []
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** 范围页的五个问题同时展开，用户填写后还要手选回答状态。

**Approach:** 逐题显示卡片，根据文本和选项推导状态。保留简洁草稿入口和旧答案。

</frozen-after-approval>

## Implementation Notes

ScopePanel.vue 接入逐题组件。m0Controllers.js 保留保存与恢复。沿用 guided.py 的状态契约。通过前端测试、构建和页面检查验证。

ScopeQuestions.vue 负责五题顺序与进度。输入有效文本后显示下一题，清空回到未答，稍后补充沿用探索中状态。保留上一题导航和模型选项，取消选中时移除相应文本。

## Review Triage Log

- medium 旧文本隐藏，恢复原文及建议追加。
- high 已确认范围导航受禁用字段组影响，已移出并浏览器复验。
- medium 恢复不适用及撤销操作。
- medium 取消建议按完整片段匹配，重复或编辑过的文本保留待复核。
- medium 清空时保留原复核标记。
- medium 兼容缺省 selected，读取及勾选均可处理。

前端 33 项测试及构建通过，隔离浏览器验证填答、跳过、返回、清空与历史翻页。
