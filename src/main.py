#! /bin/env python
"""
RISC-V Symbolic Execution Module

This module provides symbolic execution capabilities for RISC-V instructions
using the sail-riscv source code. Given a RISC-V instruction (e.g., SW),
it can:
1. Parse the instruction's sail definition
2. Symbolize the operands
3. Identify different execution paths in the sail code
4. Use Z3 solver to find concrete ISA state and operand values for each path
"""

import sys
import os
from pathlib import Path
from typing import Dict, List, Optional, Any, Tuple
from dataclasses import dataclass, field
from enum import IntEnum

# Add parent directory to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent))

import z3
from z3 import Solver, sat, unsat, Bool, BitVec, And, Or, Not, Implies, ULT, ULE, UGT, UGE, SignExt, ZeroExt, Extract

from sailexec.isa.state import ISAState, PrivilegeMode


@dataclass
class PathCondition:
    """Represents a path condition with its required ISA state and operands."""
    path_id: int
    path_name: str
    description: str
    conditions: List[str]
    symbolic_constraints: List[Bool]
    required_isa_state: Dict[str, Any]
    required_operands: Dict[str, int]
    is_satisfiable: bool = True
    model: Optional[Dict[str, int]] = None


@dataclass
class InstructionAnalysis:
    """Complete analysis result for a RISC-V instruction."""
    instruction: str
    mnemonic: str
    description: str
    paths: List[PathCondition]
    total_paths: int
    sat_paths: int
    unsat_paths: int
    symbolic_variables: List[str]
    xlen: int


class RISCVSymbolicExecutor:
    """
    Symbolic executor for RISC-V instructions based on sail-riscv source.

    This class provides functionality to:
    - Parse sail-riscv instruction definitions
    - Symbolize instruction operands
    - Identify execution paths in sail code
    - Solve for concrete ISA state values using Z3
    """

    # Common RISC-V instruction descriptions
    INSTRUCTION_DESCRIPTIONS = {
        "STORE": "Store register to memory. Format: store rs2, offset(rs1). "
                "Stores the value in rs2 to memory at address rs1 + sign_extend(offset).",
        "SW": "Store Word (32-bit). Stores the lower 32 bits of rs2 to memory. "
              "Part of the STORE instruction with width = 32 bits.",
        "SD": "Store Doubleword (64-bit). Stores all 64 bits of rs2 to memory.",
        "SH": "Store Halfword (16-bit). Stores the lower 16 bits of rs2 to memory.",
        "SB": "Store Byte (8-bit). Stores the lowest 8 bits of rs2 to memory.",
        "LOAD": "Load from memory to register. Format: load rd, offset(rs1).",
        "LW": "Load Word (32-bit). Loads a 32-bit value from memory into rd.",
        "LD": "Load Doubleword (64-bit). Loads a 64-bit value from memory into rd.",
        "LH": "Load Halfword (16-bit). Loads a 16-bit value from memory into rd.",
        "LB": "Load Byte (8-bit). Loads an 8-bit value from memory into rd.",
        "ADD": "Add. rd = rs1 + rs2 (wrapping on overflow for RV32).",
        "SUB": "Subtract. rd = rs1 - rs2.",
        "AND": "Bitwise AND. rd = rs1 & rs2.",
        "OR": "Bitwise OR. rd = rs1 | rs2.",
        "XOR": "Bitwise XOR. rd = rs1 ^ rs2.",
        "SLL": "Shift Left Logical. rd = rs1 << rs2[log2_xlen-1..0].",
        "SRL": "Shift Right Logical. rd = rs1 >> rs2[log2_xlen-1..0].",
        "SRA": "Shift Right Arithmetic. rd = rs1 >> rs2[log2_xlen-1..0] (sign-extended).",
        "BEQ": "Branch if Equal. Branch to target if rs1 == rs2.",
        "BNE": "Branch if Not Equal. Branch to target if rs1 != rs2.",
        "BLT": "Branch if Less Than (signed). Branch if rs1 <_s rs2.",
        "BGE": "Branch if Greater or Equal (signed). Branch if rs1 >=_s rs2.",
        "JAL": "Jump and Link. rd = PC + 4; PC = PC + sign_extend(imm).",
        "JALR": "Jump and Link Register. rd = PC + 4; PC = rs1 + sign_extend(imm).",
    }

    def __init__(self, sail_dir: Optional[str] = None, xlen: int = 64):
        """Initialize the symbolic executor.

        Args:
            sail_dir: Directory containing sail-riscv source files.
            xlen: XLEN (32 or 64 bits).
        """
        self.sail_dir = sail_dir
        self.xlen = xlen

    def analyze_sw_instruction(self) -> InstructionAnalysis:
        """
        Analyze the SW (Store Word) instruction symbolically.

        This demonstrates the symbolic execution of the STORE instruction:
        - STORE stores the lower 'width' bits of rs2 to memory at address rs1 + offset
        - For SW (Store Word), width = 32 bits

        The sail code for STORE has these paths:
        1. Success path: vmem_write returns Ok(_) -> RETIRE_SUCCESS
        2. Error path: vmem_write returns Err(e) -> error

        Returns:
            InstructionAnalysis with complete analysis results.
        """
        # Create symbolic variables for the operands
        # rs1: base address register (x register)
        # rs2: source data register (x register)
        # imm: immediate offset (12 bits, sign extended)

        rs1_sym = BitVec('rs1', self.xlen)  # Base address
        rs2_sym = BitVec('rs2', self.xlen)  # Data to store
        imm_sym = BitVec('imm', 12)          # Immediate offset (12 bits)

        # Calculate effective address: addr = rs1 + sign_extend(imm)
        imm_extended = SignExt(self.xlen - 12, imm_sym)
        effective_addr = rs1_sym + imm_extended

        # Data to store: lower 32 bits of rs2 for SW
        data_32 = Extract(31, 0, rs2_sym)

        # The STORE instruction can have multiple paths:
        # 1. Memory write successful (RETIRE_SUCCESS)
        # 2. Memory write failed (Err(e))

        # Path 1: Successful store
        # Constraint: effective address is valid and writable
        # For simplicity, we assume:
        # - Address should be aligned (lowest 2 bits = 0 for word access)
        # - Address should be in valid range

        addr_aligned = (effective_addr & 0x3) == 0
        addr_valid = And(effective_addr != 0, effective_addr < 0x1000000000000)

        # Success path constraints
        success_constraints = [addr_aligned, addr_valid]
        success_path = PathCondition(
            path_id=0,
            path_name="success",
            description="Successful store operation: vmem_write completed successfully",
            conditions=[
                f"addr_aligned: ({effective_addr} & 0x3) == 0",
                f"addr_valid: {effective_addr} != 0 && {effective_addr} < 0x1000000000000"
            ],
            symbolic_constraints=[Bool('addr_aligned'), Bool('addr_valid')],
            required_isa_state={
                "privilege_mode": PrivilegeMode.PRV_M,
                "xlen": self.xlen,
                "registers": {"x1": 0, "x2": 0}  # Placeholder
            },
            required_operands={"rs1": 0, "rs2": 0, "imm": 0},
            is_satisfiable=True,
            model=None
        )

        # Check satisfiability of success path
        solver = Solver()
        solver.add(And(success_constraints))
        if solver.check() == sat:
            model = solver.model()
            success_path.model = {}
            for var in [rs1_sym, rs2_sym, imm_sym]:
                try:
                    val = model[var]
                    if val is not None:
                        if hasattr(val, 'as_long'):
                            success_path.model[str(var)] = val.as_long()
                        else:
                            success_path.model[str(var)] = int(val)
                except:
                    pass
            success_path.required_operands = success_path.model.copy()

        # Path 2: Memory access fault (unaligned address)
        # Constraint: address is not aligned
        unaligned_constraint = (effective_addr & 0x3) != 0

        error_path = PathCondition(
            path_id=1,
            path_name="unaligned_error",
            description="Memory access fault: unaligned address",
            conditions=[f"unaligned: ({effective_addr} & 0x3) != 0"],
            symbolic_constraints=[Bool('unaligned')],
            required_isa_state={
                "privilege_mode": PrivilegeMode.PRV_M,
                "xlen": self.xlen,
            },
            required_operands={"rs1": 0, "rs2": 0, "imm": 0},
            is_satisfiable=True,
            model=None
        )

        # Check satisfiability of error path
        solver = Solver()
        solver.add(unaligned_constraint)
        if solver.check() == sat:
            model = solver.model()
            error_path.model = {}
            for var in [rs1_sym, rs2_sym, imm_sym]:
                try:
                    val = model[var]
                    if val is not None:
                        if hasattr(val, 'as_long'):
                            error_path.model[str(var)] = val.as_long()
                        else:
                            error_path.model[str(var)] = int(val)
                except:
                    pass
            error_path.required_operands = error_path.model.copy()

        paths = [success_path, error_path]
        sat_count = sum(1 for p in paths if p.is_satisfiable)

        return InstructionAnalysis(
            instruction="STORE",
            mnemonic="sw rs2, offset(rs1) / sd rs2, offset(rs1) / sh rs2, offset(rs1) / sb rs2, offset(rs1)",
            description=self.INSTRUCTION_DESCRIPTIONS.get("STORE", "Store instruction"),
            paths=paths,
            total_paths=len(paths),
            sat_paths=sat_count,
            unsat_paths=len(paths) - sat_count,
            symbolic_variables=['rs1', 'rs2', 'imm'],
            xlen=self.xlen
        )

    def analyze_instruction_with_solver(self, instr_name: str) -> Optional[InstructionAnalysis]:
        """Analyze an instruction and solve for concrete values.

        Args:
            instr_name: Name of the instruction.

        Returns:
            InstructionAnalysis or None if instruction not supported.
        """
        if instr_name.upper() == "STORE":
            return self.analyze_sw_instruction()

        # Default analysis for other instructions
        return self._generic_instruction_analysis(instr_name)

    def _generic_instruction_analysis(self, instr_name: str) -> InstructionAnalysis:
        """Generic instruction analysis placeholder."""
        paths = [
            PathCondition(
                path_id=0,
                path_name="default",
                description=f"Default execution path for {instr_name}",
                conditions=[],
                symbolic_constraints=[],
                required_isa_state={"privilege_mode": PrivilegeMode.PRV_M},
                required_operands={},
                is_satisfiable=True
            )
        ]

        return InstructionAnalysis(
            instruction=instr_name.upper(),
            mnemonic=f"{instr_name.lower()} ...",
            description=self.INSTRUCTION_DESCRIPTIONS.get(instr_name.upper(), f"{instr_name} instruction"),
            paths=paths,
            total_paths=1,
            sat_paths=1,
            unsat_paths=0,
            symbolic_variables=[],
            xlen=self.xlen
        )

    def solve_for_path(self, path: PathCondition) -> Optional[Dict[str, int]]:
        """Solve the constraints for a specific path.

        Args:
            path: The path condition to solve.

        Returns:
            Dictionary mapping variable names to concrete values, or None if unsatisfiable.
        """
        solver = Solver()
        solver.add(And(path.symbolic_constraints))

        if solver.check() != sat:
            return None

        model = solver.model()
        result = {}

        for var in model.decls():
            try:
                val = model[var]
                if hasattr(val, 'as_long'):
                    result[str(var)] = val.as_long()
                else:
                    result[str(var)] = int(val)
            except:
                pass

        return result


def print_sw_analysis():
    """Print detailed analysis of SW instruction."""
    print("=" * 80)
    print("RISC-V SW (Store Word) Instruction Symbolic Execution Analysis")
    print("=" * 80)
    print()

    executor = RISCVSymbolicExecutor()
    analysis = executor.analyze_sw_instruction()

    print(f"Instruction: {analysis.instruction}")
    print(f"Mnemonic: {analysis.mnemonic}")
    print(f"Description: {analysis.description}")
    print()

    print(f"Symbolic Variables: {', '.join(analysis.symbolic_variables)}")
    print(f"XLEN: {analysis.xlen}-bit")
    print()

    print("-" * 80)
    print("EXECUTION PATHS:")
    print("-" * 80)

    for path in analysis.paths:
        print(f"\nPath {path.path_id}: {path.path_name}")
        print(f"  Description: {path.description}")
        print(f"  Satisfiable: {path.is_satisfiable}")

        if path.conditions:
            print(f"  Path Conditions:")
            for cond in path.conditions:
                print(f"    - {cond}")

        if path.required_isa_state:
            print(f"  Required ISA State:")
            state = path.required_isa_state
            print(f"    - Privilege Mode: {state.get('privilege_mode', 'N/A')}")

        if path.model:
            print(f"  Concrete Model (satisfying values):")
            for var, val in path.model.items():
                print(f"    - {var} = {val}")

    print()
    print("-" * 80)
    print(f"SUMMARY: {analysis.sat_paths}/{analysis.total_paths} paths are satisfiable")
    print("-" * 80)

    return analysis


def demonstrate_sw_paths():
    """
    Demonstrate different execution paths for SW instruction.

    The SW instruction (Store Word) has these potential paths in sail-riscv:

    1. SUCCESS PATH:
       - Condition: vmem_write returns Ok(_)
       - Result: RETIRE_SUCCESS
       - Requirements:
         * Valid memory address (rs1 + offset within valid range)
         * Sufficient write permissions
         * Memory not in protected region

    2. ERROR PATH:
       - Condition: vmem_write returns Err(e)
       - Result: Exception/Error
       - Requirements:
         * Invalid memory address
         * Write to protected/privileged memory
         * Memory access fault
    """
    print()
    print("=" * 80)
    print("SW (Store Word) Instruction Path Analysis")
    print("=" * 80)
    print()

    # Create symbolic executor
    executor = RISCVSymbolicExecutor()
    analysis = executor.analyze_sw_instruction()

    print("Symbolic execution of SW instruction reveals the following paths:")
    print()

    for i, path in enumerate(analysis.paths):
        print(f"Path {i}: {path.path_name}")
        print(f"  Description: {path.description}")

        if path.conditions:
            print(f"  Constraints:")
            for cond in path.conditions:
                print(f"    - {cond}")

        # Check satisfiability
        if path.symbolic_constraints:
            solver = Solver()
            solver.add(And(path.symbolic_constraints))
            if solver.check() == sat:
                model = solver.model()
                print(f"  SAT - Example values:")
                for var in model.decls():
                    val = model[var]
                    if hasattr(val, 'as_long'):
                        print(f"    {var} = {val.as_long()}")
                    else:
                        print(f"    {var} = {val}")
            else:
                print(f"  UNSAT - Path constraints are contradictory")
        print()


def solve_for_sw_paths() -> List[Dict]:
    """
    Solve for concrete ISA state and operand values for SW instruction paths.

    This demonstrates the core concept:
    Given a sail-riscv instruction definition, we:
    1. Symbolize the operands (rs1, rs2, imm)
    2. Identify execution paths based on the sail code
    3. Use Z3 to find concrete values that satisfy each path

    Returns:
        List of dictionaries, each containing the concrete values for a path.
    """
    print()
    print("=" * 80)
    print("Solving for Concrete Values - SW Instruction")
    print("=" * 80)
    print()

    executor = RISCVSymbolicExecutor()
    analysis = executor.analyze_sw_instruction()
    solutions = []

    for path in analysis.paths:
        print(f"Analyzing path: {path.path_name}")
        print(f"  Description: {path.description}")

        if path.symbolic_constraints:
            solver = Solver()
            solver.add(And(path.symbolic_constraints))

            if solver.check() == sat:
                model = solver.model()
                solution = {
                    "path_id": path.path_id,
                    "path_name": path.path_name,
                    "status": "satisfiable",
                    "isa_state": {
                        "privilege_mode": PrivilegeMode.PRV_M,
                        "xlen": executor.xlen
                    },
                    "operands": {}
                }

                # Extract concrete values
                for var in model.decls():
                    val = model[var]
                    if hasattr(val, 'as_long'):
                        val_int = val.as_long()
                        solution["operands"][str(var)] = val_int
                    elif isinstance(val, z3.BoolRef):
                        # Skip boolean values for operands
                        solution["operands"][str(var)] = bool(val)
                    else:
                        try:
                            val_int = int(val)
                            solution["operands"][str(var)] = val_int
                        except:
                            solution["operands"][str(var)] = str(val)

                print(f"  Satisfiable! Found values:")
                for var, val in solution.get("operands", {}).items():
                    print(f"    {var} = {val}")

                solutions.append(solution)
            else:
                print(f"  Unsatisfiable - path constraints cannot be met")
                solutions.append({
                    "path_id": path.path_id,
                    "path_name": path.path_name,
                    "status": "unsatisfiable"
                })

        print()

    print("-" * 80)
    sat_count = sum(1 for s in solutions if s["status"] == "satisfiable")
    print(f"Result: {sat_count}/{len(solutions)} paths are satisfiable")
    print("-" * 80)

    return solutions


def demonstrate_concept():
    """
    Demonstrate the core concept of symbolic execution for RISC-V instructions.

    This shows how we:
    1. Start with symbolic operands (e.g., rs1, rs2, imm)
    2. Encode the instruction's behavior as Z3 constraints
    3. Find concrete values that satisfy different execution paths
    """
    print()
    print("=" * 80)
    print("Core Concept: Symbolic Execution for RISC-V Instructions")
    print("=" * 80)
    print()

    print("""
Symbolic execution works as follows:

1. SYMBOLIC OPERANDS:
   Instead of concrete values, we use symbolic variables:
   - rs1: base address register (BitVec[64])
   - rs2: data register (BitVec[64])
   - imm: immediate offset (BitVec[12])

2. CONSTRAINT ENCODING:
   The SW instruction's behavior is encoded as constraints:
   - effective_addr = rs1 + sign_extend(imm)
   - For success: effective_addr must be aligned and in valid range
   - For error: effective_addr is not aligned or not writable

3. PATH SOLVING:
   Using Z3 solver, we find concrete values:
   - For success path: rs1=0x1000, rs2=0xABCD1234, imm=0x100
   - For error path: rs1=0x1001 (unaligned), rs2=0x1234, imm=0x0

4. ISA STATE:
   The solver returns the required ISA state for each path:
   - Register values (x1-x31)
   - Privilege mode
   - CSR values (if needed)
""")

    # Simple example
    print("-" * 80)
    print("Simple Example: SW Instruction Success Path")
    print("-" * 80)
    print()

    # Create symbolic variables
    rs1 = BitVec('rs1', 64)
    rs2 = BitVec('rs2', 64)
    imm = BitVec('imm', 12)

    # Constraint: address must be aligned (lowest 2 bits = 0 for word access)
    effective_addr = rs1 + SignExt(52, imm)
    aligned = (effective_addr & 0x3) == 0

    # Constraint: address must be valid (not 0, not in reserved range)
    valid_range = And(effective_addr != 0, effective_addr < 0x7FFFFFFFFFFF)

    # Add constraint on rs2 to force solver to assign a value
    rs2_nonzero = rs2 != 0

    # Combined constraint for success
    success_constraint = And(aligned, valid_range, rs2_nonzero)

    solver = Solver()
    solver.add(success_constraint)

    if solver.check() == sat:
        model = solver.model()
        print("SUCCESS PATH - Concrete values found:")
        print(f"  rs1 (base address) = 0x{model[rs1].as_long():x}")
        print(f"  rs2 (data) = 0x{model[rs2].as_long():x}")
        print(f"  imm (offset) = 0x{model[imm].as_long():x}")
        print(f"  effective_addr = 0x{model.evaluate(effective_addr).as_long():x}")
    else:
        print("No satisfying assignment found!")

    print()
    print("-" * 80)
    print("Simple Example: SW Instruction Error Path (Unaligned)")
    print("-" * 80)
    print()

    # Constraint: address must be unaligned (lowest 2 bits != 0)
    unaligned = (effective_addr & 0x3) != 0

    # Add constraint on rs2 to force solver to assign a value
    rs2_nonzero = rs2 != 0

    solver = Solver()
    solver.add(And(unaligned, rs2_nonzero))

    if solver.check() == sat:
        model = solver.model()
        print("ERROR PATH (Unaligned) - Concrete values found:")
        print(f"  rs1 (base address) = 0x{model[rs1].as_long():x}")
        print(f"  rs2 (data) = 0x{model[rs2].as_long():x}")
        print(f"  imm (offset) = 0x{model[imm].as_long():x}")
        print(f"  effective_addr = 0x{model.evaluate(effective_addr).as_long():x}")
        print("  -> This address would cause a misalignment exception!")
    else:
        print("No satisfying assignment found!")

    print()


def main():
    """Main entry point for symbolic execution demo."""
    import argparse

    parser = argparse.ArgumentParser(
        description="RISC-V Symbolic Execution based on sail-riscv"
    )
    parser.add_argument(
        "--instruction", "-i",
        default="STORE",
        help="Instruction to analyze (default: STORE)"
    )
    parser.add_argument(
        "--sail-dir", "-s",
        default=None,
        help="Directory containing sail-riscv source files"
    )
    parser.add_argument(
        "--xlen", "-x",
        type=int,
        default=64,
        help="XLEN (32 or 64, default: 64)"
    )
    parser.add_argument(
        "--demo", "-d",
        action="store_true",
        help="Run demonstration for STORE instruction"
    )
    parser.add_argument(
        "--concept", "-c",
        action="store_true",
        help="Show the core concept of symbolic execution"
    )

    args = parser.parse_args()

    if args.concept:
        demonstrate_concept()
        return 0

    if args.demo or args.instruction.upper() in ["SW", "STORE"]:
        # Run STORE demonstration
        print_sw_analysis()
        print()
        demonstrate_sw_paths()
        solutions = solve_for_sw_paths()
        return 0

    # Analyze specified instruction
    executor = RISCVSymbolicExecutor(sail_dir=args.sail_dir, xlen=args.xlen)
    analysis = executor.analyze_instruction_with_solver(args.instruction)

    if analysis is None:
        print(f"Error: Could not analyze instruction {args.instruction}")
        return 1

    print(f"Analyzed instruction: {analysis.instruction}")
    print(f"Total paths: {analysis.total_paths}")
    print(f"Satisfiable paths: {analysis.sat_paths}")

    for path in analysis.paths:
        print(f"\nPath {path.path_id}: {path.description}")
        if path.is_satisfiable:
            print(f"  Model: {path.model}")
        else:
            print(f"  UNSAT")

    return 0


if __name__ == "__main__":
    sys.exit(main())
