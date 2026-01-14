#!/usr/bin/env python3
"""
使用 sailexec 库进行 RISC-V 指令符号执行的示例脚本。

这个脚本展示了如何使用 sailexec 库来:
1. 解析 Sail-RISC-V 指令定义
2. 进行符号执行分析
3. 提取执行路径和约束
4. 求解具体的寄存器值

运行方式:
    python examples/usage.py
"""

from sailexec.symbolic import SymbolicExecutor
from sailexec.sail_parser import SailParser
from z3 import Solver, sat, unsat, And
import json


def example_basic_usage():
    """示例 1: 基本用法 - 分析一条指令"""
    print("=" * 60)
    print("示例 1: 基本用法")
    print("=" * 60)

    # 创建符号执行器
    executor = SymbolicExecutor(sail_dir='sail-riscv/model', xlen=64)

    # 分析 RTYPE 指令 (ADD, SUB, etc.)
    result = executor.execute('RTYPE')

    print(f"指令: {result.instruction}")
    print(f"XLEN: {result.xlen}")
    print(f"执行路径数: {len(result.paths)}")
    print(f"符号变量数: {len(result.all_vars)}")

    for path in result.paths:
        print(f"\n  路径 {path.path_id}: {path.name}")
        print(f"    约束数: {len(path.constraints)}")
        print(f"    符号变量: {list(path.symbolic_vars.keys())}")


def example_path_conditions():
    """示例 2: 获取路径约束"""
    print("\n" + "=" * 60)
    print("示例 2: 获取路径约束")
    print("=" * 60)

    executor = SymbolicExecutor(sail_dir='sail-riscv/model', xlen=64)

    # 获取所有路径的条件
    conditions = executor.get_path_conditions('RTYPE')

    for cond in conditions:
        print(f"\n路径 {cond['path_id']}: {cond['path_name']}")
        print(f"  可满足: {cond['is_sat']}")
        if cond['constraints']:
            print(f"  约束数: {len(cond['constraints'])}")
        else:
            print("  约束: (无)")


def example_solve_concrete_values():
    """示例 3: 求解具体寄存器的值"""
    print("\n" + "=" * 60)
    print("示例 3: 求解具体值")
    print("=" * 60)

    executor = SymbolicExecutor(sail_dir='sail-riscv/model', xlen=64)

    # 为每条路径求解具体值
    solutions = executor.execute_with_solver('RTYPE')

    for sol in solutions:
        print(f"\n路径 {sol['path_id']}: {sol['path_name']}")
        if sol.get('model') and sol['model']:
            print("  具体值:")
            for var, val in sol['model'].items():
                print(f"    {var} = {val}")
        else:
            print("  无具体值")


def example_full_analysis():
    """示例 4: 完整分析报告"""
    print("\n" + "=" * 60)
    print("示例 4: 完整分析报告")
    print("=" * 60)

    executor = SymbolicExecutor(sail_dir='sail-riscv/model', xlen=64)

    # 获取完整分析
    analysis = executor.analyze_instruction('RTYPE')
    print("\n完整分析 (JSON格式):")
    print(json.dumps(analysis, indent=2))

    # 获取摘要
    result = executor.execute('RTYPE')
    summary = result.summary()

    print(f"\n摘要:")
    print(f"  指令: {summary['instruction']}")
    print(f"  总路径数: {summary['total_paths']}")
    print(f"  可满足路径: {summary['sat_paths']}")
    print(f"  不可满足路径: {summary['unsat_paths']}")
    print(f"  变量: {summary['variables']}")


def example_sat_paths_only():
    """示例 5: 只获取可满足的路径"""
    print("\n" + "=" * 60)
    print("示例 5: 只获取可满足的路径")
    print("=" * 60)

    executor = SymbolicExecutor(sail_dir='sail-riscv/model', xlen=64)

    result = executor.execute('RTYPE')
    sat_paths = result.get_sat_paths()

    print(f"总路径数: {len(result.paths)}")
    print(f"可满足路径数: {len(sat_paths)}")

    for path in sat_paths:
        print(f"  路径 {path.path_id}: 可满足")


def example_parser_usage():
    """示例 6: 使用 SailParser 解析指令定义"""
    print("\n" + "=" * 60)
    print("示例 6: 使用 SailParser")
    print("=" * 60)

    parser = SailParser('sail-riscv/model')

    # 列出所有指令
    instructions = parser.list_instructions()
    print(f"\n找到 {len(instructions)} 条指令:")
    print(f"  {', '.join(sorted(instructions))}")

    # 解析特定指令
    instr = parser.parse_instruction('RTYPE')
    print(f"\nRTYPE 指令:")
    print(f"  名称: {instr.name}")
    print(f"  字段: {[f.name for f in instr.fields]}")
    print(f"  编码: {instr.encoding.pattern if instr.encoding else 'N/A'}")
    print(f"  是否有执行条款: {instr.execute is not None}")


def example_different_instructions():
    """示例 7: 分析不同类型的指令"""
    print("\n" + "=" * 60)
    print("示例 7: 分析不同类型指令")
    print("=" * 60)

    executor = SymbolicExecutor(sail_dir='sail-riscv/model', xlen=64)

    instructions = ['RTYPE', 'ITYPE', 'LOAD', 'JAL', 'JALR', 'UTYPE']

    # 注意: STORE 和 BTYPE 有已知的 sort mismatch 问题 (待修复)
    # instructions = ['RTYPE', 'ITYPE', 'LOAD', 'STORE', 'BTYPE', 'JAL', 'JALR']

    for instr_name in instructions:
        try:
            result = executor.execute(instr_name)
            print(f"\n{instr_name}:")
            print(f"  路径数: {len(result.paths)}")
            print(f"  变量数: {len(result.all_vars)}")

            # 检查可满足性
            sat_count = len(result.get_sat_paths())
            print(f"  可满足: {sat_count}")
        except Exception as e:
            print(f"\n{instr_name}: 错误 - {e}")


def example_32bit_mode():
    """示例 8: 32位模式分析"""
    print("\n" + "=" * 60)
    print("示例 8: 32位模式分析")
    print("=" * 60)

    # 创建 32 位模式执行器
    executor = SymbolicExecutor(sail_dir='sail-riscv/model', xlen=32)

    result = executor.execute('RTYPE')

    print(f"XLEN: {result.xlen} 位")
    print(f"指令: {result.instruction}")
    print(f"路径数: {len(result.paths)}")
    print(f"变量: {list(result.all_vars)[:5]}..." if len(result.all_vars) > 5 else f"变量: {list(result.all_vars)}")


def example_custom_solver():
    """示例 9: 自定义 Z3 求解"""
    print("\n" + "=" * 60)
    print("示例 9: 自定义 Z3 求解")
    print("=" * 60)

    executor = SymbolicExecutor(sail_dir='sail-riscv/model', xlen=64)
    result = executor.execute('RTYPE')

    # 自定义求解过程
    solver = Solver()
    sat_count = 0
    unsat_count = 0

    for path in result.paths:
        solver.push()  # 保存状态
        solver.add(And(path.constraints))

        status = solver.check()
        if status == sat:
            sat_count += 1
            model = solver.model()
            print(f"\n路径 {path.path_id}: 可满足")
            # 访问具体值
            sample_values = {}
            for var_name in list(result.all_vars)[:3]:
                try:
                    val = model[var_name]
                    sample_values[var_name] = str(val)
                except:
                    pass
            if sample_values:
                print(f"  样本值: {sample_values}")
        else:
            unsat_count += 1
            print(f"路径 {path.path_id}: 不可满足")

        solver.pop()  # 恢复状态

    print(f"\n总结: 可满足={sat_count}, 不可满足={unsat_count}")


def example_compare_instructions():
    """示例 10: 比较不同指令的路径数"""
    print("\n" + "=" * 60)
    print("示例 10: 比较指令复杂度")
    print("=" * 60)

    executor = SymbolicExecutor(sail_dir='sail-riscv/model', xlen=64)

    instructions = ['RTYPE', 'ITYPE', 'LOAD', 'JAL']

    print(f"{'指令':<10} {'路径数':<10} {'变量数':<10} {'可满足':<10}")
    print("-" * 40)

    for instr_name in instructions:
        try:
            result = executor.execute(instr_name)
            sat_count = len(result.get_sat_paths())
            print(f"{instr_name:<10} {len(result.paths):<10} {len(result.all_vars):<10} {sat_count:<10}")
        except Exception as e:
            print(f"{instr_name:<10} {'错误':<10} {'-':<10} {'-':<10}")


def main():
    """运行所有示例"""
    print("sailexec 库使用示例")
    print("=" * 60)

    # 运行各个示例
    example_basic_usage()
    example_path_conditions()
    example_solve_concrete_values()
    example_full_analysis()
    example_sat_paths_only()
    example_parser_usage()
    example_different_instructions()
    example_32bit_mode()
    example_custom_solver()
    example_compare_instructions()

    print("\n" + "=" * 60)
    print("所有示例运行完成!")
    print("=" * 60)


if __name__ == '__main__':
    main()
