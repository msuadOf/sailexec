# CLAUDE.md

所有的描述和回答用中文

本文件为 Claude Code (claude.ai/code) 提供在此代码库中工作的指导。

## 项目概述

**sailexec** 是一个基于 sail-riscv 形式化规范的 RISC-V 指令符号执行工具。它解析 Sail 语言的指令定义，使用 Z3 SMT 求解器进行符号执行，并提取带有具体 ISA 状态值的执行路径。

## 常用命令

### 安装
```bash
pip install -e .
```

### CLI 使用
```bash
# 列出所有支持的指令
python -m sailexec.cli.main list-instructions

# 符号执行分析一条指令
python -m sailexec.cli.main analyze sw
python -m sailexec.cli.main analyze mret --show-constraints

# 查看执行路径树状结构
python -m sailexec.cli.main tree mret

# 求解具体的 ISA 状态值
python -m sailexec.cli.main solve-state add

# 不同的输出格式
python -m sailexec.cli.main analyze sw --output json
python -m sailexec.cli.main analyze sw --output summary

# 32 位模式
python -m sailexec.cli.main --xlen 32 analyze add
```

### 测试
```bash
# 运行测试（需要开发依赖）
pytest sailexec/tests/

# 代码检查
ruff check sailexec/
black --check sailexec/
```

## 架构

项目在 `sailexec/` 下组织为四个主要模块：

### 1. `isa/` - ISA 状态表示
- **`state.py`**: 定义 RISC-V 处理器状态
  - `ISAState`: 包含 GPR、FPR、VPR、CSR、内存的完整状态
  - `PrivilegeMode`: U/S/H/M 特权级
  - `GPRState`, `FPRState`, `VPRState`, `CSRState`: 寄存器堆类
  - 位宽处理: xlen (32/64)、flen、vlen 参数

### 2. `sail_parser/` - Sail 语言解析器
- **`ast.py`**: Sail 语言的抽象语法树节点类型
  - 表达式类型: `Literal`, `Var`, `BinOp`, `IfThenElse`, `Match`, `LetBinding` 等
  - 模式类型: `PatWildcard`, `PatVar`, `PatConstructor`
  - `InstructionDef`: 主指令定义结构，包含字段、编码、执行子句

- **`parser.py`**: 基于正则表达式的 Sail 源代码解析器
  - 解析 `union clause instruction`、`function clause execute`、`mapping clause assembly`
  - 处理嵌套括号、let 绑定、match 表达式
  - 关键方法: `parse_instruction(instr_name)` - 按名称或助记符查找
  - 从参数化模式生成助记符（如 width_mnemonic → sb/sh/sw/sd）

### 3. `symbolic/` - 符号执行引擎
- **`engine.py`**: 核心符号执行器
  - `SymbolicExecutor.execute()`: 主入口点，返回 `SymbolicResult`
  - 通过 `_find_branch_points()` 和 `_explore_branches()` 进行路径探索
  - 将 if-then-else 和 match 表达式作为分支点处理
  - `free_vars`: 指令操作数变量名的集合（如 imm0、reg1、reg2）

- **`translator.py`**: 将 Sail AST 转换为 Z3 约束
  - `SailToZ3Translator.translate()`: 递归转换表达式
  - 维护 `symbolic_regs`、`symbolic_csrs`、`constraints`
  - 使用 `BitVec` 表示寄存器，`SignExt`/`ZeroExt` 表示立即数

- **`tree_printer.py`**: 美化打印执行树和求解状态
  - `print_symbolic_tree()`: 执行路径的 ASCII 树
  - `print_solved_state()`: 包含 Z3 解的完整 ISA 状态

### 4. `cli/` - 命令行接口
- **`main.py`**: 基于 Click 的 CLI，包含命令:
  - `analyze`, `paths`, `solve`, `tree`, `solve-state`, `codegen`, `list-instructions`

## 数据流

1. **用户输入** → `SymbolicExecutor.execute(instruction_name)`
2. **解析** → `SailParser.parse_instruction()` 返回 `InstructionDef`
3. **符号化** → 为指令字段创建 `BitVec` 变量
4. **探索路径** → 在执行子句中查找 if/match 分支
5. **转换** → `SailToZ3Translator` 将 Sail AST 转换为 Z3 约束
6. **求解** → Z3 求解器为每条路径找到具体值
7. **输出** → 包含 `ExecutionPath` 对象的 `SymbolicResult`

## 重要实现细节

### 指令名称 vs 助记符
- **内部名称**: 如 `STORE`, `MRET`, `RTYPE`（用于解析器查找）
- **助记符**: 如 `sw`, `sd`, `mret`（汇编语法）
- 解析器接受任意一种：`execute("SW")` 或 `execute("sw")` 都可以工作
- `InstructionDef.get_mnemonics()` 返回所有助记符的列表

### Sail 源代码位置
默认: `sail-riscv/model/`（可用 `--sail-dir` 覆盖）
- `extensions/I/base_insts.sail`
- `extensions/M/m_insts.sail` 等

### 路径探索
引擎通过以下方式识别分支点：
1. `IfThenElse` 表达式 → 两条路径（条件为真/假）
2. `Match` 表达式 → 每个分支一条路径（模式）
3. 每条路径都有自己的约束集

### Sail 源代码细节
cur_privilege是Privilege类型的register，取值范围是{Machine,Supervisor,User,VirtualUser,VirtualSupervisor}

### Z3 变量命名
- 指令操作数: 以字段名命名（imm0、reg1、reg2、width3）
- 寄存器: X()、F()、V() 调用创建符号寄存器读取
- `free_vars` 集合跟踪哪些变量是指令操作数

## 开发注意事项

- 需要 Python 3.10+
- 广泛使用 dataclasses 表示 AST 节点
- Z3 BitVec 宽度与 xlen 匹配（32 或 64）
- 代码中的注释是中英文混合的
- `src/main.py` 中的演示代码是旧的参考实现
- 活跃开发在 `sailexec/` 包中进行
