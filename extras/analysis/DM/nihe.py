import pandas as pd
import numpy as np
import matplotlib.pyplot as plt

INPUT_CSV = "lhs_data_0424.csv"
OUTPUT_PNG = "lhs_data_0424_line_chart.png"

# 读取单列 CSV。文件没有表头，所以必须 header=None，否则第一行会被误当作列名。
df = pd.read_csv(INPUT_CSV, header=None)
y = df.iloc[:, 0].dropna().astype(float).values

# x 用序号
x = np.arange(1, len(y) + 1)

# 线性拟合：y = kx + b
k, b = np.polyfit(x, y, 1)

# 预测值
y_fit = k * x + b

# R²
ss_res = np.sum((y - y_fit) ** 2)
ss_tot = np.sum((y - np.mean(y)) ** 2)
r2 = 1 - ss_res / ss_tot

print(f"拟合公式: y = {k:.6f}x + {b:.6f}")
print(f"R² = {r2:.6f}")
print(f"样本数: {len(y)}")

# 画折线图
plt.figure(figsize=(8, 5))
plt.plot(x, y, marker="o", linewidth=1.8, label="Data")
plt.plot(x, y_fit, linestyle="--", linewidth=1.5, label="Linear fit")
plt.xlabel("Index")
plt.ylabel("Value")
plt.title("Line Chart: lhs_data_0424.csv")
plt.grid(True, linestyle="--", alpha=0.4)
plt.legend()
plt.tight_layout()
plt.savefig(OUTPUT_PNG, dpi=200)
print(f"折线图已保存: {OUTPUT_PNG}")
plt.show()
