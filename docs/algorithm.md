# DM 多步贝叶斯优化系统算法逻辑文稿

> 本文保留旧版 Tk 桌面程序的算法设计与文件流程。当前网页以 [项目首页](../README.md) 和 [现场验收手册](field.md) 为准。

## 1. 文稿目的
本文对当前目录下 DM 优化工程的完整算法逻辑进行系统整理，覆盖从数据输入、模型训练、候选生成、推荐决策到实验回填与日志追踪的全流程，便于团队交流、方案评审与后续维护。

该系统本质上是一个面向实验闭环的约束贝叶斯优化框架：

1. 在安全约束内生成下一组 52 维电压配置。
2. 利用实验回填数据持续更新代理模型。
3. 兼顾目标提升和 shot 稳定性，逐轮逼近局部最优。

## 2. 系统整体架构

### 2.1 主入口与核心模块
系统从 `main.py` 启动，创建 Tkinter 图形界面，核心由以下模块协同完成：

1. `gui.py`：闭环调度中心，负责交互、训练触发、推荐触发、状态展示。
2. `model.py`：代理模型训练、约束处理、候选生成、采集函数打分。
3. `file_io.py`：推荐配置 txt 生成、CSV 追加、Windows 共享盘复制。
4. `utils.py`：运行日志、训练评估、样本权重、推荐信号持久化。
5. `config.py`：全局参数与优化策略开关。

### 2.2 闭环流程图

```mermaid
flowchart TD
    A[读取 lhs_data.csv 与 00102.txt] --> B[训练代理模型]
    B --> C[约束内生成候选池]
    C --> D[增强采集函数打分]
    D --> E[输出推荐配置 txt]
    E --> F[实验员加载配置并采集多发 shot]
    F --> G[按均值提交并写回 lhs_data.csv]
    G --> H[更新模型评估与日志]
    H --> B
```

## 3. 输入数据与约束定义

### 3.1 数据输入
系统启动后读取两类关键数据：

1. 历史样本：`lhs_data.csv`
   - 参数列：`a0...a51`
   - 目标列：`energy`
   - 重复 shot 元数据：`shot_mean`、`shot_std`、`shot_var`、`repeat_count`、`repeat_values`
2. 基准面形：`00102.txt`
   - 第一行是 52 维基准电压向量。

### 3.2 安全约束与冻结机制
关键配置位于 `config.py`：

1. `N_ACTUATORS = 52`
2. `VOLTAGE_BOUNDS = (-17000, 17000)`
3. `MAX_DELTA_FROM_BASELINE = 250`
4. `OPTIMIZED_DIM_INDICES = list(range(10))`（默认优化前 10 维）

每个优化维度满足：

$$
\max(V_{min}, b_i-\Delta) \le x_i \le \min(V_{max}, b_i+\Delta)
$$

其中：

1. $b_i$ 为基准面形第 $i$ 维。
2. $\Delta$ 为 `MAX_DELTA_FROM_BASELINE`。

非优化维度被强制冻结：

$$
x_j = b_j, \quad j \notin OPTIMIZED\_DIM\_INDICES
$$

这确保算法始终在可控风险范围内运行。

## 4. 代理模型训练逻辑

训练由 `model.py` 中 `train_surrogate` 完成，采用双 GPR 结构。

### 4.1 两个模型的分工

1. 目标模型 `objective_gpr`：预测能量均值 $\mu(x)$。
2. 噪声模型 `noise_gpr`：预测 shot 方差的对数，输出波动强度估计。

### 4.2 核函数与稳定性处理

1. 核函数：`ConstantKernel * RBF + WhiteKernel`
2. 输入标准化：`StandardScaler`
3. 收敛与数值问题通过 warning 抑制和 `nan_to_num` 做保护。
4. 当样本数为 1 时，自动退化为常数预测器，避免 GPR 无法训练。

### 4.3 样本权重设计
`utils.py` 的 `compute_sample_weights` 基于 `shot_std` 和 `repeat_count` 计算权重。

直觉上：

1. 重复次数高、波动小的样本权重大。
2. 波动大的样本权重小。
3. 权重经过分位裁剪与归一化，防止极端样本主导训练。

## 5. 候选点生成与搜索策略

`build_candidate_pool` 使用“全局探索 + 局部开发 + 基准扰动”混合策略：

1. 全局候选：在当前自适应边界内随机采样。
2. 局部候选：围绕历史高能量点加高斯扰动。
3. 中心候选：围绕当前最优中心轻扰动，保证局部精修密度。

生成后会执行：

1. 去重。
2. 排除已有实验点。
3. 候选为空时回退到中心点。

## 6. 自适应信赖域机制

`compute_trust_radius` 根据近期改进幅度动态调整搜索半径：

1. 改进明显：保持较大半径，强化探索。
2. 改进一般：中等收缩，平衡探索与开发。
3. 改进弱：显著收缩，聚焦局部精修。
4. 半径下限由 `MIN_TRUST_RADIUS` 保证。

该机制可避免两种常见问题：

1. 早期过早陷入局部。
2. 后期持续大范围乱跳。

## 7. 采集函数与推荐决策

### 7.1 标准期望改进 EI

$$
EI(x) = (\mu(x)-y_{best}-\xi)\Phi(z) + \sigma_m(x)\phi(z)
$$

$$
z = \frac{\mu(x)-y_{best}-\xi}{\sigma_m(x)}
$$

其中 $\sigma_m(x)$ 为模型不确定性，$\xi$ 为探索系数。

### 7.2 噪声惩罚增强采集函数
系统采用增强采集：

$$
A(x)=EI(x)\cdot\eta(x)
$$

$$
\eta(x)=1-\frac{\sigma_n(x)}{\sqrt{\sigma_m^2(x)+\sigma_n^2(x)+\epsilon}}
$$

其中 $\sigma_n(x)$ 是 shot 波动预测。意义如下：

1. EI 高且噪声低的点得分高。
2. 即使 EI 高，但高噪声点会被惩罚。

最终选择 $A(x)$ 最大候选作为下一推荐，并再次通过硬约束投影确保绝对安全。

## 8. GUI 交互闭环与状态推进

`gui.py` 的核心事件链：

1. 点击“推荐新配置”
   - 刷新训练效果。
   - 训练双 GPR。
   - 生成并打分候选。
   - 写出 txt 配置并尝试复制到共享盘。
   - 更新图表和状态提示。
2. 点击“记录当前 Shot”
   - 缓存单发能量。
   - 达到目标重复数后自动提交。
3. 点击“按均值提交当前点”
   - 计算 mean/std/var。
   - 追加到 `lhs_data.csv`。
   - 重新计算权重与训练评估。
   - 推进 `shot_id`，进入下一轮。

## 9. 文件输出与共享机制

### 9.1 推荐配置 txt
`save_dm_txt` 每次推荐生成：

1. 本地文件：`config/YYYYMMDD_HHMMSS_shotid.txt`
2. 文本结构：
   - 第一行：52 维电压（制表符分隔）
   - 第二行：`Set-up` 时间戳

### 9.2 Windows 共享复制
若 `COPY_TXT_TO_WINDOWS_SHARE = True`，会复制到 `/Volumes/BO0612`（映射 Windows `C:\BO0612`）。
复制失败会进入运行日志，便于排查挂载或权限问题。

## 10. 评估、可视化与可追溯性

### 10.1 训练评估
`assess_training_effect` 使用随机森林交叉验证输出：

1. `cv_rmse`
2. `cv_mae`
3. `cv_r2`
4. `relative_rmse`
5. 收敛阶段与“预计还需 shot 数”

### 10.2 GUI 可视化
四个图表维度：

1. BO 迭代效果（含均值与误差条）。
2. Shot 稳定性（`shot_std` + `repeat_count`）。
3. 模型统计（CV RMSE、relative RMSE、R²、Holdout RMSE）。
4. 面形安全图（相对基准变化，含阈值线）。

### 10.3 结构化日志
系统会持久化以下文件：

1. `suanfa/runtime_logs/operation_log.csv`
2. `suanfa/runtime_logs/training_metrics.csv`
3. `suanfa/runtime_logs/latest_training_summary.json`
4. `suanfa/runtime_logs/latest_recommendation_signal.json`

这使系统具备良好的实验过程复盘能力。

## 11. 其他脚本职责

1. `config_viewer.py`：校验任意配置文件相对基准是否安全。
2. `import_initial_surface_to_excel.py`：把 `00102.txt` 转为与 `lhs_data.csv` 列结构对齐的 Excel。
3. `test_share.py`：单独测试共享盘写入链路。
4. `stats_calculator.py` 与 `test.py`：独立小脚本，不参与 BO 主闭环。

## 12. 核心算法特点总结
该项目的算法特色可以概括为四点：

1. 强约束先行：任何推荐都满足全局边界和相对基准阈值。
2. 异方差建模：显式建模 shot 波动，避免只看均值导致决策冒进。
3. 自适应搜索：信赖域随优化进展动态收缩或放宽。
4. 实验友好闭环：多发 shot 缓冲、均值提交、日志追踪和共享文件下发完整打通。

综合来看，该系统不是“纯数学 BO 演示”，而是面向真实实验执行约束的工程化贝叶斯优化平台。
