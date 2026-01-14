"""
Translates Sail AST expressions to Z3 expressions for symbolic execution.
"""

from __future__ import annotations
from typing import Dict, List, Optional, Set, Any, Tuple
import z3
from z3 import (
    BitVec, BitVecVal, BitVecRef,
    Bool, BoolVal, BoolRef,
    Int, IntVal,
    And, Or, Not, Implies, Xor, If,
    ULT, ULE, UGT, UGE,  # Unsigned comparisons
    SignExt, ZeroExt, Extract,
    Concat, LShR,
    sat, unsat, unknown,
)

from ..sail_parser.ast import (
    Expr, Literal, Var, BinOp, UnOp, SignExtend as SailSignExtend,
    ZeroExtend as SailZeroExtend, Slice, Concat as SailConcat,
    Cast, FieldAccess, TupleIndex, Match, MatchArm,
    IfThenElse, LetBinding, Block, Unit, FunctionCall,
    RegRead, InstructionDef, SailType, SailTypeAnnotation,
    PatWildcard, PatVar, PatConstructor, PatLiteral,
)


class SailToZ3Translator:
    """Translates Sail AST expressions to Z3 expressions."""

    # Mapping of sail binary operators to z3
    BINOP_MAP = {
        '+': lambda a, b: a + b,
        '-': lambda a, b: a - b,
        '*': lambda a, b: a * b,
        '/': lambda a, b: a / b,  # Floating point division (simplified)
        '&': lambda a, b: a & b,
        '|': lambda a, b: a | b,
        '^': lambda a, b: a ^ b,
        '<<': lambda a, b: a << b,
        '>>': lambda a, b: LShR(a, b),  # Logical shift right
        '==': lambda a, b: a == b,
        '!=': lambda a, b: a != b,
        '<': lambda a, b: a < b,  # Signed less than (z3 uses operator overloading)
        '<=': lambda a, b: a <= b,
        '>': lambda a, b: a > b,
        '>=': lambda a, b: a >= b,
        'ult': lambda a, b: ULT(a, b),  # Unsigned less than
        'ule': lambda a, b: ULE(a, b),
        'ugt': lambda a, b: UGT(a, b),
        'uge': lambda a, b: UGE(a, b),
        'and': lambda a, b: And(a, b),
        'or': lambda a, b: Or(a, b),
    }

    # Mapping of sail unary operators to z3
    UNOP_MAP = {
        '-': lambda a: -a,
        'not': lambda a: Not(a),
        '~': lambda a: ~a,
        'neg': lambda a: -a,
    }

    def __init__(self, xlen: int = 64, flen: int = 64, vlen: int = 128):
        """Initialize translator.

        Args:
            xlen: XLEN (32 or 64 bits)
            flen: FLEN (32 or 64 bits)
            vlen: VLEN (vector register width)
        """
        self.xlen = xlen
        self.flen = flen
        self.vlen = vlen

        # Symbolic variables
        self.symbolic_regs: Dict[str, BitVec] = {}
        self.symbolic_fregs: Dict[str, BitVec] = {}
        self.symbolic_vregs: Dict[str, BitVec] = {}
        self.symbolic_csrs: Dict[str, BitVec] = {}
        self.symbolic_memory: Dict[BitVec, BitVec] = {}

        # Constraints
        self.constraints: List[Bool] = []

        # Free variables
        self.free_vars: Set[str] = set()

    def fresh_var(self, name: str, width: int) -> BitVec:
        """Create a fresh symbolic variable.

        Args:
            name: Variable name.
            width: Bit width.

        Returns:
            Z3 BitVec variable.
        """
        var = BitVec(name, width)
        self.free_vars.add(name)
        return var

    def translate(self, expr: Expr, context: Optional[Dict] = None) -> Any:
        """Translate a Sail expression to Z3.

        Args:
            expr: Sail expression.
            context: Variable context (local bindings).

        Returns:
            Z3 expression.
        """
        context = context or {}

        if isinstance(expr, Literal):
            return self._translate_literal(expr)
        elif isinstance(expr, Var):
            return self._translate_var(expr, context)
        elif isinstance(expr, BinOp):
            return self._translate_binop(expr, context)
        elif isinstance(expr, UnOp):
            return self._translate_unop(expr, context)
        elif isinstance(expr, SailSignExtend):
            return self._translate_sign_extend(expr, context)
        elif isinstance(expr, SailZeroExtend):
            return self._translate_zero_extend(expr, context)
        elif isinstance(expr, Slice):
            return self._translate_slice(expr, context)
        elif isinstance(expr, SailConcat):
            return self._translate_concat(expr, context)
        elif isinstance(expr, IfThenElse):
            return self._translate_if_then_else(expr, context)
        elif isinstance(expr, LetBinding):
            return self._translate_let_binding(expr, context)
        elif isinstance(expr, FunctionCall):
            return self._translate_function_call(expr, context)
        elif isinstance(expr, RegRead):
            return self._translate_reg_read(expr, context)
        elif isinstance(expr, Block):
            return self._translate_block(expr, context)
        elif isinstance(expr, Match):
            return self._translate_match(expr, context)
        elif isinstance(expr, Unit):
            return BitVecVal(0, 1)  # Represent unit as 1-bit 0
        else:
            # Unknown expression type, create a fresh variable
            var_name = f"unknown_{type(expr).__name__}"
            return self.fresh_var(var_name, self.xlen)

    def _translate_literal(self, expr: Literal) -> BitVec:
        """Translate a literal value."""
        width = expr.width or self.xlen
        return BitVecVal(expr.value, width)

    def _translate_var(self, expr: Var, context: Dict) -> Any:
        """Translate a variable reference."""
        if expr.name in context:
            return context[expr.name]

        # Check for special registers
        if expr.name.startswith('x') and expr.name[1:].isdigit():
            idx = int(expr.name[1:])
            return self._get_reg_sym(idx)

        if expr.name.startswith('f') and expr.name[1:].isdigit():
            idx = int(expr.name[1:])
            return self._get_freg_sym(idx)

        if expr.name.startswith('v') and expr.name[1:].isdigit():
            idx = int(expr.name[1:])
            return self._get_vreg_sym(idx)

        # Check if it's a known constant
        if expr.name == 'xlen':
            return BitVecVal(self.xlen, 32)
        if expr.name == 'xlen_bytes':
            return BitVecVal(self.xlen // 8, self.xlen)

        # Handle Privilege enum constants
        # According to Sail mapping: privLevel_bits : (P[1:0], V[0]) <-> Privilege
        # Valid 3-bit values: 0=User(000), 1=VirtualUser(001), 2=Supervisor(010),
        #                      3=VirtualSupervisor(011), 6=Machine(110)
        PRIVILEGE_CONSTANTS = {
            'User': BitVecVal(0, 3),
            'VirtualUser': BitVecVal(1, 3),
            'Supervisor': BitVecVal(2, 3),
            'VirtualSupervisor': BitVecVal(3, 3),
            'Machine': BitVecVal(6, 3),
        }
        if expr.name in PRIVILEGE_CONSTANTS:
            return PRIVILEGE_CONSTANTS[expr.name]

        # Handle Privilege type variables (cur_privilege)
        # Privilege is a 3-bit enum: {Machine(6), Supervisor(2), User(0), VirtualUser(1), VirtualSupervisor(3)}
        if expr.name == 'cur_privilege' or expr.name == 'privilege':
            # Create a 3-bit symbolic variable for cur_privilege
            if expr.name not in self.symbolic_regs:
                from z3 import Or, And
                priv_var = self.fresh_var(expr.name, 3)
                self.symbolic_regs[expr.name] = priv_var
                # Add constraint: cur_privilege must be one of the valid Privilege enum values
                # According to Sail mapping: privLevel_bits : (P[1:0], V[0]) <-> Privilege
                # Valid 3-bit values: 0=User(000), 1=VirtualUser(001), 2=Supervisor(010),
                #                      3=VirtualSupervisor(011), 6=Machine(110)
                # Invalid values: 4, 5, 7
                valid_values = [
                    BitVecVal(0, 3),   # User
                    BitVecVal(1, 3),   # VirtualUser
                    BitVecVal(2, 3),   # Supervisor
                    BitVecVal(3, 3),   # VirtualSupervisor
                    BitVecVal(6, 3),   # Machine
                ]
                # Create constraint: cur_privilege == 0 OR cur_privilege == 1 OR ... OR cur_privilege == 6
                valid_constraint = Or(*[priv_var == val for val in valid_values])
                self.constraints.append(valid_constraint)
            return self.symbolic_regs[expr.name]

        # Create a symbolic variable
        return self.fresh_var(expr.name, self.xlen)

    def _get_reg_sym(self, idx: int) -> BitVec:
        """Get symbolic variable for a register."""
        if idx == 0:
            return BitVecVal(0, self.xlen)

        name = f"x{idx}"
        if name not in self.symbolic_regs:
            self.symbolic_regs[name] = self.fresh_var(name, self.xlen)
        return self.symbolic_regs[name]

    def _get_freg_sym(self, idx: int) -> BitVec:
        """Get symbolic variable for a floating point register."""
        name = f"f{idx}"
        if name not in self.symbolic_fregs:
            self.symbolic_fregs[name] = self.fresh_var(name, self.flen)
        return self.symbolic_fregs[name]

    def _get_vreg_sym(self, idx: int) -> BitVec:
        """Get symbolic variable for a vector register."""
        name = f"v{idx}"
        if name not in self.symbolic_vregs:
            self.symbolic_vregs[name] = self.fresh_var(name, self.vlen)
        return self.symbolic_vregs[name]

    def _translate_binop(self, expr: BinOp, context: Dict) -> Any:
        """Translate a binary operation."""
        left = self.translate(expr.left, context)
        right = self.translate(expr.right, context)

        # Check if either is a Bool (comparison result)
        left_is_bool = isinstance(left, z3.BoolRef)
        right_is_bool = isinstance(right, z3.BoolRef)

        # Handle Bool type mismatch - convert to same type
        if left_is_bool and not right_is_bool:
            # Convert Bool to 1-bit BitVec for comparison with BitVec
            if hasattr(right, 'size'):
                # Convert left Bool to BitVec
                left = z3.If(left, BitVecVal(1, right.size()), BitVecVal(0, right.size()))
                left_is_bool = False
            else:
                # right is not a BitVec either, keep as Bool
                right = BoolVal(True) if right else BoolVal(False)
                right_is_bool = True
        elif right_is_bool and not left_is_bool:
            # Convert Bool to 1-bit BitVec for comparison with BitVec
            if hasattr(left, 'size'):
                # Convert right Bool to BitVec
                right = z3.If(right, BitVecVal(1, left.size()), BitVecVal(0, left.size()))
                right_is_bool = False
            else:
                # left is not a BitVec either, keep as Bool
                left = BoolVal(True) if left else BoolVal(False)
                left_is_bool = True

        # If both are Bool, handle Bool operations
        if left_is_bool and right_is_bool:
            if expr.op == '==':
                return left == right
            elif expr.op == '!=':
                return left != right
            elif expr.op == 'and':
                return And(left, right)
            elif expr.op == 'or':
                return Or(left, right)
            else:
                # Other operators on Bools - return fresh Bool
                return Bool(f"cmp_{expr.op}_{id(expr)}")

        # For BitVec operands, ensure same bit width
        if hasattr(left, 'size') and hasattr(right, 'size'):
            left, right = self._unify_width(left, right)

        # Check if this is a comparison operator (which needs Bool result)
        if expr.op in ('<', '<=', '>', '>=', '==', '!=', 'ult', 'ule', 'ugt', 'uge'):
            op_func = self.BINOP_MAP.get(expr.op)
            if op_func:
                try:
                    return op_func(left, right)
                except Exception:
                    return Bool(f"cmp_{expr.op}_{id(expr)}")

        # For non-comparison operators
        op_func = self.BINOP_MAP.get(expr.op)
        if op_func:
            try:
                return op_func(left, right)
            except Exception as e:
                return self.fresh_var(f"binop_{expr.op}", self.xlen)

        # Unknown operator
        raise ValueError(f"Unknown binary operator: {expr.op}")

    def _translate_unop(self, expr: UnOp, context: Dict) -> Any:
        """Translate a unary operation."""
        inner = self.translate(expr.expr, context)

        op_func = self.UNOP_MAP.get(expr.op)
        if op_func:
            return op_func(inner)

        # Handle extz (zero extend)
        if expr.op == 'extz':
            if hasattr(expr.expr, 'width') and expr.expr.width:
                return ZeroExt(self.xlen - expr.expr.width, inner)
            return ZeroExt(self.xlen - inner.size(), inner)

        # Handle zlen (zero extend to xlen)
        if expr.op == 'zlen':
            target = self.xlen
            current = inner.size() if hasattr(inner, 'size') else target
            if current < target:
                return ZeroExt(target - current, inner)
            return inner

        # Handle sex (sign extend)
        if expr.op == 'sex':
            if hasattr(expr.expr, 'width') and expr.expr.width:
                return SignExt(self.xlen - expr.expr.width, inner)
            return SignExt(self.xlen - inner.size(), inner)

        raise ValueError(f"Unknown unary operator: {expr.op}")

    def _translate_sign_extend(self, expr: SailSignExtend, context: Dict) -> Any:
        """Translate sign extension."""
        inner = self.translate(expr.expr, context)
        current_width = inner.size() if hasattr(inner, 'size') else self.xlen
        ext_bits = expr.target_width - current_width
        if ext_bits > 0:
            return SignExt(ext_bits, inner)
        return inner

    def _translate_zero_extend(self, expr: SailZeroExtend, context: Dict) -> Any:
        """Translate zero extension."""
        inner = self.translate(expr.expr, context)
        current_width = inner.size() if hasattr(inner, 'size') else self.xlen
        ext_bits = expr.target_width - current_width
        if ext_bits > 0:
            return ZeroExt(ext_bits, inner)
        return inner

    def _translate_slice(self, expr: Slice, context: Dict) -> Any:
        """Translate bit slicing (e.g., x[hi..lo])."""
        inner = self.translate(expr.expr, context)
        # Extract bits [hi..lo]
        width = expr.hi - expr.lo + 1
        return Extract(expr.hi, expr.lo, inner)

    def _translate_concat(self, expr: SailConcat, context: Dict) -> Any:
        """Translate bit concatenation (a @ b)."""
        left = self.translate(expr.left, context)
        right = self.translate(expr.right, context)
        return Concat(left, right)

    def _translate_if_then_else(self, expr: IfThenElse, context: Dict) -> Any:
        """Translate if-then-else expression."""
        condition = self.translate(expr.condition, context)
        then_expr = self.translate(expr.then_expr, context)
        else_expr = self.translate(expr.else_expr, context)

        # Ensure same bit width
        then_expr, else_expr = self._unify_width(then_expr, else_expr)

        # For symbolic execution, we can't directly use ITE
        # Instead, we add path constraints
        return self._handle_conditional(condition, then_expr, else_expr, context)

    def _handle_conditional(self, condition: Bool, then_val: Any, else_val: Any,
                           context: Dict, branch: str = "then") -> Any:
        """Handle conditional expression with path constraints.

        This is a simplified approach. For full symbolic execution,
        we would track separate paths.
        """
        # For now, return the "then" branch and add constraint
        self.constraints.append(condition)
        return then_val

    def _translate_let_binding(self, expr: LetBinding, context: Dict) -> Any:
        """Translate let binding."""
        value = self.translate(expr.value, context)

        # Create new context with binding
        new_context = context.copy()
        new_context[expr.var] = value

        return self.translate(expr.body, new_context)

    def _translate_function_call(self, expr: FunctionCall, context: Dict) -> Any:
        """Translate function call."""
        args = [self.translate(arg, context) for arg in expr.args]

        # Handle common sail functions
        func_name = expr.func_name

        if func_name == 'zero_extend':
            if len(args) >= 2:
                target = int(str(args[1])) if hasattr(args[1], 'decl') else None
                if target:
                    current = args[0].size() if hasattr(args[0], 'size') else self.xlen
                    if current < target:
                        return ZeroExt(target - current, args[0])
            return args[0]

        elif func_name == 'sign_extend':
            if len(args) >= 2:
                target = int(str(args[1])) if hasattr(args[1], 'decl') else None
                if target:
                    current = args[0].size() if hasattr(args[0], 'size') else self.xlen
                    if current < target:
                        return SignExt(target - current, args[0])
            return args[0]

        elif func_name == 'sign_ret':
            # Return value sign extension for RV64
            if self.xlen == 64 and len(args) == 1:
                return SignExt(32, args[0])
            return args[0]

        elif func_name == 'not':
            # Boolean NOT operation
            if len(args) == 1:
                # 将参数转换为布尔值（非零为真）
                if isinstance(args[0], BitVecRef):
                    # 对于 BitVec，not 意味着检查是否为 0
                    # 返回一个布尔值，而不是 BitVec
                    return args[0] == 0
                else:
                    # 对于 Bool，直接取反
                    return Not(args[0])
            return BoolVal(False)  # 默认返回 false

        elif func_name == 'ext_check_xret_priv':
            # This function always returns true (defined in sail-riscv/model/exceptions/sys_exceptions.sail)
            # function ext_check_xret_priv (_p : Privilege) : Privilege -> bool = true
            return BoolVal(True)

        elif func_name in ('vtuple', 'Some', 'None', 'Ok', 'Err'):
            # Constructor-like functions - return symbolic value
            result_name = f"{func_name}_result"
            return self.fresh_var(result_name, self.xlen)

        elif func_name == 'vmem_write':
            # Memory write - track as constraint
            self._handle_mem_write(args)
            return self._make_mem_result()

        elif func_name == 'vmem_read':
            # Memory read - return symbolic value
            return self._handle_mem_read(args)

        elif func_name == 'plat_mem_write':
            # Platform memory write
            return self._make_mem_result()

        elif func_name == 'plat_mem_read':
            # Platform memory read
            return self.fresh_var("mem_read", self.xlen)

        elif func_name == 'ail_check':
            # Atomic instruction load check
            return BoolVal(True)

        elif func_name == 'Read':
            # CSR read
            return self._handle_csr_read(args)

        elif func_name == 'Write':
            # CSR write
            self._handle_csr_write(args)
            return Unit()

        elif func_name == 'set_tag':
            # Memory tagging (RVV)
            return Unit()

        elif func_name == 'increment_instret':
            # Increment instruction counter
            return Unit()

        elif func_name == 'check_fp_reg':
            # FP register access check
            return BoolVal(True)

        elif func_name == 'get_fp_result':
            # Get FP result
            return self.fresh_var("fp_result", self.flen)

        elif func_name == 'extz':
            # Zero extend
            return ZeroExt(self.xlen - args[0].size(), args[0]) if args else args[0]

        elif func_name == 'check_misaligned':
            # Misaligned access check
            addr = args[0] if args else self.fresh_var("addr", self.xlen)
            size = args[1] if len(args) > 1 else BitVecVal(4, self.xlen)
            return BoolVal(True)  # Assume aligned

        elif func_name == 'get_guest_pa':
            # Guest physical address translation
            return self.fresh_var("guest_pa", self.xlen)

        elif func_name == 'get_hgatp':
            # HGATP CSR read
            return self.fresh_var("hgatp", self.xlen)

        elif func_name == 'tval_alignment_check':
            # Trap value alignment check
            return BitVecVal(0, self.xlen)

        elif func_name == 'mip_write':
            # MIP write helper
            return Unit()

        elif func_name == 'mie_write':
            # MIE write helper
            return Unit()

        else:
            # Unknown function - return symbolic value
            result_name = f"{func_name}_result"
            return self.fresh_var(result_name, self.xlen)

    def _handle_mem_write(self, args: List) -> None:
        """Handle memory write operation."""
        if len(args) >= 4:
            # args: (base, offset, size, data, ...)
            self.constraints.append(Bool("mem_write_access"))

    def _handle_mem_read(self, args: List) -> BitVec:
        """Handle memory read operation."""
        return self.fresh_var("mem_read", self.xlen)

    def _handle_csr_read(self, args: List) -> BitVec:
        """Handle CSR read operation."""
        if args:
            csr_addr = args[0]
            csr_name = f"csr_{csr_addr}"
            if csr_name not in self.symbolic_csrs:
                self.symbolic_csrs[csr_name] = self.fresh_var(csr_name, self.xlen)
            return self.symbolic_csrs[csr_name]
        return self.fresh_var("csr_read", self.xlen)

    def _handle_csr_write(self, args: List) -> None:
        """Handle CSR write operation."""
        if args:
            self.constraints.append(Bool("csr_write"))

    def _make_mem_result(self) -> BitVec:
        """Create a memory operation result."""
        # Return Ok(_) indicator
        return BitVecVal(0, 1)

    def _translate_reg_read(self, expr: RegRead, context: Dict = None) -> BitVec:
        """Translate register read."""
        context = context or {}
        idx_expr = expr.reg_idx

        # Check if reg_idx is a Var in context
        if isinstance(idx_expr, Var):
            var_name = idx_expr.name
            if var_name in context:
                # The register index is a symbolic variable from context
                # Create a symbolic variable to represent the register value
                reg_sym_name = f"{expr.reg_type}_{var_name}"
                if reg_sym_name not in self.symbolic_regs:
                    self.symbolic_regs[reg_sym_name] = self.fresh_var(reg_sym_name, self.xlen)
                return self.symbolic_regs[reg_sym_name]

        # Handle literal index
        if isinstance(idx_expr, Literal):
            idx = idx_expr.value
        elif isinstance(idx_expr, Var):
            # Symbolic register index (not in context - create fresh)
            idx_name = f"reg_idx_{expr.reg_type}_{idx_expr.name}"
            if idx_name not in self.symbolic_regs:
                self.symbolic_regs[idx_name] = self.fresh_var(idx_name, 5)
            # Create symbolic register value
            reg_sym_name = f"{expr.reg_type}_{idx_expr.name}"
            if reg_sym_name not in self.symbolic_regs:
                self.symbolic_regs[reg_sym_name] = self.fresh_var(reg_sym_name, self.xlen)
            return self.symbolic_regs[reg_sym_name]
        else:
            # Dynamic index
            idx = self.fresh_var("reg_idx", 5)

        if expr.reg_type == "X":
            return self._get_reg_sym(idx if isinstance(idx, int) else 0)
        elif expr.reg_type == "F":
            return self._get_freg_sym(idx if isinstance(idx, int) else 0)
        elif expr.reg_type == "V":
            return self._get_vreg_sym(idx if isinstance(idx, int) else 0)

        return self.fresh_var(f"reg_{expr.reg_type}", self.xlen)

    def _translate_block(self, expr: Block, context: Dict) -> Any:
        """Translate a block expression."""
        result = None
        for stmt in expr.stmts:
            result = self.translate(stmt, context)

        if expr.result:
            result = self.translate(expr.result, context)

        return result

    def _translate_match(self, expr: Match, context: Dict) -> Any:
        """Translate match expression."""
        matched = self.translate(expr.expr, context)

        # For symbolic execution, we need to consider all paths
        # Return symbolic value representing any possible outcome
        result_name = f"match_result"
        return self.fresh_var(result_name, self.xlen)

    def _unify_width(self, a: Any, b: Any) -> Tuple[Any, Any]:
        """Ensure two Z3 expressions have the same bit width."""
        # Handle None cases
        if a is None or b is None:
            return a, b

        # Check if either is not a Z3 expression
        if not hasattr(a, 'size') or not hasattr(b, 'size'):
            return a, b

        try:
            size_a = a.size()
            size_b = b.size()
        except:
            return a, b

        if size_a == size_b:
            return a, b

        if size_a < size_b:
            try:
                return ZeroExt(size_b - size_a, a), b
            except:
                return a, b
        else:
            try:
                return a, ZeroExt(size_a - size_b, b)
            except:
                return a, b

    def get_symbolic_state(self) -> Dict:
        """Get the current symbolic state."""
        return {
            'regs': self.symbolic_regs.copy(),
            'fregs': self.symbolic_fregs.copy(),
            'vregs': self.symbolic_vregs.copy(),
            'csrs': self.symbolic_csrs.copy(),
            'constraints': self.constraints.copy(),
            'free_vars': self.free_vars.copy(),
        }

    def reset(self):
        """Reset the translator state."""
        self.symbolic_regs.clear()
        self.symbolic_fregs.clear()
        self.symbolic_vregs.clear()
        self.symbolic_csrs.clear()
        self.constraints.clear()
        self.free_vars.clear()
