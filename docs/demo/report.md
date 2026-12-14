# PyRF-MCP  /  RF design study

Input **sample_lna_gaas.s2p** · 50 Ω · 981 samples · 5.5–6.1 GHz design band

## Device stability

Sampled intervals requiring a termination check — **0.47–3.57 GHz**. Conditional stability alone does not establish oscillation.

![Stability circles and factors](stability.png)

## Input matching

From source to device, the E24 network uses **shunt C 0.68 pF → series L 1.3 nH → shunt C 0.2 pF**. The output is terminated in 50 Ω.

| Metric | Result |
|:--|--:|
| Worst return loss before | 7.09 dB |
| Worst return loss after | 16.82 dB |
| Minimum gain | 11.97 dB |
| Maximum gain penalty from ESR | 0.352 dB |
| Joint yield | 807 / 1000 (80.70%) |
| 95% Wilson interval for simulated yield | 78.14–83.03% |
| Trials below return loss target | 193 |
| Trials below gain target | 0 |

Every sample must meet RL ≥ 15 dB and gain ≥ 11.5 dB. Independent uniform L ±5% and C ±2% errors, seed 252. Q is specified at 5.8 GHz.

- Finite Q costs over 0.25 dB of forward gain somewhere in band.
- Below 95% simulated yield. Revisit tolerance bins or matching bandwidth.

![Before and after](matching.png)

## Receiver chains

Each receiver is an independent system example. The S2P model supplies no noise or intercept data. P1dB is a reciprocal-power estimate.

### 5.8 GHz  /  20 MHz bandwidth

Dominant added noise **LNA** · Dominant IM3 **IFA** · SFDR 63.75 dB · Estimated input P1dB -14.51 dBm

| Stage | Cumulative gain (dB) | NF (dB) | Added noise (%) | IM3 (%) |
|:--|--:|--:|--:|--:|
| Switch | -0.70 | 0.700 | 23.39 | 0.00 |
| LNA | 17.30 | 1.800 | 45.28 | 13.78 |
| BPF | 15.50 | 1.827 | 1.28 | 0.00 |
| Mixer | 9.50 | 2.138 | 15.12 | 28.79 |
| IFA | 33.50 | 2.425 | 14.93 | 57.43 |

![Receiver budget](receiver_1.png)

### 28 GHz  /  400 MHz bandwidth

Dominant added noise **LNA** · Dominant IM3 **Mixer** · SFDR 50.34 dB · Estimated input P1dB -18.91 dBm

| Stage | Cumulative gain (dB) | NF (dB) | Added noise (%) | IM3 (%) |
|:--|--:|--:|--:|--:|
| Switch | -1.50 | 1.500 | 22.33 | 0.00 |
| LNA | 20.50 | 4.100 | 62.68 | 14.44 |
| BPF | 18.10 | 4.111 | 0.36 | 0.02 |
| Mixer | 10.10 | 4.313 | 6.63 | 52.45 |
| IFA | 36.10 | 4.544 | 8.00 | 33.09 |

![Receiver budget](receiver_2.png)

## Phase quantization

Steered to 27° with taylor weighting. Cut at azimuth 0°. Over 300 trials the 95th percentile absolute pointing error is 0.20°.

Phase rounding raises the scan-cut sidelobe by 8.65 dB.

![Array pattern](array.png)

The array model assumes uncoupled isotropic elements. The tolerance study excludes fixture and board parasitics.

[Numerical results](results.json) · [Matched two-port](matched.s2p)
