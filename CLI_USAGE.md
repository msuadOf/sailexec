# sailexec CLI 使用文档

## 简介

`sailexec` 是一个用于 Sail-RISC-V 指令的符号执行工具。它可以对 RISC-V 指令进行符号执行，提取不同的执行路径，使用 Z3 求解器求解满足条件的具体状态值。

## 安装

```bash
pip install -e .
```

## 快速开始

```bash
# 列出所有支持的指令
python -m sailexec.cli.main list-instructions

# 分析一条指令
python -m sailexec.cli.main analyze sw

# 查看执行路径树状结构
python -m sailexec.cli.main tree mret

# 求解具体的ISA状态值
python -m sailexec.cli.main solve-state add
```

---

## 全局选项

| 选项 | 说明 | 默认值 |
|------|------|--------|
| `--sail-dir DIRECTORY` | Sail 源文件所在目录 | `sail-riscv/model` |
| `--xlen [32\|64]` | XLEN (32 或 64 位) | `64` |
| `--help` | 显示帮助信息 | - |

### 示例

```bash
# 指定 Sail 源文件目录
python -m sailexec.cli.main --sail-dir /path/to/sail-riscv/model analyze sw

# 使用 32 位模式
python -m sailexec.cli.main --xlen 32 analyze add
```

---

## 命令详解

### 1. list-instructions - 列出所有指令

列出所有可用的 RISC-V 指令。

```bash
python -m sailexec.cli.main list-instructions
```

**输出示例**:
```
Found 57 instructions:
  - add
  - addi
  - addiw
  - addw
  - and
  - andi
  - auipc
  - beq
  - bge
  - bgeu
  - blt
  - bltu
  - bne
  - ebreak
  - ecall
  - fence
  - fence_tso
  - jal
  - jalr
  - lb
  - lbu
  - ld
  - lh
  - lhu
  - lui
  - lw
  - lwu
  - mret
  - or
  - ori
  - rtypew
  - sb
  - sd
  - sfence_vma
  - sh
  - shiftiop
  - shiftiwop
  - sll
  - slli
  - sllw
  - slt
  - slti
  - sltiu
  - sltu
  - sra
  - srai
  - sraw
  - sret
  - sub
  - sw
```

---

### 2. analyze - 分析指令

对 RISC-V 指令进行符号执行分析。

```bash
python -m sailexec.cli.main analyze [OPTIONS] INSTRUCTION
```

**参数**:
- `INSTRUCTION`: 指令名称（如 `sw`, `mret`, `add`）

**选项**:
| 选项 | 说明 |
|------|------|
| `-o, --output [text\|json\|summary]` | 输出格式 |
| `--show-constraints` | 显示每条路径的 Z3 约束 |

**示例**:

```bash
# 文本格式输出
python -m sailexec.cli.main analyze sw

# JSON 格式输出
python -m sailexec.cli.main analyze sw --output json

# 摘要格式输出
python -m sailexec.cli.main analyze sw --output summary

# 显示约束条件
python -m sailexec.cli.main analyze mret --show-constraints
```

**输出示例**:
```
============================================================
指令: sw
XLEN: 64 bits
总路径数: 1
============================================================

路径 0: default
  符号变量: 0
  约束: 无约束
  可满足性: ✓ 是
```

---

### 3. paths - 列出执行路径

列出指令的所有执行路径及其条件。

```bash
python -m sailexec.cli.main paths [OPTIONS] INSTRUCTION
```

**选项**:
| 选项 | 说明 |
|------|------|
| `-o, --output [text\|json]` | 输出格式 |
| `--show-constraints` | 显示 Z3 约束 |

**示例**:

```bash
# 列出 mret 指令的路径
python -m sailexec.cli.main paths mret

# 显示约束条件
python -m sailexec.cli.main paths mret --show-constraints
```

**输出示例**:
```
Path 0: path_0
  Satisfiable: Yes
  Constraints:
    - cur_privilege != Machine
    - not_result ≠ 0

Path 1: path_1
  Satisfiable: Yes
  Constraints:
    - cur_privilege != Machine
    - not_result = 0
```

---

### 4. solve - 求解具体值

为每条执行路径求解具体的符号变量值。

```bash
python -m sailexec.cli.main solve [OPTIONS] INSTRUCTION
```

**选项**:
| 选项 | 说明 |
|------|------|
| `-o, --output [text\|json]` | 输出格式 |

**示例**:

```bash
# 求解 add 指令
python -m sailexec.cli.main solve add

# JSON 格式输出
python -m sailexec.cli.main solve add --output json
```

**输出示例**:
```
Path 0: path_0
  Sample values:
    reg0 = 0
    reg1 = 0
    reg2 = 0
```

---

### 5. solve-state - 求解完整ISA状态

求解并显示完整的 ISA 状态值，包括所有寄存器。

```bash
python -m sailexec.cli.main solve-state INSTRUCTION
```

**示例**:

```bash
# 求解 sw 指令的完整状态
python -m sailexec.cli.main solve-state sw

# 求解 mret 指令的完整状态
python -m sailexec.cli.main solve-state mret
```

**输出示例**:
```
============================================================
指令: sw - Z3求解结果
============================================================

路径 0: default
----------------------------------------
  求解状态: ✓ 可满足

  符号变量 (求解值):
  ------------------------------------
  特权级: PRV_M (Machine) [默认]

  指令操作数:
    X_rs2  = 0x0000000000000000
    imm    = 0x0000000000000000
    rs1    = 0x0000000000000000
    rs2    = 0x0000000000000000
    width  = 0x0000000000000000

  通用寄存器 (GPR): [默认值]
    x 0 = 0x0000_0000_0000_0000      x 1 = 0x0000_0000_0000_0000
    ...
    x31 = 0x0000_0000_0000_0000

  浮点寄存器 (FPR): [默认值]
    f0   = 0x0000000000000000      f1   = 0x0000000000000000
    ...
    f31  = 0x0000000000000000

  向量寄存器 (VPR): [默认值]
    v0   = 0x00000000000000000000000000000000
    ...
    v31  = 0x00000000000000000000000000000000
```

---

### 6. tree - 显示树状结构

以树状结构显示指令的符号执行路径。

```bash
python -m sailexec.cli.main tree INSTRUCTION
```

**示例**:

```bash
# 显示 mret 指令的执行树
python -m sailexec.cli.main tree mret
```

**输出示例**:
```
============================================================
指令: mret
XLEN: 64 bits
总路径数: 4
============================================================

执行路径树:
  mret
  ├── 条件: cur_privilege != Machine
  │   ├── 条件: not_result ≠ 0
  │   │   └── 路径0: path_0
  │   └── 条件: not_result = 0
  │       └── 路径1: path_1
  └── 条件: cur_privilege == Machine
      ├── 条件: not_result ≠ 0
      │   └── 路径2: path_2
      └── 条件: not_result = 0
          └── 路径3: path_3

各路径条件:
------------------------------------------------------------

路径 0: path_0
  可满足性: ✓ 是
  路径条件 (人类可读):
    cur_privilege != Machine
    not_result ≠ 0
```

---

### 7. codegen - 生成 Z3 代码

生成用于符号执行的 Z3 Python 代码。

```bash
python -m sailexec.cli.main codegen INSTRUCTION
```

**示例**:

```bash
# 生成 add 指令的 Z3 代码
python -m sailexec.cli.main codegen add
```

**输出示例**:
```python
# Z3 symbolic execution for ADD
# Generated by sailexec

from z3 import *

# Create solver
solver = Solver()

# Symbolic registers
reg0 = BitVec('reg0', 64)
reg1 = BitVec('reg1', 64)
reg2 = BitVec('reg2', 64)

# Add constraints from execution paths
# Path 0: default path
# solver.add(...)

# Check satisfiability
if solver.check() == sat:
    model = solver.model()
    print("Satisfiable! Sample values:")
    for var in [x0, x1, x2]:
        print(f"{var} = {model[var]}")
else:
    print("Unsatisfiable")
```

---

## 支持的指令

当前支持 57 条 RISC-V 指令，包括：

### 整数运算
- `add`, `addi`, `addw`, `sub`, `subw`
- `sll`, `slli`, `sllw`, `srl`, `srli`, `srlw`, `sra`, `srai`, `sraw`
- `slt`, `slti`, `sltiu`, `sltu`
- `and`, `andi`, `or`, `ori`, `xor`, `xori`

### 内存访问
- `lb`, `lbu`, `lh`, `lhu`, `lw`, `lwu`, `ld`
- `sb`, `sh`, `sw`, `sd`

### 分支跳转
- `beq`, `bne`, `blt`, `bge`, `bltu`, `bgeu`
- `jal`, `jalr`, `auipc`, `lui`

### 特权指令
- `ecall`, `ebreak`, `mret`, `sret`
- `sfence_vma`, `fence`, `fence_tso`

---

## 输出格式说明

### text 格式
默认的人类可读文本格式，包含路径信息、约束条件和可满足性。

### json 格式
机器可读的 JSON 格式，便于程序解析。

```json
{
  "instruction": "sw",
  "total_paths": 1,
  "sat_paths": 1,
  "unsat_paths": 0,
  "variables": ["imm0", "reg1", "reg2", "width3"]
}
```

### summary 格式
简化的摘要格式，只包含关键信息。

---

## 使用示例

### 示例 1: 分析 STORE 指令

```bash
python -m sailexec.cli.main analyze sw --show-constraints
```

### 示例 2: 查看 MRET 指令的执行路径

```bash
python -m sailexec.cli.main tree mret
```

### 示例 3: 求解 ADD 指令的完整状态

```bash
python -m sailexec.cli.main solve-state add
```

### 示例 4: 生成 Z3 代码

```bash
python -m sailexec.cli.main codegen add > add_z3.py
```

### 示例 5: 32 位模式分析

```bash
python -m sailexec.cli.main --xlen 32 analyze add
```

---

## 常见问题

### Q: 如何指定自定义的 Sail 源文件目录？

```bash
python -m sailexec.cli.main --sail-dir /path/to/sail-riscv/model analyze sw
```

### Q: 支持哪些指令？

使用 `list-instructions` 命令查看所有支持的指令：

```bash
python -m sailexec.cli.main list-instructions
```

### Q: 如何理解输出中的路径条件？

路径条件描述了执行该路径需要满足的约束。例如：
- `cur_privilege != Machine` 表示当前特权级不等于 Machine 模式
- `not_result ≠ 0` 表示某个函数调用结果不为 0

### Q: 符号变量和默认值有什么区别？

- **符号变量**: 在符号执行过程中创建的变量，通过 Z3 求解得到具体值
- **默认值**: 对于没有被符号化的寄存器，显示为默认值 0

---

## 技术细节

### 符号执行流程

1. **解析阶段**: 从 Sail 源文件中解析指令定义
2. **符号化阶段**: 将指令操作数符号化
3. **路径探索**: 识别所有可能的执行路径
4. **约束收集**: 为每条路径收集约束条件
5. **Z3 求解**: 使用 Z3 SMT 求解器求解满足条件的值

### ISA 状态表示

- **GPR (通用寄存器)**: x0-x31，64 位
- **FPR (浮点寄存器)**: f0-f31，64 位
- **VPR (向量寄存器)**: v0-v31，128 位
- **CSR (控制状态寄存器)**: mstatus, mtvec, mepc 等
- **特权级**: PRV_U, PRV_S, PRV_H, PRV_M

---

## 开发信息

- **项目名称**: sailexec
- **版本**: 0.1.0
- **Python 要求**: >= 3.10
- **依赖**: z3-solver, click, pygments

---

## 许可证

本项目采用开源许可证，详见 LICENSE 文件。
