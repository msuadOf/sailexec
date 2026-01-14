"""
Sail source code parser for extracting RISC-V instruction definitions.
"""

from __future__ import annotations
import re
from pathlib import Path
from typing import Dict, List, Optional, Tuple, Set
from .ast import (
    Expr, Literal, Var, BinOp, UnOp, SignExtend, ZeroExtend,
    Slice, Concat, Cast, FunctionCall, IfThenElse, LetBinding,
    Block, Unit, Match, MatchArm, PatWildcard, PatVar,
    PatConstructor, PatLiteral, InstructionDef, InstructionField,
    EncodingDef, MappingDef, SailModule, Position, RegRead,
    SailType, SailTypeAnnotation, FieldAccess, TupleIndex,
    Assignment,
)


class SailParseError(Exception):
    """Exception raised when parsing fails."""
    pass


class SailParser:
    """Parser for Sail source files."""

    # Regex patterns for parsing
    # Match both "MRET : unit" and "STORE : (bits(12), regidx, ...)"
    # Note: Need to handle nested parentheses, so we use a simpler pattern
    UNION_CLAUSE_RE = re.compile(
        r'union\s+clause\s+instruction\s*=\s*(\w+)\s*:\s*(.+)'
    )
    ENCDEC_CLAUSE_RE = re.compile(
        r'mapping\s+clause\s+encdec\s*=\s*(\w+)\s*\(([^)]+)\)\s*<->\s*(.+)'
    )
    EXECUTE_CLAUSE_RE = re.compile(
        r'function\s+clause\s+execute\s+(\w+)\s*\(([^)]+)\)\s*=\s*(\{?.*?\})?',
        re.DOTALL
    )
    ASSEMBLY_MAPPING_RE = re.compile(
        r'mapping\s+clause\s+assembly\s*=\s*(\w+)\s*\(([^)]*)\)\s*<->\s*(.+?)(?=\n\n|mapping|union|$)',
        re.MULTILINE | re.DOTALL
    )
    ASSERT_RE = re.compile(r'assert\s*\(([^)]+)\)')
    LET_RE = re.compile(r'let\s+(\w+)\s*(?::\s*([^=]+?))?\s*=')
    # Pattern for let bindings (semicolon already stripped by _split_by_semicolon)
    LET_SEMI_RE = re.compile(r'let\s+(\w+)\s*(?::\s*([^=]+?))?\s*=\s*(.+)')

    # Bitvector literal patterns
    BITVEC_RE = re.compile(r'0b([01]+)(?:_(\d+))?')
    HEX_RE = re.compile(r'0x([0-9a-fA-F]+)(?:_(\d+))?')

    # Operation patterns
    BINOP_RE = re.compile(r'^(.+?)\s*(==|!=|<=|>=|<|>|&|\||\^|<<|>>|\\+\\+|--|\*|/)\s*(.+)$')
    EXTZ_RE = re.compile(r'zero_extend\s*\((.+?),\s*(\d+)\)')
    SEXT_RE = re.compile(r'sign_extend\s*\((.+?),\s*(\d+)\)')
    SLICE_RE = re.compile(r'(.+?)\s*\[\s*(\d+)\s*\.\.\s*(\d+)\s*\]')
    CONCAT_RE = re.compile(r'(.+?)\s*@\s*(.+)$')
    IF_RE = re.compile(r'if\s+(.+?)\s+then\s+(.+?)\s+else\s+(.+?)(?=\s+else|\s*[,;}])', re.DOTALL)
    MATCH_RE = re.compile(r'match\s+(.+?)\s*\{(.+?)\}', re.DOTALL)
    CALL_RE = re.compile(r'(\w+)\s*\(')  # 只匹配函数名和左括号，参数需要手动解析
    X_READ_RE = re.compile(r'X\s*\(\s*(\w+)\s*\)')
    F_READ_RE = re.compile(r'F\s*\(\s*(\w+)\s*\)')
    V_READ_RE = re.compile(r'V\s*\(\s*(\w+)\s*\)')

    def __init__(self, sail_dir: Optional[str] = None):
        """Initialize parser.

        Args:
            sail_dir: Base directory for sail source files.
        """
        self.sail_dir = Path(sail_dir) if sail_dir else Path("sail-riscv/model")
        self.extensions = ["I", "M", "A", "FD", "V", "B", "K", "C"]

    def _strip_comments(self, s: str) -> str:
        """Remove Sail comments (// to end of line)."""
        lines = []
        for line in s.split('\n'):
            # Find // that's not inside a string
            in_string = False
            quote_char = None
            i = 0
            while i < len(line):
                c = line[i]
                if c in ('"', "'") and (i == 0 or line[i-1] != '\\'):
                    if not in_string:
                        in_string = True
                        quote_char = c
                    elif c == quote_char:
                        in_string = False
                elif c == '/' and i + 1 < len(line) and line[i+1] == '/' and not in_string:
                    # Found comment start
                    line = line[:i]
                    break
                i += 1
            lines.append(line)
        return '\n'.join(lines)

    def parse_file(self, filename: str) -> SailModule:
        """Parse a single sail source file.

        Args:
            filename: Path to the sail file.

        Returns:
            Parsed SailModule.
        """
        filepath = self.sail_dir / filename
        if not filepath.exists():
            filepath = Path(filename)

        if not filepath.exists():
            raise SailParseError(f"File not found: {filename}")

        content = filepath.read_text()
        return self.parse_content(content, str(filepath))

    def parse_content(self, content: str, filename: str = "<string>") -> SailModule:
        """Parse sail source content.

        Args:
            content: Sail source code.
            filename: Source filename for error messages.

        Returns:
            Parsed SailModule.
        """
        module = SailModule(filename=filename)
        lines = content.split('\n')

        # Extract instruction definitions
        self._extract_union_clauses(content, module)
        self._extract_encdec_clauses(content, module)
        self._extract_execute_clauses(content, module)
        self._extract_assembly_mappings(content, module)

        return module

    def _extract_union_clauses(self, content: str, module: SailModule):
        """Extract union clause instruction definitions."""
        for match in self.UNION_CLAUSE_RE.finditer(content):
            instr_name = match.group(1)
            fields_part = match.group(2).strip()

            # Check if it's a parenthesized tuple or a simple type
            if fields_part.startswith('('):
                # Find matching closing paren (handling nested parens)
                fields_str = self._extract_paren_content(fields_part)
                fields = self._parse_instruction_fields(fields_str)
            else:
                # Simple type like "unit" - no fields
                fields = []

            instr = InstructionDef(
                name=instr_name,
                mnemonic=instr_name.lower(),
                fields=fields
            )
            module.instructions[instr_name] = instr

    def _extract_paren_content(self, s: str) -> str:
        """Extract content from first set of matching parentheses."""
        if not s.startswith('('):
            return s

        depth = 0
        result = []
        for c in s:
            if c == '(':
                depth += 1
                if depth > 1:
                    result.append(c)
            elif c == ')':
                depth -= 1
                if depth == 0:
                    break
                result.append(c)
            else:
                if depth > 0:
                    result.append(c)

        return ''.join(result)

    def _parse_instruction_fields(self, fields_str: str) -> List[InstructionField]:
        """Parse instruction field definitions, handling nested parentheses."""
        fields = []

        # Smart split that respects parentheses
        parts = self._split_by_comma_parens(fields_str)

        for part in parts:
            part = part.strip()
            if not part:
                continue

            # Handle "field_name : type" format
            if ':' in part:
                field_name, type_part = [p.strip() for p in part.split(':', 1)]
                type_part = type_part.strip()
            else:
                # For "type only" format like "bits(12)" or "regidx"
                # Generate a name based on the type
                if 'bits(' in part:
                    field_name = f"imm{len(fields)}"
                elif 'regidx' in part:
                    field_name = f"reg{len(fields)}"
                elif 'word_width' in part:
                    field_name = f"width{len(fields)}"
                elif 'bool' in part:
                    field_name = f"flag{len(fields)}"
                else:
                    field_name = f"field{len(fields)}"
                type_part = part

            # Extract bit width from type
            if 'bits' in type_part:
                match = re.search(r'bits\((\d+)\)', type_part)
                width = int(match.group(1)) if match else None
            elif 'regidx' in type_part or 'fregidx' in type_part:
                width = 5
            elif 'word_width' in type_part:
                width = 3
            elif 'bool' in type_part:
                width = 1
            else:
                width = None

            fields.append(InstructionField(
                name=field_name,
                type_name=type_part,
                bit_width=width
            ))

        return fields

    def _split_by_comma_parens(self, s: str) -> List[str]:
        """Split by comma, respecting parentheses (both round and angle)."""
        result = []
        current = ""
        depth = 0
        i = 0

        while i < len(s):
            c = s[i]

            if c in '(<':
                depth += 1
                current += c
            elif c in ')>':
                depth -= 1
                current += c
            elif c == ',' and depth == 0:
                result.append(current)
                current = ""
            else:
                current += c
            i += 1

        if current.strip():
            result.append(current)

        return result

    def _extract_encdec_clauses(self, content: str, module: SailModule):
        """Extract encoding/decoding clauses."""
        for match in self.ENCDEC_CLAUSE_RE.finditer(content):
            instr_name = match.group(1)
            params_str = match.group(2).strip()
            pattern = match.group(3).strip()

            if instr_name in module.instructions:
                instr = module.instructions[instr_name]
                instr.encoding = EncodingDef(
                    pattern=pattern,
                    opcode=self._extract_opcode(pattern)
                )

    def _extract_opcode(self, pattern: str) -> str:
        """Extract the opcode bits from encoding pattern."""
        # The opcode is typically the last part of the pattern
        parts = pattern.split()
        for part in reversed(parts):
            if '0b' in part or '0x' in part:
                return part
        return ""

    def _extract_execute_clauses(self, content: str, module: SailModule):
        """Extract execute clause function bodies."""
        # Find function clause execute patterns
        pattern = r'function\s+clause\s+execute\s+(\w+)\s*\(([^)]*)\)\s*=\s*\{'

        for match in re.finditer(pattern, content):
            # 找到左花括号位置
            left_brace_pos = match.end() - 1
            instr_name = match.group(1)
            params_str = match.group(2).strip()

            # 手动提取包括外层花括号的完整内容（处理嵌套花括号）
            brace_depth = 1  # 从第一个左花括号开始
            right_brace_pos = left_brace_pos + 1
            while right_brace_pos < len(content):
                c = content[right_brace_pos]
                if c == '{':
                    brace_depth += 1
                elif c == '}':
                    brace_depth -= 1
                    if brace_depth == 0:
                        break
                right_brace_pos += 1

            # 提取完整的花括号内容（包括 { 和 }），然后交给 _parse_expr 处理
            full_body_str = content[left_brace_pos:right_brace_pos+1]

            if instr_name in module.instructions:
                instr = module.instructions[instr_name]
                # Strip comments before parsing
                full_body_str = self._strip_comments(full_body_str)
                instr.execute = self._parse_expr(full_body_str)

                # Map parameter names to field indices
                # This connects execute clause parameters to instruction fields
                if params_str:
                    param_names = [p.strip() for p in params_str.split(',') if p.strip()]
                    instr.param_names = param_names

    def _extract_assembly_mappings(self, content: str, module: SailModule):
        """Extract assembly mnemonic mappings."""
        for match in self.ASSEMBLY_MAPPING_RE.finditer(content):
            instr_name = match.group(1)
            # group(2) is params, group(3) is the assembly pattern expression
            assembly_expr = match.group(3).strip()

            if instr_name in module.instructions:
                instr = module.instructions[instr_name]
                instr.assembly = MappingDef(pattern=assembly_expr)

                # Extract actual mnemonic(s) from the assembly pattern
                mnemonics = self._parse_mnemonics_from_assembly(assembly_expr, instr)
                if mnemonics:
                    instr.mnemonics = mnemonics
                    # Set primary mnemonic
                    instr.mnemonic = mnemonics[0] if len(mnemonics) == 1 else mnemonics[0]
                else:
                    # Fallback to internal name (lowercased)
                    instr.mnemonic = instr.name.lower()

    def _parse_mnemonics_from_assembly(self, pattern: str, instr: InstructionDef) -> List[str]:
        """Extract actual assembly mnemonics from assembly pattern.

        Examples:
            "jal" ^ spc() ^ ... -> ["jal"]
            "s" ^ width_mnemonic(width) ^ ... -> ["sb", "sh", "sw", "sd"]
            btype_mnemonic(op) ^ ... -> ["beq", "bne", "blt", "bge", "bltu", "bgeu"]
        """
        # Check for parametric patterns first (before simple string matching)

        # Pattern: Function call that generates mnemonics
        # btype_mnemonic(op) -> beq, bne, blt, bge, bltu, bgeu
        if 'btype_mnemonic' in pattern:
            return ['beq', 'bne', 'blt', 'bge', 'bltu', 'bgeu']

        # Pattern: width-based mnemonic generation
        # "s" ^ width_mnemonic(width) -> sb, sh, sw, sd
        # "l" ^ width_mnemonic(width) -> lb, lh, lw, ld (and unsigned variants)
        if 'width_mnemonic' in pattern:
            # Extract the prefix character
            if '"s"' in pattern:
                return self._generate_width_based_mnemonics('s', unsigned=False)
            elif '"l"' in pattern:
                return self._generate_width_based_mnemonics('l', unsigned=True)

        # Pattern: Other function-based mnemonics
        # utype_mnemonic(op) -> lui, auipc
        if 'utype_mnemonic' in pattern:
            return ['lui', 'auipc']

        # itype_mnemonic(op) -> addi, slti, sltiu, andi, ori, xori, slli, srli, srai
        if 'itype_mnemonic' in pattern:
            return ['addi', 'slti', 'sltiu', 'andi', 'ori', 'xori', 'slli', 'srli', 'srai']

        # rtype_mnemonic(op) -> add, sub, sll, slt, sltu, xor, srl, sra, and, or
        if 'rtype_mnemonic' in pattern or 'shift_mnemonic' in pattern:
            return ['add', 'sub', 'sll', 'slt', 'sltu', 'xor', 'srl', 'sra', 'and', 'or',
                    'slli', 'srli', 'srai', 'addw', 'subw', 'sllw', 'srlw', 'sraw']

        # Pattern: Simple string literal at the start: "jal" ^ ...
        if pattern.startswith('"'):
            end = pattern.find('"', 1)
            if end > 1:
                literal = pattern[1:end]
                # Only return if it's a complete mnemonic (multi-character word)
                # Single characters like "s" or "l" are prefixes, not complete mnemonics
                if literal and len(literal) > 1 and literal.isalpha():
                    return [literal]

        # Fallback: Try to extract any quoted string
        import re
        match = re.search(r'"([a-zA-Z]{2,})"', pattern)  # At least 2 chars
        if match:
            mnemonic = match.group(1)
            return [mnemonic]

        return []

    def _generate_width_based_mnemonics(self, prefix: str, unsigned: bool = False) -> List[str]:
        """Generate mnemonics based on memory access width.

        Args:
            prefix: "s" for store, "l" for load
            unsigned: whether to include unsigned variants (for loads)

        Returns:
            List of mnemonics like ["lb", "lh", "lw", "ld", "lbu", "lhu", "lwu"]
        """
        width_suffixes = ['b', 'h', 'w', 'd']  # byte, halfword, word, doubleword
        mnemonics = []

        for suffix in width_suffixes:
            mnemonics.append(f"{prefix}{suffix}")
            if unsigned and prefix == 'l' and suffix in ['b', 'h', 'w']:
                mnemonics.append(f"{prefix}{suffix}u")

        return mnemonics

    def _parse_if_then_else(self, expr_str: str) -> Optional[IfThenElse]:
        """Parse if-then-else expression, handling nested if-then-else.

        Args:
            expr_str: Expression string starting with 'if'

        Returns:
            IfThenElse expression or None if parsing fails
        """
        expr_str = expr_str.strip()

        # Check if it starts with 'if'
        if not expr_str.startswith('if'):
            return None

        # Find 'then' keyword
        then_pos = self._find_keyword(expr_str, 'then', 2)
        if then_pos == -1:
            return None

        condition_str = expr_str[2:then_pos].strip()

        # Find 'else' keyword
        else_pos = self._find_keyword(expr_str, 'else', then_pos + 4)
        if else_pos == -1:
            return None

        then_str = expr_str[then_pos + 4:else_pos].strip()
        else_str = expr_str[else_pos + 4:].strip()

        # Check if else part starts with another 'if' (nested if-then-else)
        if else_str.strip().startswith('if'):
            # Recursively parse the nested if-then-else
            else_expr = self._parse_if_then_else(else_str)
            if else_expr is None:
                # Fallback to regular parsing
                else_expr = self._parse_expr(else_str)
        else:
            else_expr = self._parse_expr(else_str)

        return IfThenElse(
            condition=self._parse_expr(condition_str),
            then_expr=self._parse_expr(then_str),
            else_expr=else_expr
        )

    def _find_keyword(self, s: str, keyword: str, start: int = 0) -> int:
        """Find a keyword in a string, skipping matches inside parentheses and braces.

        Args:
            s: String to search
            keyword: Keyword to find
            start: Starting position

        Returns:
            Position of keyword or -1 if not found
        """
        keyword = keyword.strip()
        i = start
        paren_depth = 0
        brace_depth = 0

        while i < len(s):
            c = s[i]

            # Track parentheses depth
            if c == '(':
                paren_depth += 1
            elif c == ')':
                paren_depth -= 1

            # Track braces depth (important for nested if-then-else in blocks)
            if c == '{':
                brace_depth += 1
            elif c == '}':
                brace_depth -= 1

            # Check for keyword match (only when not inside parentheses or braces)
            if paren_depth == 0 and brace_depth == 0 and s[i:i+len(keyword)] == keyword:
                # Check if it's a whole word (not part of a larger identifier)
                before_ok = (i == 0 or not s[i-1].isalnum() and s[i-1] != '_')
                after_ok = (i + len(keyword) >= len(s) or
                           not s[i + len(keyword)].isalnum() and s[i + len(keyword)] != '_')

                if before_ok and after_ok:
                    return i

            i += 1

        return -1

    def _parse_expr(self, expr_str: str) -> Expr:
        """Parse a sail expression."""
        expr_str = expr_str.strip()

        # Skip empty strings
        if not expr_str:
            return Unit()

        # Handle block expressions
        if expr_str.startswith('{') and expr_str.endswith('}'):
            return self._parse_block(expr_str[1:-1])

        # Handle if-then-else (check before other patterns)
        if expr_str.startswith('if'):
            result = self._parse_if_then_else(expr_str)
            if result:
                return result

        # Handle match expressions
        match_match = self.MATCH_RE.search(expr_str)
        if match_match:
            return self._parse_match(match_match.group(1), match_match.group(2))

        # Handle let bindings with semicolon (Sail style)
        let_semi_match = self.LET_SEMI_RE.match(expr_str)
        if let_semi_match:
            var_name = let_semi_match.group(1)
            type_str = let_semi_match.group(2).strip() if let_semi_match.group(2) else None
            value_str = let_semi_match.group(3).strip()

            # For block statements, let binding with semicolon has no body
            # The body is the next statement in the block
            return LetBinding(
                var=var_name,
                var_type=SailTypeAnnotation(type_name=type_str) if type_str else None,
                value=self._parse_expr(value_str),
                body=Unit()  # Body is handled by block structure
            )

        # Handle let bindings with 'in' (OCaml-style)
        let_match = self.LET_RE.search(expr_str)
        if let_match and ';' not in expr_str[:let_match.end()]:
            var_name = let_match.group(1)
            type_str = let_match.group(2).strip() if let_match.group(2) else None
            # Find the value expression (up to 'in')
            value_end = expr_str.find('in', let_match.end())
            if value_end > let_match.end():
                value_str = expr_str[let_match.end():value_end].strip()
                body_str = expr_str[value_end+2:].strip()
                return LetBinding(
                    var=var_name,
                    var_type=SailTypeAnnotation(type_name=type_str) if type_str else None,
                    value=self._parse_expr(value_str),
                    body=self._parse_expr(body_str)
                )

        # Handle assignments (let with semicolon)
        if '=' in expr_str and ';' not in expr_str:
            parts = expr_str.split('=', 1)
            if len(parts) == 2:
                target = parts[0].strip()
                value = parts[1].strip()
                if target.isidentifier():
                    return Assignment(
                        target=Var(name=target),
                        value=self._parse_expr(value)
                    )

        # Handle register reads (before function calls, since X(...) looks like a call)
        x_match = self.X_READ_RE.match(expr_str)
        if x_match:
            return RegRead(reg_type="X", reg_idx=Var(name=x_match.group(1)))

        f_match = self.F_READ_RE.match(expr_str)
        if f_match:
            return RegRead(reg_type="F", reg_idx=Var(name=f_match.group(1)))

        v_match = self.V_READ_RE.match(expr_str)
        if v_match:
            return RegRead(reg_type="V", reg_idx=Var(name=v_match.group(1)))

        # Handle function calls (after register reads)
        call_match = self.CALL_RE.match(expr_str)
        if call_match and not self._is_keyword(call_match.group(1)):
            func_name = call_match.group(1)
            # 提取括号内的参数，需要正确处理嵌套括号
            open_paren_pos = call_match.end() - 1  # 左括号位置
            if open_paren_pos < len(expr_str) and expr_str[open_paren_pos] == '(':
                # 找到匹配的右括号
                paren_depth = 1
                close_paren_pos = open_paren_pos + 1
                while close_paren_pos < len(expr_str) and paren_depth > 0:
                    c = expr_str[close_paren_pos]
                    if c == '(':
                        paren_depth += 1
                    elif c == ')':
                        paren_depth -= 1
                    close_paren_pos += 1
                if paren_depth == 0:
                    args_str = expr_str[open_paren_pos + 1:close_paren_pos - 1].strip()
                    # 使用 _split_by_comma_parens 来正确分割参数
                    args = [self._parse_expr(a.strip()) for a in self._split_by_comma_parens(args_str) if a.strip()]
                    return FunctionCall(func_name=func_name, args=args)

        # Handle sign_extend
        sext_match = self.SEXT_RE.match(expr_str)
        if sext_match:
            return SignExtend(
                expr=self._parse_expr(sext_match.group(1)),
                target_width=int(sext_match.group(2))
            )

        # Handle zero_extend
        extz_match = self.EXTZ_RE.match(expr_str)
        if extz_match:
            return ZeroExtend(
                expr=self._parse_expr(extz_match.group(1)),
                target_width=int(extz_match.group(2))
            )

        # Handle bit slicing
        slice_match = self.SLICE_RE.match(expr_str)
        if slice_match:
            return Slice(
                expr=self._parse_expr(slice_match.group(1)),
                hi=int(slice_match.group(2)),
                lo=int(slice_match.group(3))
            )

        # Handle binary operations (from inside out)
        binop = self._parse_binary_ops(expr_str)
        if binop:
            return binop

        # Handle literals
        lit = self._parse_literal(expr_str)
        if lit:
            return lit

        # Handle variables
        if expr_str.isidentifier():
            return Var(name=expr_str)

        # Handle unit
        if expr_str == '()' or expr_str == 'RETIRE_SUCCESS' or expr_str == 'RETIRE_FAIL':
            return Unit()

        # Fallback: return as unknown expression
        return Var(name=expr_str)

    def _is_keyword(self, word: str) -> bool:
        """Check if word is a Sail keyword."""
        keywords = {
            'if', 'then', 'else', 'match', 'let', 'in', 'struct', 'union',
            'type', 'val', 'function', 'mapping', 'assert', 'true', 'false',
            'bits', 'int', 'bool', 'unit', 'regidx', 'word_width'
        }
        return word in keywords

    def _parse_binary_ops(self, expr_str: str) -> Optional[BinOp]:
        """Parse binary operations, respecting precedence."""
        # Priority: comparison, bitwise, shift, arithmetic, concat
        # Lower priority number = higher precedence

        priorities = [
            ('==', '!='),  # Comparison
            ('<=', '>=', '<', '>'),  # Relational
            ('&',),  # Bitwise AND
            ('^',),  # Bitwise XOR
            ('|',),  # Bitwise OR
            ('<<', '>>'),  # Shifts
            ('+', '-'),  # Arithmetic
            ('*', '/'),  # Multiplicative
            ('@',),  # Concat
        ]

        for ops in priorities:
            pattern = '|'.join(re.escape(op) for op in ops)
            matches = list(re.finditer(f'({pattern})', expr_str))

            if not matches:
                continue

            # Find the rightmost operator at this precedence level
            # (for left associativity in most cases)
            for match in reversed(matches):
                op = match.group(1)
                pos = match.start()

                left = expr_str[:pos].strip()
                right = expr_str[match.end():].strip()

                # Try to find matching parentheses
                left_paren = left.rfind('(')
                right_paren = left.rfind(')')
                if left_paren > right_paren:
                    continue  # Unbalanced parens, skip

                left_expr = self._parse_expr(left)
                right_expr = self._parse_expr(right)

                return BinOp(op=op, left=left_expr, right=right_expr)

        return None

    def _parse_literal(self, expr_str: str) -> Optional[Literal]:
        """Parse a literal value."""
        # Binary literal
        match = self.BITVEC_RE.match(expr_str)
        if match:
            value = int(match.group(1), 2)
            width = int(match.group(2)) if match.group(2) else None
            return Literal(value=value, width=width)

        # Hex literal
        match = self.HEX_RE.match(expr_str)
        if match:
            value = int(match.group(1), 16)
            width = int(match.group(2)) if match.group(2) else None
            return Literal(value=value, width=width)

        # Decimal literal
        if expr_str.isdigit():
            return Literal(value=int(expr_str))

        # Boolean literals
        if expr_str == 'true':
            return Literal(value=1)
        if expr_str == 'false':
            return Literal(value=0)

        return None

    def _parse_block(self, block_str: str) -> Block:
        """Parse a block expression."""
        stmts = []
        result = None

        # Split by semicolons, handling nested braces
        parts = self._split_by_semicolon(block_str)

        for i, part in enumerate(parts):
            part = part.strip()
            if not part:
                continue

            # Check if this is the last statement (result)
            if i == len(parts) - 1:
                result = self._parse_expr(part)
            else:
                stmts.append(self._parse_expr(part))

        return Block(stmts=stmts, result=result)

    def _split_by_semicolon(self, s: str) -> List[str]:
        """Split by semicolon, handling nested braces and parentheses."""
        result = []
        current = ""
        brace_depth = 0
        paren_depth = 0

        for char in s:
            if char == '{':
                brace_depth += 1
            elif char == '}':
                brace_depth -= 1
            elif char == '(':
                paren_depth += 1
            elif char == ')':
                paren_depth -= 1
            elif char == ';' and brace_depth == 0 and paren_depth == 0:
                result.append(current)
                current = ""
                continue
            current += char

        if current.strip():
            result.append(current)

        return result

    def _parse_match(self, expr_str: str, arms_str: str) -> Match:
        """Parse a match expression."""
        expr = self._parse_expr(expr_str)

        arms = []
        # Split arms by '|'
        arm_parts = arms_str.split('|')
        for arm in arm_parts:
            arm = arm.strip()
            if not arm:
                continue

            # Parse "pattern => expr"
            if '=>' in arm:
                pattern_str, expr_str = [a.strip() for a in arm.split('=>', 1)]
                pattern = self._parse_pattern(pattern_str)
                arms.append(MatchArm(pattern=pattern, expr=self._parse_expr(expr_str)))

        return Match(expr=expr, arms=arms)

    def _parse_pattern(self, pattern_str: str) -> PatWildcard:
        """Parse a pattern (simplified)."""
        pattern_str = pattern_str.strip()

        if pattern_str == '_':
            return PatWildcard()
        if pattern_str.isidentifier():
            return PatVar(name=pattern_str)

        # Constructor pattern like "Ok(_)" or "Err(e)"
        if '(' in pattern_str:
            constructor = pattern_str[:pattern_str.index('(')]
            inner = pattern_str[pattern_str.index('(')+1:pattern_str.rindex(')')]
            if inner == '_':
                return PatConstructor(constructor=constructor)
            else:
                return PatConstructor(
                    constructor=constructor,
                    patterns=[self._parse_pattern(inner)]
                )

        return PatWildcard()

    def parse_instruction(self, instr_name: str) -> InstructionDef:
        """Parse a specific instruction by name or mnemonic.

        Args:
            instr_name: Name or mnemonic of the instruction (e.g., "sw", "mret", "STORE").

        Returns:
            InstructionDef with parsed execute clause.

        Raises:
            SailParseError: If instruction not found.
        """
        # Build a mapping of all instructions first
        all_instructions = self._build_instruction_map()

        # Try exact match on internal name first
        if instr_name in all_instructions:
            return all_instructions[instr_name]

        # Try case-insensitive match
        instr_lower = instr_name.lower()
        for name, instr in all_instructions.items():
            if name.lower() == instr_lower:
                return instr

        # Try mnemonic match
        for name, instr in all_instructions.items():
            if instr_lower in [m.lower() for m in instr.get_mnemonics()]:
                return instr

        raise SailParseError(f"Instruction not found: {instr_name}")

    def _build_instruction_map(self) -> Dict[str, InstructionDef]:
        """Build a complete map of all instructions."""
        instructions = {}

        # Parse base instructions
        base_file = self.sail_dir / "extensions" / "I" / "base_insts.sail"
        if base_file.exists():
            module = self.parse_file(str(base_file))
            instructions.update(module.instructions)

        # Parse extension instructions
        for ext in self.extensions:
            ext_file = self.sail_dir / "extensions" / ext / f"{ext.lower()}_insts.sail"
            if ext_file.exists():
                module = self.parse_file(str(ext_file))
                for name, instr in module.instructions.items():
                    if name not in instructions:  # Don't override existing
                        instructions[name] = instr

        # Try main riscv.sail
        main_file = self.sail_dir / "riscv.sail"
        if main_file.exists():
            module = self.parse_file(str(main_file))
            for name, instr in module.instructions.items():
                if name not in instructions:
                    instructions[name] = instr

        return instructions

    def list_instructions(self) -> List[str]:
        """List all assembly mnemonics found in the sail sources."""
        all_instructions = self._build_instruction_map()
        mnemonics = []

        # Collect all unique mnemonics
        for instr in all_instructions.values():
            for m in instr.get_mnemonics():
                if m not in mnemonics:
                    mnemonics.append(m)

        return sorted(mnemonics)

    def list_instructions_internal(self) -> List[str]:
        """List all internal instruction names (for debugging)."""
        all_instructions = self._build_instruction_map()
        return sorted(all_instructions.keys())
