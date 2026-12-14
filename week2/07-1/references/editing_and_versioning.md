# 内容编辑与版本追责规范

## 指令类型

- **edit**：只执行任务明确指定的页面与字段。保留未指定页、版式和证据定位。
- **adapt**：按给定受众、时长或页数调整取舍与详略。定向局部构建保留原页序；若指令要求增删或移动页面，应转为明确的重建流程并保留 added/removed diff，不能把它当作普通单页编辑。
- **rewrite**：换受众或换语言，保留术语、符号、数字、结论方向和原始证据。翻译不能把不确定表述改成确定事实。
- **compress**：保留主结论、比较对象、关键数字与限制，删支撑细节；不得只留数字而丢掉基线或条件。
- **expand**：补入论文已有的必要前提、定义或实验条件，并增加相应证据；不得引入新结果。

## 每轮操作

1. 设本轮目标交付版本为 N，先将当前 v{N-1} 交付稿保存/复制为 `/app/work/versions/{case_id}_v{N-1}.pptx`，版本号只增不减。
2. 在冻结大纲中仅更新目标页候选内容与变更原因，生成 v{N} 的 `deck_plan.json`。`base.start_deck_path` 指向该轮 v{N-1} 基线。
3. 构建到新文件，不覆盖基线。先检查构建报告的 `template_structure_preserved` 与 `non_target_changes`。
4. 用 `check_deck.py --previous-deck <基线> --allowed-changed-pages <目标页> --diff-output <page_diff.json>` 生成差异；空的目标页参数直接返回参数错误，不能解释为“允许全部”。
5. 在 `change_log.json` 追加：版本、页号、类型、改动、原因、回退；顶层另写 `delivered_version/delivery_deck/delivery_sha256`。编辑和迭代的当前版本记录必须给出现有 `rollback_deck`，并与 `previous_deck` 一致。
6. 完成渲染、证据、目视记录和版本检查后，才将该版本标为交付版。失败版本保留在 work，不覆盖最后一个合格交付版。

## 变更日志写法

- `what_changed` 写到字段级，例如「第 4 页标题与 3 条要点压缩为 2 条；Fig. 2 与数值未改」。
- `why` 对应任务指令或实测问题，例如「评审受众要求减少实现细节」，不写「优化一下」。
- `rollback` 给出实际基线路径，例如「以 /app/work/versions/case_v2.pptx 为 base，仅恢复第 4 页 v2 计划并重新构建」。
- 整稿级操作 `page_index=null`；局部操作必须给具体页号。

## 回退与差异

`page_diff.json` 以 OOXML `slide_id` 对齐前后页面，记录 added/removed/reordered/modified/unchanged，避免插入或移动页面后仅按位置误判。修改页列出 `changed_fields`（text、notes、shapes/media/chart/workbook、relationships、slide_xml）、标题前后值和 unified text diff；删除页保留原页号。所有变更页必须属于显式目标集合。

完整版本回退使用：

```bash
python $SKILL_DIR/scripts/rollback_version.py \
  --baseline /app/work/versions/{case_id}_v{N-1}.pptx \
  --output /app/work/versions/{case_id}_rollback_to_v{N-1}.pptx \
  --report /app/work/checks/rollback_report.json \
  --from-change-log /app/output/change_log.json --version N
```

该工具复制完整基线并同时比较文件 SHA-256 与 presentation snapshot；不做不完整的局部 OOXML 拼接。回退后如需继续修改，应建立新版本、重新生成 diff/change log，并重新渲染和校验。
