# AEDT 2025 R2 · Circuit / Nexxim

[English project overview](../README.md) · [中文项目说明](../README_zh.md) · [Reference errors](nexxim/errors.json)

The default installation runs all RF calculations without Ansys. A live run requires a local Electronics Desktop installation, its Circuit solver entitlement, and PyAEDT in the **same interpreter** as the CLI. The project uses the [PyAEDT Circuit API](https://aedt.docs.pyansys.com/version/stable/API/_autosummary/ansys.aedt.core.circuit.Circuit.html) and a new desktop session. Existing designs are never selected.

## Windows setup

Use 64-bit CPython in PowerShell. The example uses Python 3.10. For 3.11 change the interpreter selector to `py -3.11`. [PyAEDT compatibility information](https://pypi.org/project/pyaedt/) lists interpreter and release support. The Windows reference study was exercised with Python 3.10 / PyAEDT 1.10.0 and Python 3.12 / PyAEDT 1.9.0.

```powershell
py -0p
py -3.10 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -e ".[aedt,test]"
Get-Item Env:ANSYSEM_ROOT252
Test-Path (Join-Path $env:ANSYSEM_ROOT252 "ansysedt.exe")
.\.venv\Scripts\pyrf-mcp.exe verify-aedt --check
```

If the installer did not export the variable, set the installation directory in the launching shell. Use the folder that contains your actual `ansysedt.exe`.

```powershell
$env:ANSYSEM_ROOT252 = "C:\Program Files\ANSYS Inc\v252\AnsysEM"
.\.venv\Scripts\pyrf-mcp.exe verify-aedt --configs configs --output runs\circuit
```

You can also run `.\.venv\Scripts\python.exe examples\run_aedt_cross_validation.py`. A check only looks for the SDK and executable. A successful solve confirms license access for that run. The CLI writes diagnostics to stderr and returns exit code 2 for unavailable, failed or mismatched verification.

## Schematic and sweep

1. Set the optimization band and BOM constraints in [lna_matching_opt.yaml](../configs/lna_matching_opt.yaml). Use `--s2p data/device.s2p` to supply a 50 Ω Touchstone 1.x two-port. Keep both requested sweeps inside the source data.
2. [aedt_2025r2.yaml](../configs/aedt_2025r2.yaml) selects version `"2025.2"`, a 5.5–6.1 GHz linear count sweep with 61 points, an absolute complex limit of 0.001 and a 480 s worker timeout. Set `non_graphical: false` before launching to record schematic placement. The dedicated session closes after results have been saved. Open the saved project to review the final layout.
3. The Python side resamples the DUT once and writes `device.s2p`. The CLI fixes ESR at the optimization center. Each reactance becomes an ideal component in series with R = |X(f₀)| / Q. The bridge draws the ladder from P1 toward the DUT, grounds each shunt branch, and connects DUT pin 2 to P2. Component values in `job.json` use H, F and Ω.
4. NexximLNA solves the same grid. The postprocessor reads real and imaginary parts of all four S terms. Unexpected grids, incomplete results and missing solutions fail verification. No extrapolation or replay is used for a live run.

For MCP set a client tool timeout above the worker timeout and forward `ANSYSEM_ROOT252` and any required license variables locally. Use `verify_aedt` with `{"run":true}`. To verify a previous optimization, send the returned `parts` and `ref_hz`, the same input `file` and the desired `spec` sweep. The reference job below is directly reusable with the bundled DUT.

```json
{
  "run": true,
  "ref_hz": 5800000000,
  "parts": [
    {"kind": "C", "placement": "shunt", "value": 6.8e-13, "q": 120},
    {"kind": "L", "placement": "series", "value": 1.3e-9, "q": 38},
    {"kind": "C", "placement": "shunt", "value": 2e-13, "q": 120}
  ]
}
```

## What to inspect

Each run receives a fresh `aedt_*` directory beneath the output folder. Keep `PyRF.aedt`, its result directories and `device.s2p` together. The AEDT project may embed an absolute model path. If you move the project, relink the two-port or regenerate it. Keep machine-specific projects and logs out of a public repository.

| File | Interpretation |
|---|---|
| [job.json](nexxim/job.json) and [device.s2p](nexxim/device.s2p) | Exact BOM, Q reference, sweep and DUT samples |
| [python.s2p](nexxim/python.s2p) and [nexxim.s2p](nexxim/nexxim.s2p) | Independent network evaluations at identical reference planes |
| [errors.json](nexxim/errors.json) | Per-term maximum and RMS of the complex difference magnitude, plus peak absolute dB difference |
| [comparison.png](nexxim/comparison.png) | S11/S21 overlay and residuals of all four terms, plotted with a 10⁻¹⁶ display floor |
| `worker.log` | Local solver messages, initialization and tracebacks |

The acceptance criterion is max over frequency and port pairs of |Sᵖʸ − Sᴬᴱᴰᵀ| ≤ `max_complex_error`. The recorded run reached 1.111 × 10⁻¹³. The dB figure uses a −300 dB display floor and is diagnostic because deep nulls amplify relative error. Offline regression uses the saved export with a 10⁻⁹ tolerance to allow text roundoff.

![Reference comparison](nexxim/comparison.png)

## Troubleshooting / 常见排错

| Symptom | Action |
|---|---|
| `unavailable` | 确认 MCP 启动的解释器也安装了 `.[aedt]`，并能看到 `ANSYSEM_ROOT252`。桌面客户端可能没有继承终端变量。 |
| License or launch failure | 在同一 Windows 账户下手动打开 Circuit，检查许可证和 `worker.log`。若日志提示缺少服务包，请按本机 Ansys 部署要求更新。 |
| No visible window | 在实际使用的配置目录里将 `non_graphical` 改为 `false`。MCP 可传 `spec.non_graphical=false`。 |
| Timeout | 检查新建会话是否仍在启动，分别调整客户端和求解器超时。若工作进程被中止，先辨认本次会话，再关闭遗留实例。 |
| Missing S terms | 核对 P1、P2、地、支路接点和 DUT 端口顺序，确认 RFVerify 已求解且频率单位正确。 |
| `mismatch` | 对照双方 S2P，先核对参考面、元件单位、拓扑、ESR 参考频率和扫频点，再看复数误差。深陷波处优先检查线性复数差。 |
| Unexpected text on the protocol pipe | 客户端直接启动 `pyrf-mcp serve`。不要在包装脚本中打印横幅或将 stderr 合并到 stdout。 |
