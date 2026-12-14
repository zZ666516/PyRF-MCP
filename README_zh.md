# PyRF-MCP

**给射频工程师和 AI 智能体使用的计算与验证工具**

[English](README.md) · [示例报告](docs/demo/report.md) · [Nexxim 联算手册](docs/aedt_2025r2_guide.md) · [MIT 许可](LICENSE)

从两端口 S 参数出发，先检查稳定性，再综合匹配网络，最后用标准料号数值和元件公差检验设计。项目也可以独立计算接收机链路预算和移相器量化误差。9 个工具通过本机 MCP stdio 提供服务。装好 Python 依赖后，离线模式无需 Ansys、仪器、模型密钥或外部服务。

![Ansys AEDT 2025 R2 Circuit 导出的 SAV-541+ n78 输入匹配原理图](docs/images/aedt_n78_schematic.png)

**SAV-541+ · 3.30–3.80 GHz · Ansys AEDT 2025 R2**

PyAEDT 按 [n78 配置](configs/commercial_sav541_n78.yaml)搭建了这套 π 型网络。R1、R3、R5 表示元件损耗，R7 是 1.2 Ω 阻尼电阻。带内最差输入回波损耗从 **3.70 dB 提升到 16.44 dB**。[查看 Nexxim 101 点联算结果](docs/images/sav541_nexxim_n78.png)。

## 快速开始

在仓库根目录激活 Python 3.10 或更高版本的虚拟环境，执行以下命令。

```sh
python -m pip install -e .
pyrf-mcp demo
python examples/demo_mcp_client.py
```

打开 `runs/demo/report.md` 查看图表，`results.json` 保存计算值，`matched.s2p` 保存级联后的两端口。示例客户端会自行启动服务器。日常使用时，让 MCP 客户端启动 `pyrf-mcp serve`。

## 示例设计的瓶颈在哪里？

[GaAs pHEMT 模型](data/sample_lna_gaas.s2p)的输入匹配较差。从源到器件依次接入 **0.68 pF 并联电容、1.3 nH 串联电感、0.20 pF 并联电容**，5.5–6.1 GHz 内最差回波损耗从 7.09 dB 提高到 16.82 dB。此时电感公差对模拟良率的影响值得优先检查。

| 工程问题 | [参考运行结果](docs/demo/results.json) |
|---|---|
| 哪段频率需复查端接？ | 0.47–3.57 GHz 的采样点未满足无条件稳定判据。5.8 GHz 处 K = 1.256，μ = 1.225。 |
| 有限 Q 付出多少代价？ | 与同标称值的理想元件相比，前向增益最多下降 0.352 dB。匹配后带内最低增益为 11.97 dB。 |
| 首先失效的是哪个指标？ | 1000 次抽样中有 807 次在所有频点同时满足 RL ≥ 15 dB 和增益 ≥ 11.5 dB。193 次失效均由回波损耗引起。 |
| 接收机受哪些级限制？ | 5.8 GHz 示例中，LNA 贡献 45.28% 的新增噪声，IFA 贡献 57.43% 的级联 IIP3 倒数。 |
| 4 位移相器有什么影响？ | 28 GHz 扫描切面峰值副瓣从 −31.93 dB 升到 −23.28 dB。指令角 27°，实际主瓣指向 26.9°。 |

给 `optimize_matching` 传入 `{"spec":{"tol_l":0.02}}` 即可复算。保持 E24 标称值和电容 ±2% 不变，电感公差从 ±5% 收紧至 ±2% 后，参考运行中 1000 次抽样全部合格。两次抽样的 95% Wilson 区间分别为 78.14–83.03% 和 99.62–100%。区间描述给定分布下的抽样不确定度，实际生产还受 PCB 寄生、批次差异和温度影响。

![有限 Q 匹配结果](docs/demo/matching.png)

![史密斯圆图和稳定因子](docs/demo/stability.png)

## Commercial Device Validation (Mini-Circuits SAV-541+ × Ansys AEDT 2025 R2)

**回波损耗达标后，电路是否稳定？** 在 3 V / 60 mA 偏置下，仅使用三个电抗元件就能达到 n78 回波损耗目标，但仍有 46 个频点不满足无条件稳定判据。在器件输入端串接 **1.2 Ω 阻尼电阻**后，设计频段的 101 个频点全部满足判据，带内最低前向增益较去掉电阻时下降 0.41 dB。

[n78 配置](configs/commercial_sav541_n78.yaml)将固定阻尼电阻计入负载，优化 E24 低通 π 型网络。从 50 Ω 信号源到器件，依次为 **并联 0.91 pF → 串联 0.51 nH → 并联 0.91 pF → 串联 1.2 Ω**，输出端接 50 Ω。在 3.55 GHz 处假设电感 Q = 38、电容 Q = 120，扫频时固定相应的串联等效电阻。

| 3.30–3.80 GHz · 101 个频点 | 裸器件 | 同一 π 网络去掉阻尼电阻 | 最终 π 网络加阻尼电阻 |
|---|---:|---:|---:|
| 最差输入回波损耗 (dB) | 3.70 | 15.06 | **16.44** |
| 最低 S21 (dB) | 12.33 | 14.52 | **14.12** |
| 最小 K | 0.9640 | 0.9798 | **1.0543** |
| 最小 μ | 0.9419 | 0.9676 | **1.0885** |
| 最小 μ′ | 0.9779 | 0.9610 | **1.1097** |
| 未满足无条件稳定判据的频点数 | 93 | 46 | **0** |

![SAV-541+ 匹配与前向增益](docs/images/sav541_n78_matching.png)

**容差分析**　采用独立均匀分布，L ±5%、C ±2%、R ±1%，随机种子为 252。1000 次抽样均在全部设计频点满足 RL ≥ 15 dB、S21 ≥ 14 dB，也全部满足两端口稳定判据。模拟良率的 95% Wilson 区间为 99.62–100%。模型未计入 PCB 寄生、偏置变化和器件批次离散性。本次目标为输入匹配和增益，未做最低噪声系数优化。

**全频段检查**　厂商文件格式为 `# GHZ S MA R 50`，0.1–18 GHz 共 401 个频点。独立进行幅相转换后，逐项核对了 1604 个复数 S 参数。解析器排除 `!BEGIN NDATA` 中的 12 行噪声参数。裸器件在 0.1 GHz 处 K 和 μ 分别低至 0.0536 和 0.0241。未满足无条件稳定判据的采样点位于 0.1–3.72475 GHz、10.34775 GHz 单点及 10.61625–18 GHz。加入匹配网络后，**0.1–2.785 GHz 仍需检查实际端接和偏置网络**。区间端点取自原始采样点。将固定 ESR 模型延伸到 18 GHz 仅用于数值核对。

![SAV-541+ 全频段与带内稳定性](docs/images/sav541_stability.png)

**两次独立的 Nexxim 求解**　第一套 Circuit 工程直接导入厂商原文件，在原始 401 个频点求解。第二套工程将实部与虚部分别插值到 5 MHz 步长的 n78 公共网格。两次使用同一套元件。下表按每项 S 参数列出 Python 与 Nexxim 在对应频率网格上的最大复数绝对差。

| 扫频范围 | S11 | S12 | S21 | S22 |
|---|---:|---:|---:|---:|
| 原始 401 点 | 1.249e−13 | 7.996e−15 | **1.772e−12** | 1.801e−14 |
| n78 共 101 点 | 3.473e−14 | 3.881e−15 | **2.169e−13** | 2.262e−14 |

![原文件直接导入的交叉验证](docs/images/sav541_nexxim_native.png)
![n78 频段叠图与复数误差](docs/images/sav541_nexxim_n78.png)

### 下载原文件并复现

1. 打开 [Mini-Circuits SAV-541+ 产品页](https://www.minicircuits.com/WebStore/dashboard.html?model=SAV-541%2B)或下载[厂商 S 参数 ZIP](https://www.minicircuits.com/pages/s-params/SAV-541+_S2P.zip)，选取压缩包根目录中的 `SAV_541_S2_3V_60mA.s2p`。文件头署名为 Modelithics，日期为 2008 年 6 月。对应偏置见[厂商数据手册第 9 页](https://www.minicircuits.com/pdfs/SAV-541%2B.pdf#page=9)。
2. 创建 `data/commercial/`，将文件原样解压到该目录。示例会核验 SHA-256 `18c6f651eefe595ae3771cbf5cc41d7e743b8fc1d3cd0d7c05471fad98816e94`。厂商原始数据不进入 Git 和发布包，使用时遵循第三方条款。内置合成示例仍可独立运行。
3. 在仓库根目录运行前两条命令即可完成离线计算。后两条命令需要[本机 Circuit 授权和 AEDT 环境](docs/aedt_2025r2_guide.md)。

```sh
python -m pip install -e .
python examples/run_commercial_sav541.py

python -m pip install -e ".[aedt]"
python examples/run_commercial_sav541.py --aedt --figures docs/images
```

在 `runs/sav541/` 下查看 `results.json`、`device_stability.csv` 和 `native/`、`n78/` 两套工程。工程目录包含器件数据，请保留在本地。只有生成的图表写入 `docs/images/`。两端共享器件数据与元件模型，联算验证数值一致性，实物性能仍需独立测试。

## 系统架构

```mermaid
flowchart LR
  A[Cursor / Claude / Codex] <-->|JSON-RPC stdio| B[FastMCP]
  B --> C[Pydantic v2]
  D[CLI + YAML] --> C
  C --> E[RF engine]
  F[Touchstone / pHEMT] --> E
  E --> G[Markdown · S2P · JSON · PNG]
  E -->|BOM + S2P| H[Isolated PyAEDT worker]
  H --> I[Circuit 2025 R2 · Nexxim]
  I -->|Complex S matrix| J[Error analysis]
  E --> J
  J --> G
  B --> K[Optional VISA trace]
```

CLI 为协议写入器保留独立文件描述符，Python 输出和原生标准输出均转往 stderr。求解器运行在独立子进程，启动信息写入 `worker.log`。服务器不监听网络端口，也无需绑定模型服务。

## 接入智能体

在 Cursor 或 Claude Desktop 的配置中合并以下对象。如果桌面客户端没有继承虚拟环境，请把命令改为该环境中 `pyrf-mcp` 可执行文件的绝对路径。

```json
{
  "mcpServers": {
    "pyrf": { "command": "pyrf-mcp", "args": ["serve"] }
  }
}
```

[Codex](https://developers.openai.com/codex/mcp/) 可使用下面的 TOML。较长的超时用于等待 AEDT 冷启动。[客户端配置示例](configs/mcp_client_examples.json)还提供命令行注册方式。

```toml
[mcp_servers.pyrf]
command = "pyrf-mcp"
args = ["serve"]
tool_timeout_sec = 600
env_vars = ["ANSYSEM_ROOT252", "PYRF_DATA_DIR", "PYRF_OUTPUT_DIR"]
```

`PYRF_DATA_DIR` 指定可读取的两端口目录，`PYRF_OUTPUT_DIR` 指定可写的结果目录。默认使用服务器工作目录下的 `data` 和 `runs`。省略 `file` 时使用内置模型。显式指定的文件必须位于数据目录内，扩展名为 `.s2p`，大小不超过 32 MiB。

| 工具 | 参数示例 |
|---|---|
| `inspect_touchstone` | `{"frequency_ghz":5.8}` |
| `analyze_stability` | `{"frequency_ghz":1,"gain_db":17}` |
| `synthesize_l_match` | `{"frequency_ghz":5.8,"load_r_ohm":26.3,"load_x_ohm":-24.4}` |
| `optimize_matching` | `{"spec":{"sections":2,"topology":"t","series":"E96","trials":500}}` |
| `calculate_link_budget` | `{"preset":"rx28"}`，也可提供完整的 `receiver` |
| `design_phased_array` | `{"spec":{"nx":8,"ny":8,"scan_deg":30,"azimuth_deg":45,"phase_bits":5}}` |
| `generate_report` | `{}`，在新目录生成报告 |
| `verify_aedt` | `{}` 检查环境，`{"run":true}` 执行联算。传入已有设计的 `parts` 和 `ref_hz` 可复核同一份物料清单。 |
| `read_vna_trace` | `{}` 读取已配置的通道，未配置时返回安装提示 |

**工程师**　先扫完整个样例文件，再帮我选 5.8 GHz 的匹配元件。哪些指标值得优先改？

**智能体**　0.47–3.57 GHz 需检查偏置网络和带外端接。5.8 GHz 匹配电路的标称结果满足双门限。容差抽样的失效全部来自回波损耗，建议先比较两档电感公差。

**工程师**　再看 28 GHz 阵列换用 4 位移相器后的性能，给我结果图。

**智能体**　主瓣偏移 −0.1°，峰值副瓣升高 8.65 dB。可结合[方向图](docs/demo/array.png)和[各阵元相位指令](docs/demo/results.json)复查量化误差。

![方向图和相位指令](docs/demo/array.png)

## 模型和计算约定

- **两端口**　示例采用 105 mS 延迟跨导、48 fF 栅漏反馈电容、源极退化及封装引线构建，属于小信号合成数据。运行 `pyrf-mcp generate-sample --output data/sample_lna_gaas.s2p` 可重新生成。使用 Mini-Circuits、Qorvo 或 ADI 数据时，先在配置文件中设定频段，再运行 `pyrf-mcp demo --s2p data/device.s2p --configs configs`。支持 Touchstone 1.x 的 RI、MA、DB 和 Hz 至 GHz 单位，顺序为 S11、S21、S12、S22，要求公共实数参考阻抗。只在已有频段内插值实部与虚部，忽略尾部噪声参数。
- **稳定性**　在常规两端口稳定性假设下，以 K > 1 且 |Δ| < 1 判断无条件稳定，同时给出 μ、μ′、源端与负载端稳定圆及原点所在区域。仅在无条件稳定时返回 MAG。MSG 输出线性比值 |S21/S12|。未定义或无穷大的标量在 JSON 中用 null 表示。风险频段需要结合真实端接继续判断。
- **阻抗匹配**　L 型解析解以源阻抗共轭值为目标。π/T 型优化在对数空间内使用 Matérn 高斯过程和期望改进，再用 Powell 细化并搜索邻近标准值。目标为带内最大 |S11| 加上最低增益每差 1 dB 对应的 0.12 惩罚。输出接匹配负载，支持 1–4 节，相邻同类元件合并。ESR 取中心频点 |X|/Q 并在扫频中固定。每次抽样独立生成均匀分布的元件偏差，同一元件的偏差在整个频段内保持不变。选料还需核对自谐振、焊盘寄生与库存。
- **接收机**　天线增益用于换算各向同性参考面和天线端口灵敏度。Friis 噪声系数以 290 K 为参考。以瓦为单位，将各级前置线性功率增益除以该级 IIP3，再求和得到级联 IIP3 倒数。输入 P1dB 使用类似的软压缩近似，输出 P1dB 扣除 1 dB 压缩量。MDS 包含所需信噪比，SFDR = ⅔ ×（IIP3 − 带内输入噪声底）。两个示例链路的参数独立设置。
- **阵列**　扫描角从阵面法线起算，方位角从 +x 向 +y 计。可用均匀、Taylor 或 Dolph–Chebyshev 加权。幅度与相位误差分别采用 dB 和度为单位的高斯分布。指向和副瓣在 0.1° 步长的扫描切面内计算，以主瓣两侧首个极小值为界。二维阵列可用 `array_factor` 计算完整 (v,u) 网格，物理可见区域满足 u² + v² ≤ 1。假设阵元各向同性且无互耦。

![接收机增益瀑布图与逐级贡献](docs/demo/receiver_1.png)

## AEDT 2025 R2 联算

```sh
python -m pip install -e ".[aedt]"
pyrf-mcp verify-aedt --check
pyrf-mcp verify-aedt
```

桥接层新建 Circuit 工程，放置电感、电容、独立 ESR、接地、两个 50 Ω 端口和重采样器件，执行 Nexxim 线性扫频。[参考任务](docs/nexxim/job.json)在 61 个频点比较全部四项复数 S 参数，最大绝对差为 **1.111 × 10⁻¹³**。双方共享器件数据与损耗模型，这项验证覆盖建图和网络求解的一致性，实物相关性仍需独立测量。

![Python 与 Nexxim 交叉验证](docs/nexxim/comparison.png)

[Windows 联算手册](docs/aedt_2025r2_guide.md)包含图形模式、日志与排错说明。如需只读采集 [Keysight ENA 的 ASCII 轨迹](https://helpfiles.keysight.com/csg/e5071c/programming/command_reference/format/scpi_format_data.htm)，请安装 `.[vna]` 和 VISA 运行库，设置 `PYRF_VNA_RESOURCE`，在仪器上选中已校准的通道 1 轨迹并设为 ASCII。工具读取当前数据，不改变设置或触发新扫频。

## 开发与测试

```sh
python -m pip install -e ".[test]"
python -m pytest -q
ruff check src tests examples
python -m pip wheel --no-deps --wheel-dir dist .
```

[CI 配置](.github/workflows/ci.yml)覆盖 Windows、macOS 和 Linux 的 Python 3.10、3.12。离线测试回放已保存的 Nexxim 结果，校验工具 Schema，并使用[官方 SDK](https://github.com/modelcontextprotocol/python-sdk/tree/v1.x)实测 stdio。[独立脚本](examples)可分别运行每个模块。不同版本数值库可能选择相邻的标准值，比较结果时应先核对物料清单。
