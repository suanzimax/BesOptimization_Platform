#!/usr/bin/env python3
import os
from datetime import datetime

try:
    from openpyxl import load_workbook
except Exception:
    print("需要安装 openpyxl: pip install openpyxl")
    raise

# 简单脚本（不使用函数）
# 说明/假设:
# - 输入文件名: LHS_data1118.xlsx，在当前目录
# - 跳过 Excel 第一行（表头），对每一行数据生成一个 txt
# - 输出目录: ./result
# - 每个 txt 的格式与 0.txt 一致：第一行是该行所有单元格以 tab 分隔，第二行是 Set-up\t<当前时间>

wb_path = 'LHS_data1118.xlsx'
if not os.path.isfile(wb_path):
    print(f"找不到文件: {wb_path}，请把 LHS_data1118.xlsx 放在当前目录")
    raise SystemExit(1)

wb = load_workbook(wb_path, read_only=True, data_only=True)
ws = wb[wb.sheetnames[0]]

out_dir = 'result'
os.makedirs(out_dir, exist_ok=True)

# 获取当前时间，格式类似示例：11/18/2025 8:37:48 PM
now = datetime.now()
# 使用平台兼容的格式化：去掉前导零（在 macOS 上 %-m 可用），但为了兼容性，去掉手段：
try:
    timestamp = now.strftime('%-m/%-d/%Y %-I:%M:%S %p')
except Exception:
    # Windows 可能不支持 %-m/%-d, 使用 alternative then strip leading zeros
    timestamp = now.strftime('%m/%d/%Y %I:%M:%S %p')
    # 去掉可能的前导0
    if timestamp[0] == '0':
        timestamp = timestamp[1:]

written = 0

# iterate rows, skip first row (header)
for idx, row in enumerate(ws.iter_rows(values_only=True), start=1):
    if idx == 1:
        continue

    # 格式化每个单元格为字符串，尽量保持整数样式（去掉 .0）
    cells = []
    for val in row:
        if val is None:
            cells.append('')
            continue
        # 如果是浮点数且为整数值，则转换为 int 表示
        if isinstance(val, float):
            if abs(val - int(val)) < 1e-9:
                cells.append(str(int(val)))
            else:
                cells.append(str(val))
        else:
            cells.append(str(val))

    first_line = '\t'.join(cells)
    second_line = f"Set-up\t{timestamp}"

    # 输出文件名：以数据行序号（从1开始，跳过 header）命名，例如 1.txt, 2.txt...
    out_name = f"{idx-1}.txt"
    out_path = os.path.join(out_dir, out_name)
    with open(out_path, 'w', encoding='utf-8') as f:
        f.write(first_line + '\n')
        f.write(second_line + '\n')

    written += 1

print(f"已写出 {written} 个文件到 {out_dir}/ （每个文件格式参考 0.txt，第一行为数据，第二行为 Set-up 时间）")
