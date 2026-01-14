"""
Abstract Syntax Tree (AST) node types for representing Sail source code.
"""

from __future__ import annotations
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Union, Any
from enum import Enum


class SailType(Enum):
    """Sail type annotations."""
    INT = "int"
    BITVECTOR = "bits"
    BOOL = "bool"
    UNIT = "unit"
    REGIDX = "regidx"
    WORD_WIDTH = "word_width"
    XLENBITS = "xlenbits"
    BYTES = "bytes"


@dataclass
class SailTypeAnnotation:
    """Type annotation for Sail expressions."""
    type_name: str = ""
    params: List[int] = field(default_factory=list)  # Type parameters like bits(32)

    def __str__(self) -> str:
        if self.params:
            return f"{self.type_name}({', '.join(str(p) for p in self.params)})"
        return self.type_name


@dataclass
class Position:
    """Source code position."""
    filename: str = ""
    line: int = 0
    column: int = 0

    def __str__(self) -> str:
        if self.filename:
            return f"{self.filename}:{self.line}"
        return "unknown"


@dataclass
class Expr:
    """Base class for Sail expressions."""
    pos: Position = field(default_factory=Position)
    type_hint: Optional[SailType] = None


@dataclass
class Literal(Expr):
    """Integer or bitvector literal."""
    value: int = 0
    width: Optional[int] = None  # Bit width if specified

    def __str__(self) -> str:
        if self.width:
            return f"0x{self.value:x}_{self.width}"
        return f"0x{self.value:x}"


@dataclass
class Var(Expr):
    """Variable reference."""
    name: str = ""

    def __str__(self) -> str:
        return self.name


@dataclass
class RegRead(Expr):
    """Register read operation (e.g., X(rs1))."""
    reg_type: str = ""  # "X", "F", "V", etc.
    reg_idx: Optional[Expr] = None  # Register index expression

    def __str__(self) -> str:
        return f"{self.reg_type}({self.reg_idx})"


@dataclass
class BinOp(Expr):
    """Binary operation."""
    op: str = ""  # "+", "-", "*", "/", "&", "|", "^", "<<", ">>", etc.
    left: Optional[Expr] = None
    right: Optional[Expr] = None

    def __str__(self) -> str:
        return f"({self.left} {self.op} {self.right})"


@dataclass
class UnOp(Expr):
    """Unary operation."""
    op: str = ""  # "-", "~", "not", "zen", "sex", etc.
    expr: Optional[Expr] = None

    def __str__(self) -> str:
        return f"{self.op}({self.expr})"


@dataclass
class SignExtend(Expr):
    """Sign extension."""
    expr: Optional[Expr] = None
    target_width: int = 0

    def __str__(self) -> str:
        return f"sign_extend({self.expr}, {self.target_width})"


@dataclass
class ZeroExtend(Expr):
    """Zero extension."""
    expr: Optional[Expr] = None
    target_width: int = 0

    def __str__(self) -> str:
        return f"zero_extend({self.expr}, {self.target_width})"


@dataclass
class Slice(Expr):
    """Bit slice operation (e.g., x[hi..lo])."""
    expr: Optional[Expr] = None
    hi: int = 0  # High bit (inclusive)
    lo: int = 0  # Low bit (inclusive)

    def __str__(self) -> str:
        return f"{self.expr}[{self.hi}..{self.lo}]"


@dataclass
class Concat(Expr):
    """Bit concatenation (e.g., a @ b)."""
    left: Optional[Expr] = None
    right: Optional[Expr] = None

    def __str__(self) -> str:
        return f"{self.left} @ {self.right}"


@dataclass
class Cast(Expr):
    """Type cast operation."""
    target_type: Optional[SailTypeAnnotation] = None
    expr: Optional[Expr] = None

    def __str__(self) -> str:
        return f"{self.expr} : {self.target_type}"


@dataclass
class FieldAccess(Expr):
    """Record field access."""
    expr: Optional[Expr] = None
    field: str = ""

    def __str__(self) -> str:
        return f"{self.expr}.{self.field}"


@dataclass
class TupleIndex(Expr):
    """Tuple index access (e.g., #1 x)."""
    index: int = 0
    expr: Optional[Expr] = None

    def __str__(self) -> str:
        return f"#{self.index} {self.expr}"


@dataclass
class Match(Expr):
    """Pattern match expression."""
    expr: Optional[Expr] = None
    arms: List[MatchArm] = field(default_factory=list)

    def __str__(self) -> str:
        arms_str = "\n  | ".join(str(arm) for arm in self.arms)
        return f"match {self.expr} {{\n  | {arms_str}\n}}"


@dataclass
class MatchArm:
    """Match arm (pattern -> expression)."""
    pattern: Pattern = None
    expr: Optional[Expr] = None

    def __str__(self) -> str:
        return f"{self.pattern} => {self.expr}"


@dataclass
class Pattern:
    """Base class for match patterns."""
    pos: Position = field(default_factory=Position)


@dataclass
class PatWildcard(Pattern):
    """Wildcard pattern (_)."""

    def __str__(self) -> str:
        return "_"


@dataclass
class PatVar(Pattern):
    """Variable binding pattern."""
    name: str = ""

    def __str__(self) -> str:
        return self.name


@dataclass
class PatConstructor(Pattern):
    """Constructor pattern (e.g., Ok(x), Err(e))."""
    constructor: str = ""
    patterns: List[Pattern] = field(default_factory=list)

    def __str__(self) -> str:
        if self.patterns:
            return f"{self.constructor}({', '.join(str(p) for p in self.patterns)})"
        return self.constructor


@dataclass
class PatLiteral(Pattern):
    """Literal pattern."""
    literal: Literal = None

    def __str__(self) -> str:
        return str(self.literal)


@dataclass
class IfThenElse(Expr):
    """If-then-else expression."""
    condition: Optional[Expr] = None
    then_expr: Optional[Expr] = None
    else_expr: Optional[Expr] = None

    def __str__(self) -> str:
        return f"if {self.condition} then {self.then_expr} else {self.else_expr}"


@dataclass
class LetBinding(Expr):
    """Let binding (let x : type = value in expr)."""
    var: str = ""
    var_type: Optional[SailTypeAnnotation] = None
    value: Optional[Expr] = None
    body: Optional[Expr] = None

    def __str__(self) -> str:
        type_str = f" : {self.var_type}" if self.var_type else ""
        return f"let {self.var}{type_str} = {self.value} in {self.body}"


@dataclass
class FunctionCall(Expr):
    """Function call."""
    func_name: str = ""
    args: List[Expr] = field(default_factory=list)

    def __str__(self) -> str:
        args_str = ", ".join(str(arg) for arg in self.args)
        return f"{self.func_name}({args_str})"


@dataclass
class MethodCall(Expr):
    """Method call on an object."""
    obj: Optional[Expr] = None
    method: str = ""
    args: List[Expr] = field(default_factory=list)

    def __str__(self) -> str:
        args_str = ", ".join(str(arg) for arg in self.args)
        return f"{self.obj}.{self.method}({args_str})"


@dataclass
class Assignment(Expr):
    """Assignment statement."""
    target: Optional[Var] = None
    value: Optional[Expr] = None

    def __str__(self) -> str:
        return f"{self.target} = {self.value}"


@dataclass
class Block(Expr):
    """Block expression with multiple statements."""
    stmts: List[Expr] = field(default_factory=list)
    result: Optional[Expr] = None

    def __str__(self) -> str:
        stmts_str = ";\n  ".join(str(s) for s in self.stmts)
        if self.result:
            return f"{{\n  {stmts_str};\n  {self.result}\n}}"
        return f"{{\n  {stmts_str}\n}}"


@dataclass
class Unit(Expr):
    """Unit value ()."""

    def __str__(self) -> str:
        return "()"


@dataclass
class InstructionDef:
    """Definition of a RISC-V instruction."""
    name: str = ""  # Internal type name (e.g., "STORE", "MRET")
    mnemonic: str = ""  # Assembly mnemonic (e.g., "sw", "mret")
    mnemonics: List[str] = field(default_factory=list)  # All possible mnemonics (for parametric instructions)
    fields: List[InstructionField] = field(default_factory=list)
    encoding: Optional[EncodingDef] = None
    execute: Optional[Expr] = None
    assembly: Optional[MappingDef] = None
    param_names: List[str] = field(default_factory=list)  # Parameter names from execute clause

    def get_mnemonics(self) -> List[str]:
        """Get all possible assembly mnemonics for this instruction."""
        if self.mnemonics:
            return self.mnemonics
        if self.mnemonic:
            return [self.mnemonic]
        return [self.name]

    def __str__(self) -> str:
        mnems = ", ".join(self.get_mnemonics())
        return f"Instruction({self.name}, mnemonics=[{mnems}], fields={len(self.fields)})"


@dataclass
class InstructionField:
    """Field of an instruction (e.g., imm, rs1, rs2)."""
    name: str = ""
    type_name: str = ""
    bit_width: Optional[int] = None


@dataclass
class EncodingDef:
    """Instruction binary encoding definition."""
    pattern: str = ""  # e.g., "imm[11..5] @ rs2 @ rs1 @ 0b010 @ imm[4..0] @ 0b0100011"
    opcode: str = ""   # e.g., "0b0100011" for STORE


@dataclass
class MappingDef:
    """Assembly mapping definition."""
    pattern: str = ""  # e.g., "sw {imm}({rs1}), {rs2}"


@dataclass
class SailModule:
    """Parsed Sail module."""
    filename: str = ""
    instructions: Dict[str, InstructionDef] = field(default_factory=dict)
    functions: Dict[str, Expr] = field(default_factory=dict)
    types: Dict[str, Any] = field(default_factory=dict)
    mappings: List[str] = field(default_factory=list)
