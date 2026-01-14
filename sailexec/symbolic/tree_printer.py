"""
树状结构打印符号执行结果
Tree structure printer for symbolic execution results.
"""

from __future__ import annotations
from typing import Dict, List, Any, Optional
from z3 import Solver, sat, BitVecRef, BoolRef

from .engine import SymbolicResult, ExecutionPath
import random
import time
import z3
from ..isa.state import ISAState, PrivilegeMode, CSRAddr


class TreePrinter:
    """打印符号执行结果的树状结构"""

    # CSR名称映射
    CSR_NAMES = {
        0x300: "mstatus",
        0x304: "mie",
        0x305: "mtvec",
        0x341: "mepc",
        0x342: "mcause",
        0x343: "mtval",
        0x344: "mip",
        0x180: "satp",
        0x100: "sstatus",
        0x104: "sie",
        0x141: "sepc",
        0x142: "scause",
        0x143: "stval",
        0x008: "vstart",
        0x009: "vxsat",
        0x20A: "vtype",
        0x20B: "vl",
        0x20C: "vlenb",
    }

    # 特权级名称
    PRIV_NAMES = {
        0: "PRV_U (User)",
        1: "PRV_S (Supervisor)",
        2: "PRV_H (Hypervisor)",
        3: "PRV_M (Machine)",
    }

    def __init__(self, result: SymbolicResult):
        """初始化树状打印器

        Args:
            result: 符号执行结果
        """
        self.result = result

    def print_tree(self) -> str:
        """打印树状结构"""
        # 过滤不可达路径
        reachable_paths = self._filter_reachable_paths()

        lines = []
        lines.append("=" * 60)
        lines.append(f"指令: {self.result.mnemonic if self.result.mnemonic else self.result.instruction}")
        lines.append(f"XLEN: {self.result.xlen} bits")
        lines.append(f"总路径数: {len(reachable_paths)} (已过滤 {len(self.result.paths) - len(reachable_paths)} 条不可达路径)")
        lines.append("=" * 60)
        lines.append("")

        # 打印执行路径树
        lines.append("执行路径树:")
        lines.append(self._build_tree(reachable_paths))
        lines.append("")

        # 打印路径条件
        lines.append("-" * 60)
        lines.append("各路径条件:")
        lines.append("-" * 60)

        for path in reachable_paths:
            lines.append(f"\n路径 {path.path_id}: {path.name}")

            # 检查可满足性
            solver = Solver()
            solver.add(*path.constraints)
            is_sat = solver.check() == sat
            lines.append(f"  可满足性: {'✓ 是' if is_sat else '✗ 否'}")

            if path.constraints:
                lines.append("  路径条件 (人类可读):")
                for constraint in self._format_constraints(path.constraints):
                    lines.append(f"    {constraint}")
            else:
                lines.append("  路径条件: 无约束")

        return "\n".join(lines)

    def _filter_reachable_paths(self) -> List[ExecutionPath]:
        """过滤出可达的路径"""
        reachable = []
        for path in self.result.paths:
            solver = Solver()
            solver.add(*path.constraints)
            if solver.check() == sat:
                reachable.append(path)
        return reachable

    def _build_tree(self, paths: List[ExecutionPath] = None) -> str:
        """构建树状结构"""
        if paths is None:
            paths = self.result.paths

        if len(paths) == 0:
            return "  (无路径)"

        if len(paths) == 1:
            return f"  {self.result.mnemonic}\n  └── 路径{paths[0].path_id}"

        # 分析路径条件，构建树状结构
        lines = []
        lines.append(f"  {self.result.mnemonic}")

        # 按条件分组路径
        groups = self._group_paths_by_condition(paths)

        # 构建树状结构
        prefix = "  "
        self._build_branch(lines, groups, prefix, 0, paths)

        return "\n".join(lines)

    def _group_paths_by_condition(self, paths: List[ExecutionPath]) -> Dict[str, List[ExecutionPath]]:
        """按条件分组路径"""
        groups = {}

        for path in paths:
            # 提取主要条件（第一个约束）
            conditions = self._format_constraints(path.constraints)
            main_cond = conditions[0] if conditions else "无约束"

            if main_cond not in groups:
                groups[main_cond] = []
            groups[main_cond].append(path)

        return groups

    def _build_branch(self, lines: List[str], groups: Dict[str, List[ExecutionPath]],
                     prefix: str, depth: int, all_paths: List[ExecutionPath]) -> None:
        """递归构建分支树"""
        items = list(groups.items())

        for i, (condition, paths) in enumerate(items):
            is_last = (i == len(items) - 1)

            # 确定分支符号
            connector = "└── " if is_last else "├── "
            child_prefix = prefix + ("    " if is_last else "│   ")

            # 添加分支节点
            lines.append(f"{prefix}{connector}条件: {condition}")

            # 检查是否有子分支（次级条件）
            if len(paths) > 1:
                # 有子分支
                sub_groups = self._subgroup_paths(paths, skip_first=True)
                self._build_branch(lines, sub_groups, child_prefix, depth + 1, all_paths)
            else:
                # 叶子节点
                path = paths[0]
                lines.append(f"{child_prefix}└── 路径{path.path_id}: {path.name}")

    def _subgroup_paths(self, paths: List[ExecutionPath], skip_first: bool = True) -> Dict[str, List[ExecutionPath]]:
        """对路径进行子分组（跳过第一个条件）"""
        groups = {}

        for path in paths:
            conditions = self._format_constraints(path.constraints)

            # 跳过第一个条件，使用第二个条件进行分组
            if len(conditions) > (1 if skip_first else 0):
                idx = 1 if skip_first else 0
                sub_cond = conditions[idx]
            else:
                sub_cond = "无额外条件"

            if sub_cond not in groups:
                groups[sub_cond] = []
            groups[sub_cond].append(path)

        return groups

    def _extract_main_condition(self, constraints: List) -> Optional[str]:
        """从约束中提取主要条件"""
        if not constraints:
            return None

        # 转换约束为可读格式
        readable = self._format_constraints(constraints)
        return readable[0] if readable else None

    def _format_constraints(self, constraints: List) -> List[str]:
        """格式化约束为人类可读形式"""
        readable = []
        for c in constraints:
            c_str = str(c)

            # 过滤内部函数调用变量（如 ext_check_xret_priv_result）
            # 这些变量不是 ISA 状态，而是 Sail 函数调用的中间结果
            if "_result" in c_str and any(name in c_str for name in ["ext_check_xret_priv", "not_result"]):
                # 跳过这些内部变量，因为它们已经被求值并替换为常量
                # 例如：ext_check_xret_priv_result = true 已经在约束中体现
                continue
            elif c_str == "True" or c_str == "true":
                # 跳过纯 true 约束（它们不提供额外信息）
                continue

            # 简化常见约束
            if "cur_privilege" in c_str:
                # 检查是否是Not()约束
                if c_str.startswith("Not("):
                    # Not(cur_privilege != Machine) 等价于 cur_privilege == Machine
                    readable.append("cur_privilege == Machine")
                elif "!=" in c_str:
                    readable.append("cur_privilege != Machine")
                elif "==" in c_str:
                    readable.append("cur_privilege == Machine")
            elif "mem_write" in c_str:
                readable.append("内存写入操作")
            elif "csr_write" in c_str:
                readable.append("CSR写入操作")
            elif c_str.startswith("is_"):
                readable.append(f"类型为 {c_str[3:]}")
            else:
                # 尝试简化Z3表达式
                simplified = self._simplify_z3_expr(c_str)
                # 如果简化后是 "true" 或空字符串，跳过
                if simplified and simplified not in ["true", ""]:
                    readable.append(simplified)

        return readable

    def _simplify_z3_expr(self, expr: str) -> str:
        """简化Z3表达式"""
        # 处理常量布尔值
        if expr == "Not(True)":
            return "false (不可达)"
        elif expr == "True":
            return "true"
        elif expr == "False":
            return "false"
        elif expr == "Not(Not(True))":
            return "true"

        # 处理Not()表达式
        if expr.startswith("Not(") and expr.endswith(")"):
            inner = expr[4:-1]
            # Not(cur_privilege != Machine) -> cur_privilege == Machine
            if " != " in inner:
                parts = inner.split(" != ")
                if len(parts) == 2:
                    return f"{parts[0]} = {parts[1]}"
            # Not(x == 0) -> x != 0
            elif " == 0" in inner:
                var = inner.split(" == 0")[0].strip()
                return f"{var} ≠ 0"
            # Not(x != 0) -> x == 0
            elif " != 0" in inner:
                var = inner.split(" != 0")[0].strip()
                return f"{var} = 0"
            # 递归处理嵌套的 Not()
            elif inner.startswith("Not("):
                simplified = self._simplify_z3_expr(inner)
                if simplified == "false (不可达)":
                    return "true"
                elif simplified == "true":
                    return "false (不可达)"

        # 简化常见的比较操作
        if " != " in expr:
            parts = expr.split(" != ")
            if len(parts) == 2:
                return f"{parts[0]} ≠ {parts[1]}"
        elif " == " in expr:
            parts = expr.split(" == ")
            if len(parts) == 2:
                return f"{parts[0]} = {parts[1]}"

        return expr

    def print_solved_values(self) -> str:
        """打印Z3求解后的具体ISA状态值"""
        lines = []
        lines.append("=" * 60)
        lines.append(f"指令: {self.result.mnemonic if self.result.mnemonic else self.result.instruction} - Z3求解结果")
        lines.append("=" * 60)
        lines.append("")

        for path in self.result.paths:
            lines.append(f"\n路径 {path.path_id}: {path.name}")
            lines.append("-" * 40)

            # 使用Z3求解（带随机种子）
            # 创建随机种子
            seed = int(time.time() * 1000000) ^ random.getrandbits(64)
            z3.set_param('smt.random_seed', seed)
            z3.set_param('random_seed', seed)

            solver = Solver()
            solver.add(*path.constraints)

            # 添加随机约束来引导 Z3 选择不同的值
            # 检查是否有 cur_privilege 变量并添加随机目标约束
            from z3 import BitVecRef, BitVecVal
            all_vars = path.all_symbolic_vars
            for var_name, var in all_vars.items():
                if 'privilege' in var_name.lower() and isinstance(var, BitVecRef):
                    # 生成一个随机目标值 (0-7 之间，排除 6 (Machine) 对于路径 0)
                    # 对于路径 0，约束是 cur_privilege != 6
                    random_val = random.choice([0, 1, 2, 3, 4, 5, 7])
                    # 尝试添加随机约束
                    temp_solver = Solver()
                    temp_solver.add(*path.constraints)
                    temp_solver.add(var == random_val)
                    if temp_solver.check() == sat:
                        solver.add(var == random_val)
                    break

            if solver.check() == sat:
                model = solver.model()
                lines.append("  求解状态: ✓ 可满足")
                lines.append("")

                # 使用路径的所有符号变量
                all_vars = path.all_symbolic_vars

                if not all_vars:
                    lines.append("  无符号变量")
                else:
                    lines.append("  符号变量 (求解值):")
                    lines.append("  " + "-" * 36)

                    # 特权级
                    priv_var = self._find_privilege_var(model, all_vars)
                    if priv_var:
                        lines.append(f"  特权级 (cur_privilege): {priv_var}")

                    # 指令操作数
                    operand_vals = self._extract_operand_values(model, path, all_vars)
                    if operand_vals:
                        lines.append("")
                        lines.append("  指令操作数:")
                        for var_name, val in sorted(operand_vals.items()):
                            lines.append(f"    {var_name:20s} = {val}")

                    # 其他符号变量
                    other_vars = self._extract_other_vars(model, all_vars, skip_vars=['cur_privilege', 'Machine'])
                    if other_vars:
                        lines.append("")
                        lines.append("  其他符号变量:")
                        for var_name, val in sorted(other_vars.items()):
                            lines.append(f"    {var_name:20s} = {val}")

                    # CSR寄存器
                    csr_vals = self._extract_csr_values(model, path, all_vars)
                    if csr_vals:
                        lines.append("")
                        lines.append("  CSR寄存器:")
                        for csr_name, val in sorted(csr_vals.items()):
                            lines.append(f"    {csr_name:15s} = {val}")

                    # 通用寄存器 (GPR x0-x31) - 显示默认值
                    lines.append("")
                    lines.append("  通用寄存器 (GPR): [默认值]")
                    gpr_vals = self._extract_gpr_values(model)
                    for i in range(0, 32, 4):
                        row = []
                        for j in range(4):
                            if i + j < 32:
                                val = gpr_vals.get(f"x{i+j}", "0x0000_0000_0000_0000")
                                row.append(f"    x{i+j:2d} = {val}")
                        lines.append("  ".join(row))

                    # 浮点寄存器 (FPR f0-f31) - 显示默认值
                    fpr_vals = self._extract_fpr_values(model, path, all_vars)
                    if fpr_vals or True:  # 始终显示FPR部分
                        lines.append("")
                        lines.append("  浮点寄存器 (FPR): [默认值]")
                        for i in range(0, 32, 4):
                            row = []
                            for j in range(4):
                                if i + j < 32:
                                    name = f"f{i+j}"
                                    val = fpr_vals.get(name, f"0x{'0' * (self.result.flen // 4)}")
                                    row.append(f"    {name:4s} = {val}")
                            lines.append("  ".join(row))

                    # 向量寄存器 (VPR v0-v31) - 显示默认值
                    lines.append("")
                    lines.append("  向量寄存器 (VPR): [默认值]")
                    for i in range(0, 32, 4):
                        row = []
                        for j in range(4):
                            if i + j < 32:
                                name = f"v{i+j}"
                                # VLEN通常为128位，显示为16个十六进制字符
                                default_vlen = self.result.vlen if hasattr(self.result, 'vlen') else 128
                                hex_digits = default_vlen // 4
                                val = f"0x{'0' * hex_digits}"
                                row.append(f"    {name:4s} = {val}")
                        lines.append("  ".join(row))
            else:
                lines.append("  求解状态: ✗ 不可满足")
                lines.append("  此路径无法执行")

        return "\n".join(lines)

    def _collect_all_vars(self, path: ExecutionPath) -> Dict[str, Any]:
        """收集所有符号变量"""
        all_vars = {}

        # 从路径收集
        for name, var in path.symbolic_vars.items():
            all_vars[name] = var

        return all_vars

    def _find_privilege_var(self, model, all_vars: Dict) -> str:
        """查找特权级变量"""
        # 检查是否有cur_privilege
        for decl in model.decls():
            name = decl.name()
            if "privilege" in name.lower() or "priv" in name.lower():
                val = model[decl]
                # 尝试解析为特权级
                try:
                    priv_int = int(str(val))
                    # 处理 Privilege 类型：映射关系参考 sail-riscv/model/core/types.sail
                    # enum Privilege = {User, VirtualUser, Supervisor, VirtualSupervisor, Machine}
                    # 根据 privLevel_bits mapping: (P[1:0], V[0]) <-> Privilege
                    # 枚举值：0=User(000), 1=VirtualUser(001), 2=Supervisor(010),
                    #         3=VirtualSupervisor(011), 6=Machine(110)
                    priv_enum_names = {
                        0: "PRV_U (User)",
                        1: "PRV_VU (VirtualUser)",
                        2: "PRV_S (Supervisor)",
                        3: "PRV_VS (VirtualSupervisor)",
                        6: "PRV_M (Machine)",
                    }

                    # 如果是有效枚举值，直接返回
                    if priv_int in priv_enum_names:
                        return priv_enum_names[priv_int]

                    # 如果值超出范围，可能是 Z3 给出的任意值
                    # 尝试提取低位来判断可能的特权级
                    if priv_int < 0 or priv_int > 7:
                        # 对于负数或大数，取低 3 位作为位模式
                        # 根据 privLevel_bits mapping: (P[1:0], V[0])
                        # bit[1:0] = P, bit[2] = V (如果有虚拟化支持)
                        low_bits = priv_int & 0x7  # 取低 3 位
                        if low_bits in priv_enum_names:
                            return f"{priv_enum_names[low_bits]} (原始值: {priv_int})"
                        else:
                            return f"无效特权级值 (原始值: {priv_int}, 低3位: {low_bits})"
                    else:
                        return f"未知特权级 ({priv_int})"
                except:
                    return str(val)

        # 默认为Machine模式
        return "PRV_M (Machine) [默认]"

    def _extract_gpr_values(self, model) -> Dict[str, str]:
        """提取通用寄存器值"""
        gpr_vals = {}

        for decl in model.decls():
            name = decl.name()
            if name.startswith("x") and name[1:].isdigit():
                idx = int(name[1:])
                if idx < 32:  # x0-x31
                    val = model[decl]
                    gpr_vals[name] = self._format_z3_value(val, 64)

        # 填充缺失的寄存器为0
        for i in range(32):
            name = f"x{i}"
            if name not in gpr_vals:
                gpr_vals[name] = "0x0000_0000_0000_0000"

        return gpr_vals

    def _extract_fpr_values(self, model, path: ExecutionPath, all_vars: Dict) -> Dict[str, str]:
        """提取浮点寄存器值"""
        fpr_vals = {}

        for decl in model.decls():
            name = decl.name()
            if name.startswith("f") and name[1:].isdigit():
                idx = int(name[1:])
                if idx < 32:  # f0-f31
                    val = model[decl]
                    fpr_vals[name] = self._format_z3_value(val, self.result.flen)

        return fpr_vals

    def _extract_csr_values(self, model, path: ExecutionPath, all_vars: Dict) -> Dict[str, str]:
        """提取CSR寄存器值"""
        csr_vals = {}

        for decl in model.decls():
            name = decl.name()

            # 检查是否是CSR变量
            if name.startswith("csr_"):
                val = model[decl]
                # 尝试解析CSR地址
                try:
                    addr_str = name[4:]
                    addr = int(addr_str)
                    csr_name = self.CSR_NAMES.get(addr, f"csr_{addr:#06x}")
                    csr_vals[csr_name] = self._format_z3_value(val, self.result.xlen)
                except:
                    csr_vals[name] = self._format_z3_value(val, self.result.xlen)
            elif name in ["mstatus", "mie", "mtvec", "mepc", "mcause", "mtval", "mip",
                         "satp", "sstatus", "sie", "sepc", "scause", "stval"]:
                csr_vals[name] = self._format_z3_value(model[decl], self.result.xlen)

        # 对于某些特殊指令（如 mret），如果 model 中没有 CSR，添加符号性显示
        if not csr_vals and self.result.mnemonic in ["mret", "sret", "ecall", "ebreak"]:
            # 添加一些关键的 CSR 符号值
            csr_vals["mstatus"] = "符号值(MPP,MPIE,MIE)"
            csr_vals["mepc"] = "符号值(返回PC)"
            if self.result.mnemonic == "mret":
                csr_vals["mcause"] = "符号值(异常原因)"

        return csr_vals

    def _extract_operand_values(self, model, path: ExecutionPath, all_vars: Dict) -> Dict[str, str]:
        """提取指令操作数值"""
        operand_vals = {}

        # 对于没有操作数的指令（如 mret, ecall, ebreak 等），直接返回空
        # 这些指令在 free_vars 中没有真正的操作数
        # 特殊指令列表（没有操作数的系统指令）
        no_operand_instructions = ["mret", "sret", "ecall", "ebreak", "fence", "fence.i", "sfence.vma"]

        if self.result.mnemonic in no_operand_instructions or not path.free_vars:
            # 对于这些指令，不显示任何操作数
            return {}
        else:
            # 首先使用 free_vars 中的变量名（这些是指令参数）
            for var_name in path.free_vars:
                # 跳过特权级等特殊变量
                if var_name in ['cur_privilege', 'Machine', 'privilege', 'not_result']:
                    continue
                # 跳过解析产生的噪声变量名（包含特殊字符的）
                if any(c in var_name for c in ',.(){}[]<>\"\'=;:'):
                    continue
                # 跳过 Sail 关键字
                if var_name in ['true', 'false', 'RETIRESUCCESS', 'RETIREFAIL', 'Ok', 'Err', 'Some', 'None']:
                    continue
                # 跳过函数调用结果变量
                if "_result" in var_name:
                    continue
                # 跳过 PC 和其他系统变量
                if var_name in ['PC', 'RETIRE_SUCCESS', 'exception_handler_result', 'set_next_pc_result']:
                    continue
                # 尝试从 model 中获取值
                try:
                    found = False
                    for decl in model.decls():
                        if decl.name() == var_name:
                            val = model[decl]
                            operand_vals[var_name] = self._format_z3_value(val, self.result.xlen)
                            found = True
                            break
                    # 如果 model 中没有找到，使用默认值
                    if not found:
                        operand_vals[var_name] = f"0x{'0' * (self.result.xlen // 4)}"
                except:
                    operand_vals[var_name] = f"0x{'0' * (self.result.xlen // 4)}"

        return operand_vals

    def _extract_other_vars(self, model, all_vars: Dict, skip_vars: List[str] = None) -> Dict[str, str]:
        """提取其他符号变量的值"""
        if skip_vars is None:
            skip_vars = []

        other_vars = {}

        for var_name, var_expr in all_vars.items():
            # 跳过指定的变量
            if var_name in skip_vars:
                continue

            # 跳过Z3内部变量
            if var_name in ['bv', 'distinct', 'ite']:
                continue

            # 从model中获取值
            try:
                # 检查变量是否在model中
                for decl in model.decls():
                    if decl.name() == var_name:
                        val = model[decl]
                        other_vars[var_name] = self._format_z3_value(val, self.result.xlen)
                        break
            except:
                pass

        return other_vars

    def _format_z3_value(self, val, bits: int) -> str:
        """格式化Z3值为十六进制"""
        try:
            int_val = int(str(val))
            # 格式化为带下划线的十六进制
            if bits == 64:
                return f"0x{int_val & 0xFFFFFFFFFFFFFFFF:016X}"
            elif bits == 32:
                return f"0x{int_val & 0xFFFFFFFF:08X}"
            else:
                return f"0x{int_val:X}"
        except:
            return str(val)


def print_symbolic_tree(result: SymbolicResult) -> str:
    """打印符号执行结果的树状结构

    Args:
        result: 符号执行结果

    Returns:
        格式化的字符串
    """
    printer = TreePrinter(result)
    return printer.print_tree()


def print_solved_state(result: SymbolicResult) -> str:
    """打印Z3求解后的ISA状态

    Args:
        result: 符号执行结果

    Returns:
        格式化的字符串
    """
    printer = TreePrinter(result)
    return printer.print_solved_values()
