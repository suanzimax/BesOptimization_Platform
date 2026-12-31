import matplotlib.pyplot as plt
import numpy as np
import matplotlib.patches as patches
import matplotlib.cm as cm
import pandas as pd
import os

# --- 参数配置 ---
TOTAL_ACTUATORS = 52 # 促动器总数
# 核心修改：进一步增大径向偏移系数，以分离序号和数值
RADIAL_OFFSET_FACTOR = 0.22

# 修正后的环形结构定义
rings_info = [
    (1, 0, 0.2),
    (4, 0.2, 0.4),
    (8, 0.4, 0.6),
    (12, 0.6, 0.8),
    (16, 0.8, 1.0),
    (11, 1.0, 1.2)
]
choice = input("请选择要显示的数据类型 ('1' 或 '2')(1.初始面形，2.修正后面形差值): ").lower().strip()
print("-" * 20)
df_actuator_values = pd.read_csv('00102.txt', sep=r'\s+', header=None, nrows=1)
actuator_values = df_actuator_values.iloc[0].values.astype(float)
if choice == '1':
    # 选项 1: 显示初始数据
    print(f"您选择了 '1' (初始促动器电压数据)")
    print("len:", len(actuator_values), "size:",  actuator_values.size)
    print(f"初始促动器电压数据: {actuator_values}")
elif choice == '2':
    print(f"您选择了 'change' (修正后的促动器电压数据变化)")
    act_cal = pd.read_excel('LHS_data0426200.xlsx', header=None)
    n_input = input(f"请输入要计算差值实验序号: ")
    n = int(n_input)
    row_n = act_cal.iloc[n]
    print("len:", len(row_n), "size:", row_n.size)
    actuator_values = row_n - actuator_values
    print(f"修正后的促动器电压数据变化: {actuator_values}")

fig, ax = plt.subplots(figsize=(10, 10))

cmap = cm.coolwarm
norm = plt.Normalize(vmin=np.min(actuator_values), vmax=np.max(actuator_values))

current_actuator_idx = 0
for ring_idx, (num_in_ring, r_inner, r_outer) in enumerate(rings_info):

    angle_per_segment = 360 / num_in_ring

    start_angle = 90 + angle_per_segment / 2

    # ----------------------------------------------------
    # 中心促动器 (0号) - 调整标签位置和字体
    # ----------------------------------------------------
    if ring_idx == 0 and num_in_ring == 1:
        value = actuator_values[current_actuator_idx]
        color = cmap(norm(value))

        center_patch = patches.Circle((0, 0), radius=r_outer,
                                      facecolor=color, edgecolor='black', linewidth=0.5, alpha=0.9)
        ax.add_patch(center_patch)

        # 标签 1: 促动器编号 (上侧)
        ax.text(0, 0.07, str(current_actuator_idx),
                ha='center', va='center', fontsize=9, weight='bold', # 字体略减
                color='white')

        # 标签 2: 促动器数值 (下侧)
        ax.text(0, -0.07, f"{value:.0f}",
                ha='center', va='center', fontsize=6, # 字体略减
                color='white')

        current_actuator_idx += 1
        continue

    # ----------------------------------------------------
    # 绘制环形扇区
    # ----------------------------------------------------
    for i in range(num_in_ring):
        if current_actuator_idx >= TOTAL_ACTUATORS:
            break

        end_angle = start_angle - angle_per_segment # 逆时针绘制
        value = actuator_values[current_actuator_idx]
        color = cmap(norm(value))

        # 绘制扇形
        wedge = patches.Wedge(center=(0, 0), r=r_outer, theta1=end_angle, theta2=start_angle,
                              width=r_outer - r_inner,
                              facecolor=color, edgecolor='black', linewidth=0.5, alpha=0.9)
        ax.add_patch(wedge)

        # 计算文本标签的中间位置
        text_angle_rad = np.deg2rad((start_angle + end_angle) / 2)
        text_radius = (r_inner + r_outer) / 2
        ring_width = r_outer - r_inner

        # 智能选择标签颜色
        r, g, b, _ = cmap(norm(value))
        label_color = 'white' if (0.299 * r + 0.587 * g + 0.114 * b) < 0.5 else 'black'

        # 标签 1: 促动器编号 (外侧 - 序号)
        # 使用更大的偏移系数 (0.22)
        offset_radius = text_radius + RADIAL_OFFSET_FACTOR * ring_width
        offset_x = offset_radius * np.cos(text_angle_rad)
        offset_y = offset_radius * np.sin(text_angle_rad)

        ax.text(offset_x, offset_y, str(current_actuator_idx),
                ha='center', va='center', fontsize=8, weight='bold',
                color=label_color)

        # 标签 2: 促动器数值 (内侧 - 值)
        # 使用更大的偏移系数 (0.22)
        offset_radius_val = text_radius - RADIAL_OFFSET_FACTOR * ring_width
        offset_x_val = offset_radius_val * np.cos(text_angle_rad)
        offset_y_val = offset_radius_val * np.sin(text_angle_rad)

        # 减小数值的字体大小到 5，以适应长数值
        ax.text(offset_x_val, offset_y_val, f"{value:.0f}",
                ha='center', va='center', fontsize=5, # 核心修改：fontsize=5
                color=label_color)

        current_actuator_idx += 1
        start_angle = end_angle # 更新下一个扇区的起始角度

# --- 3. 添加颜色条 (Colorbar) ---
sm = plt.cm.ScalarMappable(cmap=cmap, norm=norm)
sm.set_array(actuator_values)
cbar = fig.colorbar(sm, ax=ax, orientation='vertical', shrink=0.7, aspect=20, pad=0.02)
# cbar.set_label('Applied voltages', fontsize=12)

# --- 4. 最终设置 ---
ax.set_aspect('equal', adjustable='box')
max_outer_radius = rings_info[-1][2]

ax.set_xlim(-(max_outer_radius * 1.2), max_outer_radius * 1.2 + 0.5)
ax.set_ylim(-(max_outer_radius * 1.2), max_outer_radius * 1.2)
ax.axis('off')

# ax.set_title('Applied voltages', fontsize=16, pad=20, loc='center')

plt.show()
