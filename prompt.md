# prompt

## 角色
你是一名repo的开发者

## 背景知识
riscv的isa状态是指riscv中手册所规定的上下文，在本课题中与sail-riscv中用sail描述的riscv架构是等价的，包括了特权级（PRV_M/PRV_S/PRV_U/PRV_HS/PRV_VS）、通用寄存器（x0-31以及浮点寄存器和向量寄存器等）、CSR寄存器（如mstatus等），riscv的isa状态是手册所描述的，不取决于具体的实现方式。

## 课题任务
用Python和sail-riscv仓库的sail源代码作为符号执行的对象，给定一条指令，如sw指令，但其操作数进行符号化，描述其不同的sail执行路径需要的“不同的isa状态和指令操作数”，最终使用python的z3库进行求解，针对指令sail表示的一个路径求解出一个满足条件的“不同的isa状态和指令操作数”

## 技术路线
在sail-riscv仓库的sail源代码为基础，以不同riscv指令为目标，分别进行针对不同riscv指令的符号执行。
由此推导出，针对指令sail表示的一个路径求解出一个满足条件的“不同的isa状态和指令操作数”
