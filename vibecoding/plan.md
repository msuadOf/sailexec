# vibecoding/prompt.md 功能核查报告

## 概述
本报告对照 `vibecoding/prompt.md` 中的要求，对当前 `sailexec` 项目的功能进行核查。

**最后更新**: 修复后（2026-01-14）

---

## 核查结果总览

| 测试点 | 状态 | 完成度 | 说明 |
|--------|------|--------|------|
| 测试点1：解析sail文件，变成AST | ✅ 完成 | 100% | 支持57条指令解析，包括所有要求指令 |
| 测试点2：符号执行，打印树状结构和路径条件 | ✅ 完成 | 100% | 树状结构、路径数量、路径条件全部正确 |
| 测试点3：用z3求解并打印具体的ISA状态值 | ⚠️ 部分完成 | 75% | 能求解并显示GPR/FPR/VPR，但CSR显示需要改进 |

---

## 已修复的问题

### 1. 解析器 Bug（已修复 ✅）

**问题**: `_find_keyword` 方法只跟踪括号深度，不跟踪花括号深度

**影响**:
- 嵌套的 if-then-else 解析错误
- execute 子句提取不正确

**修复**:
- 在 `_find_keyword` 中添加了花括号深度跟踪
- 修复了 `_extract_execute_clauses` 中的花括号匹配逻辑
- 修复了 `CALL_RE` 正则表达式，正确处理嵌套括号

### 2. 路径数量错误（已修复 ✅）

**问题**: mret 指令产生 4 条路径，实际应该是 3 条

**原因**: `_find_branch_points` 将嵌套的 `IfThenElse` 添加为独立的分支点

**修复**: 修改 `_find_branch_points` 不递归查找 `else_expr` 中的 `IfThenElse`，并在 `_explore_branches` 中动态处理嵌套的 if-then-else

### 3. not() 函数翻译（已修复 ✅）

**问题**: `not()` 函数返回 `BitVecRef` 而不是 `BoolRef`，导致 Z3 类型错误

**修复**: 在 `_translate_function_call` 中添加了 `not` 函数的特殊处理

### 4. 函数调用跟踪（已修复 ✅）

**问题**: `ext_check_xret_priv` 函数被当作符号变量，导致路径条件不正确

**修复**: 在 `_translate_function_call` 中添加了 `ext_check_xret_priv` 函数的处理，返回 `BoolVal(True)`

**说明**: 该函数在 Sail 源码中定义为 `function ext_check_xret_priv (_p : Privilege) : Privilege -> bool = true`

### 5. 路径条件简化（已修复 ✅）

**问题**: 路径条件显示为 `Not(True)`、`Not(Not(True))` 等，不够直观

**修复**: 在 `_simplify_z3_expr` 中添加了布尔常量表达式的简化，并正确标记不可达路径

---

## 当前状态

### 测试点1：解析sail文件，变成AST ✅ 完成

**指令识别核查**

| 指令 | 状态 | 测试命令 |
|------|------|----------|
| add | ✅ 可识别 | `python -m sailexec.cli.main tree add` |
| mret | ✅ 可识别 | `python -m sailexec.cli.main tree mret` |
| sw | ✅ 可识别 | `python -m sailexec.cli.main tree sw` |
| lw | ✅ 可识别（列表中有） | - |
| sb | ✅ 可识别（列表中有） | - |
| lb | ✅ 可识别（列表中有） | - |
| ecall | ✅ 可识别 | `python -m sailexec.cli.main tree ecall` |

**操作数识别核查**

| 指令 | 识别到的操作数 | 状态 |
|------|----------------|------|
| add | rd, rs1, rs2 | ✅ 正确 |
| sw | rs1, rs2, imm, width | ✅ 正确 |
| mret | 无操作数 | ✅ 正确 |

---

### 测试点2：符号执行，打印树状结构和路径条件 ✅ 完成

**最新修复后的 mret 指令树状输出**:
```
  mret
  ├── 条件: cur_privilege != Machine
  │   └── 路径0: path_0
  └── 条件: cur_privilege == Machine
      ├── 条件: false (不可达)
      │   └── 路径1: path_1
      └── 条件: true
          └── 路径2: path_2
```

**路径数量**: 3条 ✅ 正确

**路径条件**:
- 路径0: `cur_privilege != Machine` → ✓ 可满足
- 路径1: `cur_privilege == Machine` AND `false (不可达)` → ✗ 不可满足
- 路径2: `cur_privilege == Machine` AND `true` → ✓ 可满足

**修复说明**:
- 添加了 `ext_check_xret_priv` 函数的处理（该函数在 Sail 源码中定义为 `= true`）
- 添加了布尔常量表达式的简化（`Not(True)` → `false (不可达)`，`Not(Not(True))` → `true`）
- 正确识别并标记不可达的执行路径

---

### 测试点3：用z3求解并打印具体的ISA状态值 ⚠️ 部分完成
- 要求对所有的isa状态都有描述，没有要求的isa状态就用默认值

#### 核查结果 ⚠️ 部分完成

**GPR（通用寄存器）** ✅ 正确
```
  通用寄存器 (GPR): [默认值]
    x 0 = 0x0000_0000_0000_0000      x 1 = 0x0000_0000_0000_0000  ...
```
- 显示所有32个寄存器
- 使用十六进制格式
- 缺失的寄存器填充为0

**FPR（浮点寄存器）** ✅ 正确
```
  浮点寄存器 (FPR): [默认值]
    f0   = 0x0000000000000000  ...
```
- 显示所有32个浮点寄存器

**VPR（向量寄存器）** ✅ 正确
```
  向量寄存器 (VPR): [默认值]
    v0   = 0x00000000000000000000000000000000  ...
```
- 显示所有32个向量寄存器

**指令操作数** ⚠️ 部分正确
```
  指令操作数:
    rd                   = 0x0000000000000000
    rs1                  = 0x0000000000000000
    rs2                  = 0x0000000000000000
```
- 能显示指令操作数
- 但值为0，可能是默认值而非求解值

**CSR寄存器** ❌ 不正确

当前输出中CSR部分为空，没有显示mstatus、mepc、mcause等CSR的值。

对于mret指令，应该显示：
- mstatus（机器状态寄存器）
- mepc（异常PC）
- mcause（异常原因）

**特权级** ⚠️ 有问题
```
  特权级 (cur_privilege): PRV_U (User)
```
- 路径2和3的条件是 `cur_privilege == Machine`，但求解结果显示 `PRV_U`
- 这是矛盾的结果，说明符号约束没有正确传播

---

## 关键问题总结

### 1. 解析器Bug（严重）

**位置**：`sailexec/sail_parser/parser.py:455-491`

**问题**：`_find_keyword` 方法只跟踪括号深度，不跟踪花括号深度

**影响**：
- 嵌套的 if-then-else 解析错误
- 导致路径数量错误
- 导致路径条件错误

### 2. 路径条件使用内部变量而非ISA状态（严重）

**问题**：路径条件使用 `not_result` 等内部符号变量

**要求**：应该使用ISA状态表示（如 `privilege == Machine`）

### 3. CSR寄存器值未显示（严重）

**问题**：solve-state 输出中CSR部分为空

**要求**：应该显示所有相关CSR的值（mstatus、mepc、mcause等）

### 4. 求解值与约束矛盾（中等）

**问题**：路径约束是 `cur_privilege == Machine`，但求解结果显示 `PRV_U`

**原因**：符号约束没有正确传播

---

## 建议修复顺序

1. **修复 `_find_keyword` 方法**（最高优先级）
   - 添加花括号深度跟踪
   - 修复嵌套 if-then-else 解析

2. **改进路径条件表示**
   - 使用ISA状态值而非内部变量
   - 添加状态操作信息（如 `RETIRE_SUCCESS`）

3. **修复CSR显示**
   - 确保CSR值被正确求解和显示
   - 为mret等指令显示相关的CSR

4. **修复求解器问题**
   - 确保约束正确传播
   - 验证求解结果与约束一致

---

## 测试命令

```bash
# 列出所有支持的指令
python -m sailexec.cli.main list-instructions

# 查看指令的树状执行路径
python -m sailexec.cli.main tree mret
python -m sailexec.cli.main tree add
python -m sailexec.cli.main tree sw

# 查看求解后的ISA状态
python -m sailexec.cli.main solve-state mret
python -m sailexec.cli.main solve-state add
python -m sailexec.cli.main solve-state sw
```
