"""
Symbolic execution engine for Sail-RISC-V instructions.
"""

from __future__ import annotations
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Set, Any, Tuple
from z3 import Solver, sat, unsat, Bool, BitVec, And, Or, Not
import z3
import random
import time

from ..sail_parser import SailParser, InstructionDef, Expr
from ..sail_parser.ast import (
    IfThenElse, Match, MatchArm, BinOp, LetBinding, Block,
    PatWildcard, PatVar, PatConstructor, PatLiteral,
)
from .translator import SailToZ3Translator


def create_random_solver() -> Solver:
    """创建一个带随机种子的 Z3 求解器，使每次运行得到不同的解。

    Returns:
        (配置了随机种子的 Solver 实例, 随机种子值)
    """
    # 使用当前时间的纳秒部分和随机数生成器来创建种子
    seed = int(time.time() * 1000000) ^ random.getrandbits(64)

    # 设置 Z3 随机化选项
    z3.set_param('smt.random_seed', seed)
    z3.set_param('random_seed', seed)

    solver = Solver()

    return solver, seed


@dataclass
class ExecutionPath:
    """Represents a single execution path."""
    path_id: int
    name: str
    constraints: List[Bool]
    symbolic_vars: Dict[str, BitVec]
    result_value: Any
    condition: Optional[str] = None
    all_symbolic_vars: Dict[str, Any] = field(default_factory=dict)  # 所有符号变量（包括free_vars）
    free_vars: Set[str] = field(default_factory=set)  # 指令操作数变量名（如imm0, reg1, reg2）

    def __str__(self) -> str:
        return f"Path {self.path_id}: {self.name} (constraints: {len(self.constraints)})"


@dataclass
class SymbolicResult:
    """Result of symbolic execution."""
    instruction: str  # Internal instruction name (e.g., "STORE")
    mnemonic: str = ""  # Assembly mnemonic used by user (e.g., "sw", "mret")
    paths: List[ExecutionPath] = field(default_factory=list)
    all_vars: Set[str] = field(default_factory=set)
    xlen: int = 64
    flen: int = 64
    vlen: int = 128

    def get_sat_paths(self) -> List[ExecutionPath]:
        """Get only satisfiable paths."""
        result = []
        for path in self.paths:
            solver = Solver()
            solver.add(And(path.constraints))
            if solver.check() == sat:
                result.append(path)
        return result

    def summary(self) -> Dict:
        """Get summary of execution result."""
        sat_paths = self.get_sat_paths()
        return {
            "instruction": self.instruction,
            "total_paths": len(self.paths),
            "sat_paths": len(sat_paths),
            "unsat_paths": len(self.paths) - len(sat_paths),
            "variables": list(self.all_vars),
        }


class SymbolicExecutor:
    """Symbolic execution engine for Sail-RISC-V instructions."""

    def __init__(self, sail_dir: Optional[str] = None, xlen: int = 64):
        """Initialize the symbolic executor.

        Args:
            sail_dir: Directory containing sail source files.
            xlen: XLEN (32 or 64 bits).
        """
        self.sail_dir = sail_dir
        self.xlen = xlen
        self.parser = SailParser(sail_dir)

    def execute(self, instr_name: str) -> SymbolicResult:
        """Symbolically execute an instruction.

        Args:
            instr_name: Name or mnemonic of the instruction (e.g., "sw", "mret", "STORE").

        Returns:
            SymbolicResult with all execution paths.
        """
        # Parse the instruction (supports both internal names and mnemonics)
        instr = self.parser.parse_instruction(instr_name.upper())

        # Determine display mnemonic
        # If user provided a mnemonic, use it; otherwise use the primary mnemonic
        user_input = instr_name.lower()
        if user_input in [m.lower() for m in instr.get_mnemonics()]:
            display_mnemonic = user_input
        elif user_input == instr.name.lower():
            display_mnemonic = instr.mnemonic if instr.mnemonic else user_input
        else:
            display_mnemonic = instr.mnemonic if instr.mnemonic else user_input

        # Create translator
        translator = SailToZ3Translator(xlen=self.xlen)

        # Extract paths from execute clause
        paths = self._extract_paths(instr, translator)

        # Build result
        all_vars = (
            set(translator.symbolic_regs.keys()) |
            set(translator.symbolic_fregs.keys()) |
            set(translator.symbolic_vregs.keys()) |
            set(translator.symbolic_csrs.keys())
        )

        return SymbolicResult(
            instruction=instr.name,  # Internal name
            mnemonic=display_mnemonic,  # Display name
            paths=paths,
            all_vars=all_vars,
            xlen=self.xlen,
            flen=translator.flen,
            vlen=translator.vlen,
        )

    def _extract_paths(self, instr: InstructionDef, translator: SailToZ3Translator) -> List[ExecutionPath]:
        """Extract all execution paths from instruction execute clause."""
        paths = []

        if instr.execute is None:
            # No execute clause, create default path
            paths.append(ExecutionPath(
                path_id=0,
                name="default",
                constraints=[],
                symbolic_vars={},
                result_value=None,
                free_vars=set(),  # Empty for instructions without execute clause
            ))
            return paths

        # Build initial context with instruction parameters as symbolic variables
        initial_context = {}
        # Use param_names if available, otherwise use field names
        param_names = getattr(instr, 'param_names', None)
        if param_names:
            # Map parameter names to field types
            for i, param_name in enumerate(param_names):
                if i < len(instr.fields):
                    field = instr.fields[i]
                    if field.bit_width:
                        from z3 import BitVec
                        sym_var = BitVec(param_name, field.bit_width)
                        initial_context[param_name] = sym_var
                        translator.free_vars.add(param_name)
        else:
            # Fall back to field names
            for field in instr.fields:
                var_name = field.name
                if field.bit_width:
                    from z3 import BitVec
                    sym_var = BitVec(var_name, field.bit_width)
                    initial_context[var_name] = sym_var
                    translator.free_vars.add(var_name)

        # Find branch points in the execute clause
        branch_points = self._find_branch_points(instr.execute)

        # If no branch points, single path
        if not branch_points:
            result = translator.translate(instr.execute, initial_context)
            all_vars = self._collect_all_symbolic_vars(translator)
            paths.append(ExecutionPath(
                path_id=0,
                name="default",
                constraints=translator.constraints.copy(),
                symbolic_vars=translator.symbolic_regs.copy(),
                result_value=result,
                free_vars=translator.free_vars.copy(),
                all_symbolic_vars=all_vars,
            ))
            return paths

        # Handle each branch point
        paths = self._explore_branches(instr.execute, translator, branch_points, 0, initial_context)

        return paths

    def _collect_all_symbolic_vars(self, translator: SailToZ3Translator) -> Dict[str, Any]:
        """收集所有符号变量（包括free_vars）"""
        all_vars = {}

        # 添加寄存器变量
        all_vars.update(translator.symbolic_regs)
        all_vars.update(translator.symbolic_fregs)
        all_vars.update(translator.symbolic_vregs)
        all_vars.update(translator.symbolic_csrs)

        # 添加free_vars中的指令操作数（通过重新创建BitVec来获取变量）
        # free_vars包含指令参数名，如imm0, reg1, reg2等
        for var_name in translator.free_vars:
            if var_name not in all_vars:
                # 这些是指令操作数，需要在显示时处理
                # 我们先保存变量名，实际值在求解时获取
                pass

        # 从约束中提取变量
        for constraint in translator.constraints:
            # 获取约束中的所有变量
            if hasattr(constraint, 'children'):
                for child in constraint.children():
                    if hasattr(child, 'decl'):
                        var_name = child.decl().name()
                        if var_name not in all_vars:
                            all_vars[var_name] = child
            elif hasattr(constraint, 'decl'):
                var_name = constraint.decl().name()
                if var_name not in all_vars:
                    all_vars[var_name] = constraint

        return all_vars

    def _find_branch_points(self, expr: Expr) -> List[Tuple[str, Expr, List]]:
        """Find all branch points (if/match) in an expression."""
        branches = []

        if isinstance(expr, IfThenElse):
            # 对于 if-then-else，检查 else_expr 是否也是 IfThenElse
            # 如果是，这是嵌套的 if-then-else，应该只添加外层
            # （内层会在 _explore_branches 的 else 分支中处理）
            branches.append(('if', expr, []))
            # 只递归查找 then_expr 和 else_expr 中的非 IfThenElse 分支
            branches.extend(self._find_branch_points(expr.then_expr))
            # 如果 else_expr 是 IfThenElse，不递归查找（它会在探索时被处理）
            # 否则，递归查找 else_expr
            if not isinstance(expr.else_expr, IfThenElse):
                branches.extend(self._find_branch_points(expr.else_expr))

        elif isinstance(expr, Match):
            branches.append(('match', expr, expr.arms))
            # Recursively find branches in each arm expression
            for arm in expr.arms:
                branches.extend(self._find_branch_points(arm.expr))

        elif isinstance(expr, BinOp):
            branches.extend(self._find_branch_points(expr.left))
            branches.extend(self._find_branch_points(expr.right))

        elif isinstance(expr, LetBinding):
            branches.extend(self._find_branch_points(expr.value))
            branches.extend(self._find_branch_points(expr.body))

        elif isinstance(expr, Block):
            for stmt in expr.stmts:
                branches.extend(self._find_branch_points(stmt))
            if expr.result:
                branches.extend(self._find_branch_points(expr.result))

        return branches

    def _explore_branches(self, expr: Expr, translator: SailToZ3Translator,
                         branch_points: List, branch_idx: int,
                         context: Optional[Dict] = None,
                         path_counter: List[int] = None) -> List[ExecutionPath]:
        """Explore all branches of a symbolic expression."""
        paths = []
        context = context or {}
        if path_counter is None:
            path_counter = [0]

        # 检查 expr 是否是 IfThenElse 且尚未被处理
        if isinstance(expr, IfThenElse) and (branch_idx >= len(branch_points) or branch_points[branch_idx][1] != expr):
            # 这是一个嵌套的 IfThenElse，需要作为新的分支点处理
            branch_type, branch_expr, arms = 'if', expr, []
        elif branch_idx >= len(branch_points):
            # Leaf node - create path
            result = translator.translate(expr, context)

            # 收集所有符号变量
            all_vars = self._collect_all_symbolic_vars(translator)

            paths.append(ExecutionPath(
                path_id=path_counter[0],
                name=f"path_{path_counter[0]}",
                constraints=translator.constraints.copy(),
                symbolic_vars=translator.symbolic_regs.copy(),
                result_value=result,
                free_vars=translator.free_vars.copy(),
                all_symbolic_vars=all_vars,
            ))
            path_counter[0] += 1
            return paths
        else:
            branch_type, branch_expr, arms = branch_points[branch_idx]

        if branch_type == 'if':
            # Handle if-then-else - translate the actual condition
            # Then branch
            condition = translator.translate(branch_expr.condition, context)
            # Save translator state
            saved_regs = translator.symbolic_regs.copy()
            saved_csrs = translator.symbolic_csrs.copy()
            saved_constraints = translator.constraints.copy()

            # Add condition constraint (convert to Bool if needed)
            if isinstance(condition, z3.BitVecRef):
                # Convert BitVec to Bool constraint (non-zero)
                translator.constraints.append(condition != 0)
            else:
                translator.constraints.append(condition)

            paths.extend(self._explore_branches(
                branch_expr.then_expr, translator, branch_points, branch_idx + 1, context, path_counter
            ))

            # Restore state for else branch
            translator.symbolic_regs = saved_regs.copy()
            translator.symbolic_csrs = saved_csrs.copy()
            translator.constraints = saved_constraints.copy()

            # Add negated condition constraint
            if isinstance(condition, z3.BitVecRef):
                translator.constraints.append(condition == 0)
            else:
                translator.constraints.append(Not(condition))

            paths.extend(self._explore_branches(
                branch_expr.else_expr, translator, branch_points, branch_idx + 1, context, path_counter
            ))

        elif branch_type == 'match':
            # Handle match expression - each arm is a separate path
            for i, arm in enumerate(arms):
                # Add pattern matching constraint
                pattern_constraint = self._pattern_to_constraint(arm.pattern, branch_expr)
                if pattern_constraint is not None:
                    translator.constraints.append(pattern_constraint)
                else:
                    translator.constraints.append(Bool(f"match_arm_{i}"))

                # Explore this arm's expression
                paths.extend(self._explore_branches(
                    arm.expr, translator, branch_points, branch_idx + 1, context, path_counter
                ))

                translator.constraints.pop()

        return paths

    def _pattern_to_constraint(self, pattern, matched_expr) -> Optional[Bool]:
        """Convert a match pattern to a Z3 constraint."""
        if isinstance(pattern, PatWildcard):
            # Wildcard matches everything
            return None

        elif isinstance(pattern, PatVar):
            # Variable binding - no constraint needed
            return None

        elif isinstance(pattern, PatLiteral):
            # Literal pattern - equality constraint
            return matched_expr == pattern.literal.value

        elif isinstance(pattern, PatConstructor):
            # Constructor pattern - check variant type
            # This is simplified; a full implementation would check the tag
            if pattern.constructor in ('Ok', 'Err', 'Some', 'None'):
                # For Result/Option types, constrain to variant
                return Bool(f"is_{pattern.constructor}")
            return None

        return None

    def execute_with_solver(self, instr_name: str) -> List[Dict]:
        """Execute instruction and return concrete solutions for each path.

        Args:
            instr_name: Name of the instruction.

        Returns:
            List of dictionaries with concrete values for each path.
        """
        result = self.execute(instr_name)
        solutions = []

        for path in result.paths:
            solver = Solver()
            solver.add(And(path.constraints))

            if solver.check() == sat:
                model = solver.model()
                path_solution = {
                    "path_id": path.path_id,
                    "path_name": path.name,
                    "model": {},
                }

                # Extract concrete values from model
                for var_name, var in path.symbolic_vars.items():
                    try:
                        val = model[var]
                        path_solution["model"][var_name] = str(val)
                    except:
                        pass

                solutions.append(path_solution)

        return solutions

    def get_path_conditions(self, instr_name: str) -> List[Dict]:
        """Get the path conditions for an instruction.

        Args:
            instr_name: Name of the instruction.

        Returns:
            List of path conditions with Z3 constraints.
        """
        result = self.execute(instr_name)
        conditions = []

        for path in result.paths:
            solver = Solver()
            solver.add(And(path.constraints))

            conditions.append({
                "path_id": path.path_id,
                "path_name": path.name,
                "constraints": [str(c) for c in path.constraints],
                "is_sat": solver.check() == sat,
            })

        return conditions

    def analyze_instruction(self, instr_name: str) -> Dict:
        """Perform full analysis of an instruction.

        Args:
            instr_name: Name of the instruction.

        Returns:
            Dictionary with instruction analysis.
        """
        result = self.execute(instr_name)

        # Analyze each path
        path_analyses = []
        for path in result.paths:
            solver = Solver()
            solver.add(And(path.constraints))

            analysis = {
                "path_id": path.path_id,
                "name": path.name,
                "is_satisfiable": solver.check() == sat,
                "num_constraints": len(path.constraints),
                "variables": list(path.symbolic_vars.keys()),
            }

            if solver.check() == sat:
                model = solver.model()
                analysis["sample_values"] = {
                    var: str(model[var])
                    for var in path.symbolic_vars.keys()
                    if var in [str(v) for v in model.decls()]
                }

            path_analyses.append(analysis)

        return {
            "instruction": instr_name,
            "xlen": result.xlen,
            "total_paths": len(result.paths),
            "paths": path_analyses,
            "all_variables": list(result.all_vars),
        }
