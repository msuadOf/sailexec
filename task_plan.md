# 任务计划：调试 mret 指令两条路径求解结果都是 User 的问题

## 目标
修复 `python -m sailexec.cli.main solve-state mret` 输出中的问题：
- **新问题**：两条路径的求解结果都显示 `cur_privilege = PRV_U (User)`
- 路径 0 的约束是 `ZeroExt(61, cur_privilege) != Machine`
- 路径 2 的约束是 `Not(ZeroExt(61, cur_privilege) != Machine)`，应该等价于 `cur_privilege == Machine`

## 当前阶段
阶段 1：问题分析

## 阶段

### 阶段 1：问题分析
- [x] 执行测试命令并捕获输出
- [x] 分析两条路径的约束条件和求解结果
- [x] 确认问题：两条路径的 cur_privilege 都是 PRV_U (User)
- [x] 分析约束条件：路径 0 是 `!= Machine`，路径 2 是 `Not(!= Machine)`
- [x] 查找问题根源
- [x] 确定根本原因
- [x] 设计修复方案
- [x] 实施修复
- [x] 验证修复效果

### 阶段 2：实施修复
- [x] 修复 translator.py 中的 Privilege 枚举常量处理
- [x] 修复 tree_printer.py 中的 Privilege 枚举值映射
- [x] 测试修复效果

### 阶段 3：验证
- [x] 运行 solve-state mret 验证修复
- [x] 测试其他指令确保无副作用
- **状态：** complete

## 关键问题
1. **问题描述**：
   - 路径 0 约束: `ZeroExt(61, cur_privilege) != Machine`
   - 路径 2 约束: `Not(ZeroExt(61, cur_privilege) != Machine)`
   - 两条路径求解结果都是 `PRV_U (User)`，矛盾！

2. **根本原因**：
   - 在 `translator.py` 的 `_translate_var` 方法中，`Machine` 被当作 64 位符号变量
   - `Machine` 应该是 Privilege 类型的枚举常量，值为 7（0b111）
   - 当比较 `ZeroExt(61, cur_privilege) != Machine` 时，实际上是 3-bit cur_privilege 扩展后与 64-bit Machine 符号变量比较
   - `Not(ZeroExt(61, cur_privilege) != Machine)` 化简为 `ZeroExt(61, cur_privilege) == Machine`
   - 但由于 Machine 本身是符号变量，Z3 可以任意求解，两条路径可能得到相同结果

3. **Sail 源代码定义**：
   ```sail
   enum Privilege = {User, VirtualUser, Supervisor, VirtualSupervisor, Machine}

   mapping privLevel_bits : (nom_priv_bits, virt_mode_bit) <-> Privilege = {
     (0b00, bitzero) <-> User,              // P=00, V=0 -> 3bit值: 0b000 = 0
     (0b00, bitone ) <-> VirtualUser,       // P=00, V=1 -> 3bit值: 0b001 = 1
     (0b01, bitzero) <-> Supervisor,        // P=01, V=0 -> 3bit值: 0b010 = 2
     (0b01, bitone ) <-> VirtualSupervisor, // P=01, V=1 -> 3bit值: 0b011 = 3
     (0b11, bitzero) <-> Machine,           // P=11, V=0 -> 3bit值: 0b110 = 6
   }
   ```

## 已做出的决策
| 决策 | 理由 |
|------|------|
| - | - |

## 遇到的错误
| 错误 | 尝试 | 解决方案 |
|------|------|---------|
