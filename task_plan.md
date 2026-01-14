# 任务计划：修复 mret 指令路径条件问题
<!--
  作用：整个任务的路标。可以把它看作"磁盘上的工作记忆"。
  原因：经过 50+ 次工具调用后，原始目标可能会被遗忘。这个文件保持目标的清晰。
  时机：首先创建这个文件，在开始任何工作之前。每个阶段完成后更新。
-->

## 目标
<!--
  作用：一句话描述你要实现的目标。
  原因：这是你的北极星。重读这个可以保持专注于最终状态。
-->
修复 `tree mret` 输出中的路径条件问题：将 `ext_check_xret_priv_result` 内部变量替换为实际的 ISA 状态条件，并删除永远为 false 的不可达路径

## 当前阶段
阶段 2：分析与实现

## 阶段

### 阶段 1：问题分析
- [x] 阅读 engine.py 和 translator.py 代码
- [x] 理解 ext_check_xret_priv 函数的定义（永远返回 true）
- [x] 理解当前路径条件的生成逻辑
- [x] 在 findings.md 中记录分析结果
- **状态：** complete

### 阶段 2：分析与实现
- [x] 分析问题根源：not(ext_check_xret_priv(Machine)) 被翻译为变量而非约束
- [x] 确定修复方案：在路径条件中用 true 替换函数调用结果
- [x] 修改 tree_printer.py 中的路径条件显示逻辑
- [x] 添加路径可满足性检查，过滤不可达路径
- **状态：** complete

### 阶段 3：测试验证
- [x] 运行 `python -m sailexec.cli.main tree mret` 验证修复
- [x] 确认路径数量正确（2 条可达路径，1 条不可达路径被过滤）
- [x] 确认路径条件使用 ISA 状态表示（不再显示 ext_check_xret_priv_result）
- [x] 测试其他指令（add, sw）确保没有副作用
- **状态：** complete

### 阶段 4：总结与报告
- [x] 更新 findings.md 记录修复过程
- [x] 更新 progress.md 记录测试结果
- **状态：** complete

## 关键问题
1. **问题**：`ext_check_xret_priv_result` 是一个内部符号变量，不是 ISA 状态
2. **根因**：`not(ext_check_xret_priv(Machine))` 被翻译为 `not_result` 变量，而 `ext_check_xret_priv` 返回 `true`
3. **推论**：`not(true)` = `false`，所以 `ext_check_xret_priv(Machine))` 的 else 分支永远不可达
4. **修复**：需要在路径条件中简化表达式，并用 `false` 标记不可达路径

## 已做出的决策
| 决策 | 理由 |
|------|------|
| 在 tree_printer.py 中添加路径条件简化 | 最小化代码修改，集中处理显示逻辑 |
| 使用 Z3 求解器检查路径可满足性 | 准确判断路径是否可达 |
| 过滤掉不可达路径 | 提高输出质量，避免混淆 |

## 遇到的错误
| 错误 | 尝试 | 解决方案 |
|------|------|---------|
