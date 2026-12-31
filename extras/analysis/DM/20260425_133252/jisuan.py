import pandas as pd
import numpy as np

file_path = "energy.xlsx"
df = pd.read_excel(file_path)

col1 = df.iloc[:, 0]
col3 = df.iloc[:, 2]

# 均值
mean = (col1 + col3) / 2

# 样本标准差（推荐）
std = df.iloc[:, [0, 2]].std(axis=1, ddof=1)

df["mean"] = mean
df["std"] = std

df.to_excel("result.xlsx", index=False)

print("计算完成，已保存为 result.xlsx")
