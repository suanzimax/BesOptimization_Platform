# BesOptimization_Platform

**SID4 变形镜面形实验台**　|　[运行演练](#快速开始) · [查找面形](#面形文件在哪里) · [现场验收](docs/field.md) · [算法说明](docs/algorithm.md) · [测试记录](docs/validation.md)

在网页上录入本轮的一发或多发质子数，平台就能把结果和本轮面形关联起来，重新拟合贝叶斯优化模型，生成下一份 52 路 TXT。只有回读核对通过，页面才会开放下一次录入。

![从本轮实验结果开始，经过推荐、传输、计划核对和双次软件回读，进入下一轮](docs/loop.svg)

> **先看验证范围**　仓库可以在 Windows 11 上用合成数据完成两轮演练。测试用到了 Windows 原生的保存和打开对话框，镜控窗口由测试程序模拟。Win7 原厂软件已返回三份真实 Save 导出。第四次保存前工作站因焦点变化停止，尚未验证实际 Load、恢复和 Apply。图中的设备步骤是设计流程。软件导出的电压值也不能代替独立光学测量。

## 快速开始

**主程序是 [station_server.py](SID4_Work/BO/station_server.py)**。第一次使用请从下面的演练开始。它会生成独立目录，原始代码目录里无需放入设备数据。演练无需 Win7、Bitvise 或外网模型账号。

### 1. 准备环境

在 Windows 11 桌面使用 PowerShell、Git、64 位 Python 3.13（含 Tk）和 .NET Framework 4.x 的 C# 编译器及 WPF 程序集。验证环境为 Python 3.13.9。只有获取代码和安装依赖需要下载。

```powershell
git clone https://github.com/suanzimax/BesOptimization_Platform.git
Set-Location BesOptimization_Platform
py -3.13 -m venv .venv
$py = (Resolve-Path .\.venv\Scripts\python.exe).Path
& $py -m pip install -r requirements.txt
Test-Path "$env:windir\Microsoft.NET\Framework\v4.0.30319\csc.exe"
```

最后一行应返回 `True`。若没有 `py` 启动器，可用本机 Python 3.13 的完整路径创建虚拟环境。以下命令沿用同一 PowerShell 窗口中的 `$py`。

### 2. 生成演练数据并打开网页

```powershell
& $py -B -X utf8 tools\prepare_demo.py
Set-Location .\generated\demo\SID4_Work\BO
& $py -B -X utf8 station_server.py --open
```

看到 `Ready` 后再启动服务。浏览器应打开 [本机演练页面](http://127.0.0.1:8795/)。顶部标明“离线演练 · 合成数据”。保持终端打开，结束时按 `Ctrl+C`。下次使用可直接从演练目录启动服务。更新源码后，先关闭演练服务，再从仓库根目录重新运行 `prepare_demo.py`。

脚本用固定随机种子生成 34 行训练样本、合成基准、测试面形和镜控示意图，编译回放程序，并运行四折分组评估。生成目录带有 `DEMO_ONLY` 标记，网页禁用了设备连接和实验准备选项。**不要将演练目录中的程序或数值用于设备。**

### 3. 做完一次回填

1. 打开 **工作台**。首次启动会生成第 01 轮面形。在“52 路数值”查看目标，点击“下载 TXT”保存一份。
2. 等待“模拟核验”完成，输入 `11500000 12000000`。空格分隔表示同一面形下的两发测量。不同面形的发次要分开录入。
3. 单击 **记录并推荐下一轮**。示例均值为 **11,750,000**。页面进入第 02 轮，任务编号和 TXT 文件名应变化。
4. 在 **实验记录** 检查上一轮均值并导出 CSV。在 **日志与调试** 检查任务编号、目标摘要、回读和耗时。若上次场次已恢复，点 **新建场次 → 离线演练 → 生成首轮面形** 可重新练习。

## 面形文件在哪里

最直接的办法是打开 **工作台 → 打开文件夹**。要取当前这一轮就点 **下载 TXT**。同一个场次会保留多份 TXT，按网页显示的任务编号找，避免按修改时间猜测。

| 位置 | 路径或文件名 | 用途 |
|---|---|---|
| Win11 演练 | `generated/demo/SID4_Work/web_sessions/demo-<场次号>/<job>.txt` | 合成数据的推荐结果 |
| Win11 现场私有副本 | `SID4_Work/web_sessions/field-<场次号>/<job>.txt` | 本轮正式推荐 |
| Win7 仅传输 | `C:\DMTransfer\SID4_Exchange\PLAN_<job>.txt` | 仅表示文件送达并回读 |
| Win7 受控执行 | `C:\DMTransfer\SID4_Exchange\<sid>-<job>.txt` | 和本次接收会话绑定的目标 |
| 场次目录 | `rounds.sqlite`、`measurements.csv`、`timings.jsonl` | 任务与回读原文、训练及回填表、各阶段时间 |

`job` 是本轮任务编号，`sid` 是 Win7 接收会话编号。现场私有副本使用 [本机实验台](http://127.0.0.1:8794/)，端口与演练隔离。已配置的现场副本也可用 [打开网页实验台.cmd](SID4_Work/打开网页实验台.cmd) 启动，需确保 `python` 指向安装好依赖的环境。

## 设备是怎样核验的

下图展示受控场次。仅传输模式只执行 TXT 传输和文件回读，离线演练使用独立模拟器。现场准备、确认顺序及停止条件见 [Win7 现场验收手册](docs/field.md)。

```mermaid
sequenceDiagram
    participant W as Win11 网页
    participant B as 优化与记录服务
    participant S as Win7 工作站
    participant D as SID4 镜控
    W->>B: 本轮实测结果
    B->>B: 按任务入库并生成下一份 TXT
    B->>S: 发布目标并回读字节，再发 job
    S->>D: 导出左侧原值，右侧 Load 和 Save
    S-->>B: before、right 和 plan
    alt 计划不符或预检失效
        B-->>W: 暂停核查，不发 go
    else 计划匹配并仍在授权范围内
        opt 左侧原值与目标不同
            B->>S: 一次性 go
            S->>D: 写入意图记录后执行一次 Apply
        end
        D-->>S: 左侧独立导出两次
        S-->>B: left1、left2、done、closed 和耗时
        B-->>W: 两份回读均一致后开放录入，否则暂停
    end
```

| 页面 | 实际能查到什么 |
|---|---|
| 工作台 | 任务进度、目标插值示意图、52 路整数、文件名和下一步 |
| Win7 镜控 | 帧序号、连接状态、工作站日志、预检回执。画面在线只说明能收到画面 |
| 实验记录 | 各轮任务、逐发记录、均值、CSV 导出和场次切换 |
| 模型评估 | 相同面形分到同一折的四折验证，比较均值基线、原版和校准版的 MAE 与 RMSE |
| 日志与调试 | 任务摘要、核对证据、事件、不同阶段的最近耗时和中位数。样本数达到 20 后才显示 P95 |

### 算法与实验助手

- [model.py](SID4_Work/BO/model.py) 使用高斯过程，根据测量波动和重复次数估计不确定性。[bench_bo.py](SID4_Work/BO/bench_bo.py) 负责网页的模型拟合与候选推荐。原版用于现场，校准版只开放离线对照。
- [sid4_profile.py](SID4_Work/BO/sid4_profile.py) 校验通道顺序、基准偏差、固定通道、标记和时间格式。编号从 0 开始，`a0–a9` 可调，`a10–a51` 固定。网页插值图展示目标指令，不代表测得的波前。
- 右侧助手自动汇总重复性、预测不确定度及当前阶段。主动提问时才调用 Win11 上已安装、登录且支持所需参数的 Codex CLI。问题、最近对话和场次统计摘要可能发给模型服务，请先确认数据允许外发。助手没有设备控制接口，离线推荐和核验不依赖它。
- [原版算法说明](docs/algorithm.md) 对应旧版 Tk 界面和算法设计。网页实际的数据路径、约束与控制流程以本页及当前源码为准。

### 训练表格式

CSV 使用 UTF-8，首行严格按下面的顺序排列，`a0…a51` 要展开成 52 列。可以参考演练生成的 `BO/lhs_data.csv` 的表头。

```text
a0,a1,…,a51,energy,shot_mean,shot_std,repeat_count,shot_var,repeat_values
```

每行表示一个面形的测量组。`energy` 在本项目里存放优化目标，即平均质子数，单位为个。多发原始值用逗号拼接，整个 `repeat_values` 字段要用 CSV 双引号包住。正式场次需要同一实验条件下的 2–500 行数据，至少两种面形且目标有变化。离线四折评估至少需要四种不同面形。训练用的重复观测会保留，评估脚本单独去掉完全相同的记录。

## 如何自行验证

在已准备好的 `generated/demo/SID4_Work/BO` 目录运行，沿用上面的 `$py`。先结束演练网页进程。最后一项会打开本机测试窗口，需要可见的 Windows 桌面，运行期间不要切换焦点。

```powershell
& $py -B -X utf8 -m unittest -v test_station_server test_sid4_loop test_experiment_gui test_mirror_view test_preview_receipts
& $py -B -X utf8 bench_latency.py
& $py -B -X utf8 gui_loop_check.py
```

**通过判据**　测试套件结尾显示 `OK`，延时脚本完成 16 轮，窗口测试输出 `PASS` 且 `../replays/gui-fixture/result.json` 含 `LOCAL_ONLY_PASS`。详细次数、耗时和异常测试见 [验证记录](docs/validation.md)。

## 代码导航

| 文件或目录 | 作用 |
|---|---|
| [tools/prepare_demo.py](tools/prepare_demo.py) | 合成演练数据、编译测试程序、生成评估结果 |
| [BO/station](SID4_Work/BO/station) | 网页 HTML、CSS 和 JavaScript |
| [BO/sid4_loop.py](SID4_Work/BO/sid4_loop.py) | 轮次状态、SQLite 事务、逐路回读、重复提交保护 |
| [BO/sid4_link.py](SID4_Work/BO/sid4_link.py) · [station_control.py](SID4_Work/BO/station_control.py) | SFTP 文件交换、会话和现场预检 |
| [receiver](SID4_Work/receiver) | Win7 工作站、原厂窗口适配、协议回放和本地 Windows 测试窗 |
| [BO/main.py](SID4_Work/BO/main.py) · [experiment.py](SID4_Work/BO/experiment.py) | 旧版 Tk 主界面和命令行入口 |
| [AgentLab](SID4_Work/AgentLab) · [DM-Lab](SID4_Work/DM-Lab) | 历史实验与助手原型，各有独立依赖和数据要求 |
| [extras](extras) | LHS、TIFF 数据分析、旧版面形检查工具及原始交接包校验脚本 |

仓库不包含实测数据、基准面形、设备截图、账号凭据、已编译程序、第三方安装包及历史运行目录。`SID4_Work/check_offline.py` 和 `extras/archive` 面向原始私有交接包，后者需放在交接包的 `11_Environment` 下使用。新用户只需执行上面的合成演练步骤。
