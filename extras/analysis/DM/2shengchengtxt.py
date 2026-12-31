import pandas as pd
import os

# ==== 配置部分 ====
excel_path = "LHS_data0426100.xlsx"   # Excel 文件名
output_dir = "txt50_0426"              # 输出文件夹
template_file = "0.txt"


os.makedirs(output_dir, exist_ok=True)

df = pd.read_excel(excel_path)
# print(df.head())
# ==== 遍历每一行并生成 txt ====
for idx, row in df.iterrows():
    txt_path = os.path.join(output_dir, f"{idx+1}.txt")

    # 将一行数据拼成与 0.txt 类似的格式（用空格分隔）
    content = "\t".join(str(x) for x in row.values)

    # 写入文件
    with open(txt_path, "w", encoding="utf-8") as f:
        f.write(content)
        f.write("\n")
        f.write("Set-up	11/18/2025 8:37:48 PM")

print("生成完成！所有 txt 文件已保存在txt文件夹中。")
