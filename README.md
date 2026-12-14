# PyRF-MCP

**RF design tools for AI agents and Python engineers**

[中文说明](README_zh.md) · [Reference study](docs/demo/report.md) · [Nexxim verification](docs/aedt_2025r2_guide.md) · [MIT license](LICENSE)

PyRF-MCP reads a two-port, checks stability, synthesizes an input match, and evaluates the parts a board can actually use. It also budgets receiver chains and estimates beam degradation from phase rounding. Nine tools run over local MCP stdio. The Python engine works offline after installation, without a solver, API key, instrument or service.

![SAV-541+ n78 input match exported from Ansys AEDT 2025 R2 Circuit](docs/images/aedt_n78_schematic.png)

**SAV-541+ · 3.30–3.80 GHz · Ansys AEDT 2025 R2**

PyAEDT built this π network from the [n78 configuration](configs/commercial_sav541_n78.yaml). R1, R3 and R5 model component loss. R7 provides 1.2 Ω of damping. Worst input return loss improved from **3.70 to 16.44 dB**. [See the 101-point Nexxim comparison](docs/images/sav541_nexxim_n78.png).

## Quick start

Use Python 3.10 or newer in a virtual environment. From the checkout run

```sh
python -m pip install -e .
pyrf-mcp demo
python examples/demo_mcp_client.py
```

Open `runs/demo/report.md` to review the design, `results.json` for the values, and `matched.s2p` for the cascaded two-port. The client launches its own server. For a persistent connection configure your client to run `pyrf-mcp serve`.

## What limits the reference design?

The [synthetic GaAs pHEMT](data/sample_lna_gaas.s2p) has a weak input match. A 0.68 pF shunt capacitor, 1.3 nH series inductor and 0.20 pF shunt capacitor improve the worst return loss over 5.5–6.1 GHz from **7.09 to 16.82 dB**. The inductor tolerance then dominates the yield decision.

| Question | Result from the [reference run](docs/demo/results.json) |
|---|---|
| Where should I check terminations? | 0.47–3.57 GHz on the sampled device grid. At 5.8 GHz, K = 1.256 and μ = 1.225. |
| How much gain does finite Q cost? | Up to 0.352 dB relative to the same component values without ESR. Minimum matched gain is 11.97 dB. |
| Which specification fails first? | 807 of 1,000 builds meet RL ≥ 15 dB and gain ≥ 11.5 dB at **every** frequency. All 193 failures miss RL. |
| Which receiver stages dominate? | At 5.8 GHz the LNA contributes 45.28% of added noise and the IFA contributes 57.43% of inverse IIP3. |
| What do four phase bits cost? | In the 28 GHz scan cut the peak sidelobe moves from −31.93 to −23.28 dB. The beam points at 26.9° for a 27° command. |

Use `optimize_matching` with `{"spec":{"tol_l":0.02}}` to repeat the study with tighter inductors. In the reference environment the same E24 network gave 1,000 of 1,000 successes, compared with 807 at ±5%. The 95% Wilson intervals are 99.62–100% and 78.14–83.03%. These describe sampling uncertainty under the specified distributions. Board parasitics, vendor spreads and temperature can change the result.

![Finite-Q matching results](docs/demo/matching.png)

![Stability regions and Smith chart](docs/demo/stability.png)

## Commercial Device Validation (Mini-Circuits SAV-541+ × Ansys AEDT 2025 R2)

**Can a nominal match hide a stability problem?** At 3 V / 60 mA, the three reactive elements alone meet the n78 return-loss target, yet 46 of 101 points still fail the unconditional stability test. A **1.2 Ω series resistor at the device input** brings the full design band above the stability boundary at the cost of 0.41 dB in minimum forward gain.

The [n78 configuration](configs/commercial_sav541_n78.yaml) optimizes an E24 π network with that resistor included in the load. From the 50 Ω source, place a **0.91 pF shunt capacitor → 0.51 nH series inductor → 0.91 pF shunt capacitor → 1.2 Ω series resistor** before the device. Terminate port 2 in 50 Ω. At 3.55 GHz, assume Q = 38 for L and 120 for C. The corresponding series resistances stay fixed across frequency.

| 3.30–3.80 GHz · 101 points | Bare device | Same π without R | Final π + R |
|---|---:|---:|---:|
| Worst input return loss (dB) | 3.70 | 15.06 | **16.44** |
| Minimum S21 (dB) | 12.33 | 14.52 | **14.12** |
| Minimum K | 0.9640 | 0.9798 | **1.0543** |
| Minimum μ | 0.9419 | 0.9676 | **1.0885** |
| Minimum μ′ | 0.9779 | 0.9610 | **1.1097** |
| Points outside unconditional stability | 93 | 46 | **0** |

![SAV-541+ matching and gain](docs/images/sav541_n78_matching.png)

**Tolerance study.** All 1,000 simulated assemblies met RL ≥ 15 dB and S21 ≥ 14 dB at every design frequency. All also met the two-port stability test. Independent uniform deviations were L ±5%, C ±2% and R ±1%, seed 252. The 95% Wilson interval for simulated yield is 99.62–100%. These assumptions exclude board parasitics, bias variation and device spread. The objective is input match and gain. No noise-figure optimum is implied.

**Full-band check.** The vendor file contains 401 samples from 0.1 to 18 GHz in `# GHZ S MA R 50` format. An independent magnitude/phase conversion checked all 1,604 complex entries. The reader excludes 12 noise records in `!BEGIN NDATA`. The bare device reaches K = 0.0536 and μ = 0.0241 at 0.1 GHz. The flagged samples span 0.1–3.72475 GHz, a single point at 10.34775 GHz, and 10.61625–18 GHz. With the input network, **0.1–2.785 GHz still needs a termination and bias-network review**. Endpoints describe sampled frequencies. Extending the fixed-ESR model to 18 GHz is a numerical check only.

![SAV-541+ full-band and in-band stability](docs/images/sav541_stability.png)

**Two independent Nexxim sweeps.** The first Circuit project imports the original vendor file byte for byte at all native frequencies. The second uses a common grid interpolated in real and imaginary parts every 5 MHz. Both use the same BOM. Each cell reports the largest absolute complex difference between the Python cascade and Nexxim over the specified grid.

| Sweep | S11 | S12 | S21 | S22 |
|---|---:|---:|---:|---:|
| Native · 401 points | 1.249e−13 | 7.996e−15 | **1.772e−12** | 1.801e−14 |
| n78 · 101 points | 3.473e−14 | 3.881e−15 | **2.169e−13** | 2.262e−14 |

![Direct vendor import and complex residuals](docs/images/sav541_nexxim_native.png)
![n78 overlay and complex residuals](docs/images/sav541_nexxim_n78.png)

### Reproduce with the original file

1. Open the [Mini-Circuits SAV-541+ product page](https://www.minicircuits.com/WebStore/dashboard.html?model=SAV-541%2B) or download the [manufacturer S-parameter ZIP](https://www.minicircuits.com/pages/s-params/SAV-541+_S2P.zip). Choose the archive-root file `SAV_541_S2_3V_60mA.s2p`. Its header credits Modelithics, June 2008. The [data sheet](https://www.minicircuits.com/pdfs/SAV-541%2B.pdf#page=9) lists the corresponding bias.
2. Create `data/commercial/` and extract that file unchanged. The example checks SHA-256 `18c6f651eefe595ae3771cbf5cc41d7e743b8fc1d3cd0d7c05471fad98816e94`. The vendor data is excluded from Git and distribution archives. It remains subject to its own terms. The bundled synthetic example still runs independently.
3. Run the first two commands from the repository root for the offline case. The last two require a [licensed local Circuit installation](docs/aedt_2025r2_guide.md).

```sh
python -m pip install -e .
python examples/run_commercial_sav541.py

python -m pip install -e ".[aedt]"
python examples/run_commercial_sav541.py --aedt --figures docs/images
```

Review `runs/sav541/results.json`, `device_stability.csv`, and the `native/` and `n78/` project folders. Keep those folders local because they contain device data. Only the generated figures go to `docs/images/`. Both solvers use the same measurements and component model, so the agreement establishes numerical consistency. Physical validation still requires a built circuit.

## Architecture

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

The CLI reserves a private descriptor for the SDK protocol writer. Python output and native fd 1 go to stderr. The optional solver starts in its own process with stdout and stderr captured in `worker.log`. There is no model provider or network listener in the server.

## Connect an agent

For Cursor or Claude Desktop merge this object into your client configuration. If the application does not inherit the virtual environment, use the absolute path to its `pyrf-mcp` executable.

```json
{
  "mcpServers": {
    "pyrf": { "command": "pyrf-mcp", "args": ["serve"] }
  }
}
```

For [Codex](https://developers.openai.com/codex/mcp/) use the following TOML. The longer timeout accommodates a cold AEDT launch. [Client examples](configs/mcp_client_examples.json) also include the CLI command.

```toml
[mcp_servers.pyrf]
command = "pyrf-mcp"
args = ["serve"]
tool_timeout_sec = 600
env_vars = ["ANSYSEM_ROOT252", "PYRF_DATA_DIR", "PYRF_OUTPUT_DIR"]
```

Set `PYRF_DATA_DIR` to a directory of approved two-ports and `PYRF_OUTPUT_DIR` to a writable results folder. Defaults are `data` and `runs` under the server working directory. Omitting `file` uses the bundled model. Explicit files must resolve inside the data directory and have an `.s2p` suffix, up to 32 MiB.

| Tool | Example arguments |
|---|---|
| `inspect_touchstone` | `{"frequency_ghz":5.8}` |
| `analyze_stability` | `{"frequency_ghz":1,"gain_db":17}` |
| `synthesize_l_match` | `{"frequency_ghz":5.8,"load_r_ohm":26.3,"load_x_ohm":-24.4}` |
| `optimize_matching` | `{"spec":{"sections":2,"topology":"t","series":"E96","trials":500}}` |
| `calculate_link_budget` | `{"preset":"rx28"}` or supply a complete `receiver` |
| `design_phased_array` | `{"spec":{"nx":8,"ny":8,"scan_deg":30,"azimuth_deg":45,"phase_bits":5}}` |
| `generate_report` | `{}` creates a new directory |
| `verify_aedt` | `{}` probes availability. `{"run":true}` runs the solver. Reuse `parts` and `ref_hz` from a previous design to verify that exact BOM. |
| `read_vna_trace` | `{}` reads a configured channel or returns setup instructions |

**Engineer** — Check the 5.8 GHz demo LNA over its full file before choosing parts. Which specification should I renegotiate?

**Agent** — The file flags conditional stability below 3.58 GHz. Review the bias network and out-of-band terminations. The 5.8 GHz design clears both nominal targets. Tighten the inductor tolerance first because every simulated failure was due to return loss.

**Engineer** — Show how the 28 GHz beam changes with four phase bits and export the evidence.

**Agent** — The nominal pointing shift is −0.1°, while the highest sidelobe increases by 8.65 dB. The [pattern](docs/demo/array.png) and the [phase commands](docs/demo/results.json) show where the rounding occurs.

![Array factor and element phases](docs/demo/array.png)

## Engineering conventions

- **Two-ports.** The included example uses a delayed transconductance of 105 mS, gate feedback capacitance of 48 fF, common-source degeneration and package leads. It is an illustrative small-signal model, with no vendor measurement claim. Regenerate with `pyrf-mcp generate-sample --output data/sample_lna_gaas.s2p`. For Mini-Circuits, Qorvo or ADI parts use `pyrf-mcp demo --s2p data/device.s2p --configs configs` after setting the design band. Touchstone 1.x supports RI, MA and DB in S11, S21, S12, S22 order, common real Z₀ and Hz through GHz. Interpolation is Cartesian inside the supplied grid. Trailing noise records are excluded.
- **Stability.** Unconditional classification requires K > 1 and |Δ| < 1 under the usual two-port stability assumptions. Inspect μ and μ′ and the origin flag for each source/load plane. MAG is returned only for unconditionally stable points. MSG is the linear |S21/S12| ratio. Undefined or nonfinite scalar metrics become JSON null. A flagged band warrants termination analysis.
- **Matching.** Analytic L synthesis targets the conjugate source impedance. A Matérn Gaussian process selects log-space designs by expected improvement, then Powell refinement and a preferred-number search minimize peak |S11| plus 0.12 per dB of gain shortfall. The output is matched. Each Pi or T ladder uses one to four sections with adjacent like elements combined. Fixed ESR equals |X|/Q at the center. Each trial draws independent uniform component errors and holds them over the sweep. Check self-resonance, mounting and stock separately.
- **Receivers.** Antenna gain converts between isotropic and terminal sensitivity. Friis noise factors use T₀ = 290 K. In linear watts, reciprocal IIP3 is the sum of preceding power gain divided by stage IIP3. The corresponding input P1dB sum is a soft-compression estimate. Output P1dB includes 1 dB of compression. MDS includes the required SNR. SFDR uses two thirds of IIP3 minus the integrated noise floor difference, i.e. ⅔ × (IIP3 − floor). The two receiver presets use independent stage data.
- **Arrays.** Scan angle is signed from broadside. Azimuth runs from +x toward +y. Weights use uniform, Taylor or Dolph–Chebyshev tapers. Gaussian amplitude errors are in dB and phase errors in degrees. Pointing and sidelobes use the requested 0.1° scan cut with first-minimum boundaries. `array_factor` also evaluates a UPA on a full (v,u) grid. Restrict interpretation to u² + v² ≤ 1. Elements are isotropic and uncoupled.

![Receiver waterfall and contribution analysis](docs/demo/receiver_1.png)

## AEDT 2025 R2

```sh
python -m pip install -e ".[aedt]"
pyrf-mcp verify-aedt --check
pyrf-mcp verify-aedt
```

The bridge places L, C, explicit ESRs, grounds, two 50 Ω ports and the resampled device in a new Circuit project. Nexxim solves a linear frequency sweep. PyRF checks all four complex S-parameters against the Python cascade. With the [saved job](docs/nexxim/job.json) the largest absolute error was **1.111 × 10⁻¹³** over 61 frequencies. Both solvers share the same DUT samples and loss assumptions. This verifies network assembly and numerical consistency. Hardware correlation requires independent measurements.

![Nexxim and Python cross-validation](docs/nexxim/comparison.png)

See the [Windows guide](docs/aedt_2025r2_guide.md) for graphical mode, logs and error definitions. For optional read-only [Keysight ENA ASCII acquisition](https://helpfiles.keysight.com/csg/e5071c/programming/command_reference/format/scpi_format_data.htm), install `.[vna]` and a VISA runtime, set `PYRF_VNA_RESOURCE`, and select the calibrated channel-1 trace in ASCII mode. The tool reads the current trace without changing the instrument or triggering a sweep.

## Development

```sh
python -m pip install -e ".[test]"
python -m pytest -q
ruff check src tests examples
python -m pip wheel --no-deps --wheel-dir dist .
```

[CI](.github/workflows/ci.yml) covers Python 3.10 and 3.12 on Windows, macOS and Linux. Offline tests replay the recorded Nexxim result, validate tool schemas and exercise the [official SDK](https://github.com/modelcontextprotocol/python-sdk/tree/v1.x) over stdio. The [examples](examples) isolate each workflow. Numerical optimizers can select different preferred neighbors across library versions. Compare the saved BOM before interpreting differences.
