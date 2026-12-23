---
title: Madrigal Performance Measurements
---

# Madrigal Performance Measurements

## Introduction

My book, [*Building a Low-Latency Trading System — Design and Implementation*](https://a.co/d/0hU2AU81), measured the performance of Presto communication primitives as the round-trip time of a ping-pong test application. Here we measure the performance of a Madrigal application comprising a market maker, a line handler, and an exchange. We are interested in the round-trip latency: the time between the market maker sending a new-order-single (NOS) and receiving the exchange's acknowledgement (ACK). In particular, we look at how various parameters affect the round-trip time: where each process runs, how the processes communicate with each other, and which network card and software stack they use.

As with Presto, latency is not a single number but a distribution. Repeating the same operation with the same parameters gives a different result every time. Counting how many samples fall into each latency bucket gives us the distribution.

Histograms for all test runs are available on the [market-maker round-trip time](market-maker-drt.html) page. You can choose which runs to include and set a cutoff latency — useful because the tails of these distributions can be quite long, obscuring the meaningful detail.

The best performance comes from running all processes on the same box, with Madrigal processes communicating over IPC and the line handler reaching the exchange through the Solarflare card using Onload to bypass the kernel. In this case (run `d6z`), 95% of samples fall [between 14 and 29 µs](market-maker-drt.html?runs=d6z&cut=28.8), though the slowest reached [about 660 µs](market-maker-drt.html?runs=d6z&cut=659.5).

The worst performance comes from placing each process on a different box from the one it talks to — including the line handler and the exchange — and communicating through a commodity NIC with no kernel bypass. In this case (run `sdss1x`), 95% of round trips fall [between 290 and 417 µs](market-maker-drt.html?runs=sdss1x&cut=417).

For a visual comparison of the gap, the two distributions can be plotted [side by side](market-maker-drt.html?runs=d6z,sdss1x&cut=417).

## Methodology

### Test Environment

The test environment comprises two boxes:

- **scorilo** — Intel Xeon E5-2683 v4 @ 2.10 GHz, 2 sockets, 32 cores, 32 GB RAM
- **duras** — Intel Core i7-9700 @ 3.00 GHz, 1 socket, 8 cores, 16 GB RAM

Hyper-threading is disabled on both machines. By default each core exposes two hardware threads that share its execution resources, so a busy-spinning thread can be slowed down, and made less predictable, by its sibling. With hyper-threading off, every pinned thread has a whole core to itself.

We test two network configurations: a commodity NIC, and a Solarflare X2522-25G Plus — the latter both with and without Onload kernel-bypass software.

Both boxes run Ubuntu 26.04.1 LTS with CPU isolation. Isolated cores have no kernel-scheduled or preemptible threads; instead, the application pins its TightLoopThreads to them explicitly. Interrupt handling is likewise steered to non-isolated cores, so the latency-critical threads run uninterrupted in a busy-spin loop.

All processes run on Eclipse Temurin 21.0.12.1+1 with Generational ZGC.

### System Under Test

The system under test has three components. The market maker (MM) monitors market conditions and sends bid and offer quotes to the line handler (LH). The line handler is more than a pass-through: it implements tactics shared by all higher-level algos and handles failover transparently. The line handler sends its orders to the exchange (EX), which maintains an order book per instrument and performs matching. Execution reports flow back through the line handler to the market maker. In the diagram below, entry and exit points for these components are labeled 0, 1, 2, and 3.

![Message Flow Diagram](mm-lh-ex.svg)

### Message Flow Under Measurement

We measure the round-trip time from when the market maker sends a new-order-single (NOS) to when it receives the corresponding acknowledgement (ACK), and we break down where that time is spent.

1. The market maker sends a NOS on its exit point 0.
2. The line handler receives the NOS on its entry point 0, processes it, and produces a new NOS that it sends to the exchange on its exit point 1.
3. The exchange receives the NOS on its entry point 0, creates the ACK, and sends it back on its exit point 1.
4. The line handler receives the ACK on its entry point 2, processes it, and forwards the ACK to the market maker on its exit point 3. Internally the line handler uses two threads — one for Aeron messages (internal) and one for FIX messages (external). To avoid synchronization it serializes messages received from the exchange, introducing two extra hops not shown in the diagram.
5. The market maker receives the ACK on its entry point 1.

Two components not shown in the diagram also contribute to the measured latency: the **media driver (md)** and the **serializer (ser)** — only the ACK path passes through the serializer.

All critical busy-spin threads are pinned to isolated cores: md/3, ser/1, mm/1, lh/2, ex/1 — eight threads in total. Because duras has only eight cores, the media driver runs there in shared threading-mode (one thread instead of three), leaving two CPUs to be shared among the OS, all non-critical application threads, and the Java GC threads. On scorilo, the media driver runs in full dedicated mode (three threads), leaving plenty of CPUs for the remaining threads.

### Metrics

Several intervals can be calculated directly as the difference between two timestamps:

- **ex.d** — exchange processing time: from receiving the NOS to sending the ACK. Excludes NOS decoding but includes ACK encoding.
- **lh.d10** — line handler NOS forwarding time: from receiving the NOS from the market maker to sending the NOS to the exchange. Excludes incoming NOS decoding but includes outgoing NOS encoding.
- **lh.d32** — line handler ACK forwarding time: from receiving the ACK from the exchange to sending the ACK to the market maker. Includes the two serializer hops.
- **lh.d30** — line handler round trip: from receiving the NOS from the market maker to sending the ACK back to the market maker.
- **mm.drt** — market maker round trip: from sending the NOS to receiving the corresponding ACK.
- **lh.drt** — line handler–exchange round trip: from sending the NOS to the exchange to receiving the corresponding ACK (not shown in the diagram).

We are especially interested in the network travel time between components — the wire time of a NOS and its corresponding ACK between LH and EX (**lh.d21**), and between MM and LH (**mm.d10**). These are derived as follows:

- **lh.d21** = lh.drt − ex.d
- **mm.d10** = mm.drt − lh.d30

ex.d and lh.d30 are computed on the EX and LH sides respectively and carried back with the ACK message to the next component.

The code is instrumented to calculate these metrics for each NOS/ACK pair; results are collected in dedicated histograms.

### Test Naming Convention

Each test run is defined by three parameters: component placement, Aeron channel configuration, and the network link between the line handler and the exchange. Run names encode all three in order: *placement*, then *channel*, then *NIC*, as in `ds1x`.

| Placement | market-maker | lh | serializer | exchange |
|---|---|---|---|---|
| `d` | duras | duras | duras | duras |
| `s` | scorilo | scorilo | scorilo | scorilo |
| `ds` | duras | duras | duras | scorilo |
| `sdss` | scorilo | duras | scorilo | scorilo |

- Placing all components on the same server reduces latency by eliminating costly network operations.

| Channel | Aeron configuration |
|---|---|
| 1 | multicast over stock NIC |
| 2 | multicast over Solarflare card without Onload |
| 3 | multicast over Solarflare with Onload and software loopback |
| 4 | multicast over Solarflare with Onload and hardware loopback |
| 5 | multicast over Solarflare with Onload and IPC (Aeron) loopback |
| 6 | pure IPC |

- The Solarflare card can be configured to deliver loopback messages via software, hardware, or not at all — in the last case we use Aeron IPC: multicast messages reach remote clients through the network card and local clients through IPC.

- Pure IPC is only viable when all critical Madrigal components can reside on a single machine.

| NIC | TCP connection between lh and exchange |
|---|---|
| `x` | stock NIC |
| `y` | Solarflare without Onload |
| `z` | Solarflare with Onload |

- Comparing a commodity NIC with the SFC without Onload reveals whether the Solarflare hardware alone is faster than the stock card.

### Additional Considerations

**Message Frequency**

The experiments described in the book show a latency sweet spot when messages are optimally spaced. Performance is actually worse when messages are spaced more than 1 ms apart than when they are spaced below 1 ms. In these experiments there is a more realistic mixture of messages: some are spaced above 1 ms while others come in short bursts spaced below 1 ms.

- Mid-feed change frequency: random between 300 and 500 ms.
- Sniper frequency: 700 ms.
- Besides the NOS messages involved in the measurements, additional messages flow in between: amends, cancels, execution reports, market data snapshots.
- Experimentally measured aggregate frequency: about 5.4 requests per second from the line handler to the exchange (2.0 new orders, 2.8 amends, 0.6 cancels), answered by about 8.2 execution reports and 5.4 market data snapshots per second. Messages arrive in bursts, about 3 per second, separated by idle gaps with a median of about 320 ms.

**Warm-up Handling**

We capture the latency of every message but dynamically determine when performance has stabilized (warm-up period is over). Data points are collected in batches of 1000 samples, each recorded into a histogram. At the end of a batch the histogram is exported to a file and reset for the next batch. Warm-up batches are discarded; the remaining batches are merged to produce the final graphs.

**Long Tail**

The measured distributions have a long tail. Displaying the entire distribution on a linear scale crowds the majority of results to the left, losing detail; a log scale distorts the shape. Instead, the graphs let the viewer adjust a cutoff latency: a large value shows the full distribution, while a smaller value zooms into the region of interest and reveals more detail.

**Sigma**

The long tail inflates sigma. For `d6z`, sigma is 15.8 µs, yet 95% of samples lie between 14 and 29 µs — so mean ± sigma would suggest roughly 6–38 µs, which does not describe the shape well. To address this, sigma in all results below is calculated after excluding samples above the chosen cutoff latency and therefore changes as the cutoff changes.

**Scenarios**

- *All processes on the same box* — potential optimization: traffic need not reach the hardware, so we can compare Onload loopback against Aeron IPC.
- *Realistic* — all processes on the same box except the exchange, which sits on a separate box.
- *Worst case* — every hop on the critical path crosses the network.

**Expectations**

- **ex.d, lh.d10**: pure computation; should depend only on CPU speed, and therefore on placement.
- **mm.d10**: inter-process communication over Aeron; should depend only on the channel.
- **lh.d21**: network communication over TCP; should depend only on the link between the line handler and the exchange (placement and NIC).
- **lh.d32**: depends on both CPU speed (internal processing) and the channel/NIC combination (because of the two serializer hops).

## Results

The single-run reports show individual test results. The "Stability over time" graph marks the point at which performance stabilizes (the "stable from here" line). The percentile graph, the latency distribution graph, and the summary table all exclude warm-up data points.

| Channel | `d` | `s` | `ds` | `sdss` |
|---|---|---|---|---|
| 1 | [d1x](runs/logs-d1x-report.html) [d1y](runs/logs-d1y-report.html) [d1z](runs/logs-d1z-report.html) | [s1x](runs/logs-s1x-report.html) | [ds1x](runs/logs-ds1x-report.html) [ds1y](runs/logs-ds1y-report.html) | [sdss1x](runs/logs-sdss1x-report.html) |
| 2 | [d2z](runs/logs-d2z-report.html) |  |  |  |
| 3 | [d3z](runs/logs-d3z-report.html) |  |  |  |
| 4 | [d4z](runs/logs-d4z-report.html) |  |  |  |
| 5 | [d5x](runs/logs-d5x-report.html) [d5y](runs/logs-d5y-report.html) [d5z](runs/logs-d5z-report.html) | [s5z](runs/logs-s5z-report.html) | [ds5z](runs/logs-ds5z-report.html) | [sdss5z](runs/logs-sdss5z-report.html) |
| 6 | [d6z](runs/logs-d6z-report.html) | [s6z](runs/logs-s6z-report.html) |  |  |

The comparison reports overlay multiple runs on the same latency and percentile distribution graphs. In each report, choose the runs to compare and use the slider to set a single cutoff latency. Warm-up samples are excluded, and all latencies are in microseconds.

| Report                          | Runs grouped by |
|---------------------------------|---|
| [ex.d](exchange-d.html)         | host the exchange ran on |
| [lh.d10](lh-d10.html)           | host lh ran on |
| [lh.d21](lh-d21.html)           | NIC |
| [lh.d32](lh-d32.html)           | Aeron channel |
| [mm.d10](market-maker-d10.html) | Aeron channel |
| [mm.drt](market-maker-drt.html) | not grouped |

### Effect of CPU Speed on ex.d

[**Exchange on duras — all components co-located**](https://a-cappella-dot-net.github.io/opus-1-results/exchange-d.html?runs=d1x,d1y,d1z,d5x,d5y,d5z,d6z&cut=2.9) — Min, mean, and sigma are tightly clustered across all channel and NIC configurations:

| Run | Min (µs) | Mean (µs) | Sigma (µs) |
|-----|----------|-----------|------------|
| d1x | 0.80     | 1.59      | 0.39       |
| d1y | 0.83     | 1.43      | 0.37       |
| d1z | 0.68     | 1.44      | 0.43       |
| d5x | 0.92     | 1.60      | 0.38       |
| d5y | 0.87     | 1.56      | 0.35       |
| d5z | 0.69     | 1.58      | 0.45       |
| d6z | 0.74     | 1.37      | 0.40       |

[**Exchange on scorilo**](https://a-cappella-dot-net.github.io/opus-1-results/exchange-d.html?runs=ds1x,ds5z,s1x,s5z&cut=2.9) — Pairs that differ only in placement (ds1x/s1x and ds5z/s5z) produce very similar curves, confirming that ex.d depends on the exchange's host, not on where the other components sit:

| Run  | Min (µs) | Mean (µs) | Sigma (µs) |
|------|----------|-----------|------------|
| ds1x | 1.24     | 1.74      | 0.22       |
| ds5z | 1.16     | 1.50      | 0.17       |
| s1x  | 1.35     | 1.86      | 0.24       |
| s5z  | 1.09     | 1.42      | 0.15       |

[**Exchange on duras vs. scorilo (d5z vs. ds5z)**](https://a-cappella-dot-net.github.io/opus-1-results/exchange-d.html?runs=d5z,ds5z&cut=2.9) — duras achieves a lower minimum but has a wider spread (sigma 0.45 µs vs. 0.17 µs):

| Run  | Min (µs) | Mean (µs) | Sigma (µs) |
|------|----------|-----------|------------|
| d5z  | 0.69     | 1.58      | 0.45       |
| ds5z | 1.16     | 1.50      | 0.17       |

[**Exchange on scorilo, with and without TCP Onload (s6z vs. ds1y)**](https://a-cappella-dot-net.github.io/opus-1-results/exchange-d.html?runs=ds1y,s6z&cut=2.9) — Contrary to expectations, channel and/or NIC also affect ex.d:

| Run  | Min (µs) | Mean (µs) | Sigma (µs) |
|------|----------|-----------|------------|
| ds1y | 1.53     | 2.02      | 0.17       |
| s6z  | 1.10     | 1.41      | 0.17       |

### Effect of CPU Speed on lh.d10

[**Line handler on duras — all components co-located**](https://a-cappella-dot-net.github.io/opus-1-results/lh-d10.html?runs=d1x,d1y,d1z,d2z,d3z,d4z,d5x,d5y,d5z,d6z&cut=2.2) — When everything runs on duras, min, mean, and sigma are tightly clustered across all channel and NIC configurations:

| Run | Min (µs) | Mean (µs) | Sigma (µs) |
|-----|----------|-----------|------------|
| d1x | 0.83     | 1.22      | 0.20       |
| d1y | 0.75     | 1.28      | 0.22       |
| d1z | 0.69     | 1.32      | 0.26       |
| d2z | 0.78     | 1.15      | 0.21       |
| d3z | 0.79     | 1.18      | 0.22       |
| d4z | 0.74     | 1.15      | 0.22       |
| d5x | 0.82     | 1.38      | 0.24       |
| d5y | 0.83     | 1.26      | 0.20       |
| d5z | 0.77     | 1.29      | 0.23       |
| d6z | 0.75     | 1.11      | 0.21       |

[**Line handler on duras — effect of co-located processes**](https://a-cappella-dot-net.github.io/opus-1-results/lh-d10.html?runs=d1x,d5z,ds1x,ds5z,sdss1x,sdss5z&cut=2.2) — The sdss runs, where the line handler is the only component on duras, show lower mean and sigma than any configuration where additional components share the box:

| Run    | Min (µs) | Mean (µs) | Sigma (µs) |
|--------|----------|-----------|------------|
| d1x    | 0.83     | 1.22      | 0.20       |
| d5z    | 0.77     | 1.29      | 0.23       |
| ds1x   | 0.68     | 1.14      | 0.21       |
| ds5z   | 0.76     | 1.19      | 0.22       |
| sdss1x | 0.68     | 0.96      | 0.17       |
| sdss5z | 0.74     | 0.96      | 0.15       |

[**Line handler on scorilo**](https://a-cappella-dot-net.github.io/opus-1-results/lh-d10.html?runs=s1x,s5z,s6z&cut=3.5) — Using the stock NIC (s1x) appears to degrade lh.d10 compared to SFC configurations, though the reason is unclear:

| Run | Min (µs) | Mean (µs) | Sigma (µs) |
|-----|----------|-----------|------------|
| s1x | 1.38     | 2.18      | 0.30       |
| s5z | 1.01     | 1.73      | 0.30       |
| s6z | 1.22     | 1.86      | 0.32       |

### Effect of NIC on lh.d21 (TCP Leg)

[**Stock NIC vs. SFC without Onload on the same box (d1x vs. d1y)**](https://a-cappella-dot-net.github.io/opus-1-results/lh-d21.html?runs=d1x,d1y&cut=28) — The traffic is delivered inside the kernel and never crosses the card, resulting in similar distribution shapes:

| Run | Min (µs) | Mean (µs) | Sigma (µs) |
|-----|----------|-----------|------------|
| d1x | 12.90    | 17.30     | 2.47       |
| d1y | 12.84    | 16.67     | 2.35       |

[**Stock NIC vs. SFC without Onload on different box (ds1x vs. ds1y)**](https://a-cappella-dot-net.github.io/opus-1-results/lh-d21.html?runs=ds1x,ds1y&cut=175) — The SFC hardware alone is faster than the stock NIC:

| Run  | Min (µs) | Mean (µs) | Sigma (µs) |
|------|----------|-----------|------------|
| ds1x | 73.54    | 145.75    | 19.79      |
| ds1y | 23.52    | 48.05     | 15.64      |

Note: The `ds1y` distribution is uneven: about 27% of samples are under 28 µs (mean 26 µs) and most of the rest are far slower. So its mean of 48 µs isn't a typical value.

[**SFC without vs. with Onload (d1y vs. d1z)**](https://a-cappella-dot-net.github.io/opus-1-results/lh-d21.html?runs=d1y,d1z&cut=28) — Both runs are on the same box so the network is not physically crossed, yet the Onload effect is substantial: min and mean drop significantly while sigma stays the same:

| Run | Min (µs) | Mean (µs) | Sigma (µs) |
|-----|----------|-----------|------------|
| d1y | 12.84    | 16.67     | 2.35       |
| d1z |  5.74    |  8.60     | 2.34       |

[**Same-box vs. cross-host (d5z vs. ds5z)**](https://a-cappella-dot-net.github.io/opus-1-results/lh-d21.html?runs=d5z,ds5z&cut=20) — Moving the exchange from duras to scorilo adds roughly 3 µs, the cost of an actual network crossing:

| Run  | Min (µs) | Mean (µs) | Sigma (µs) |
|------|----------|-----------|------------|
| d5z  | 5.81     |  8.10     | 1.43       |
| ds5z | 8.64     | 11.01     | 1.59       |

### Effect of Channel on mm.d10 (Multicast Leg)

[**SFC without vs. with Onload (d2z vs. d3z, d4z)**](https://a-cappella-dot-net.github.io/opus-1-results/market-maker-d10.html?runs=d2z,d3z,d4z&cut=50) — Onload (`d3z`, `d4z`) makes a substantial difference vs no Onload (`d2z`). Hardware and software loopback perform similarly:

| Run | Min (µs) | Mean (µs) | Sigma (µs) |
|-----|----------|-----------|------------|
| d2z | 16.72    | 27.41     | 6.75       |
| d3z |  7.24    | 12.90     | 3.75       |
| d4z |  7.04    | 12.59     | 3.67       |

[**SFC loopback vs. IPC loopback (d3z, d4z vs. d5z)**](https://a-cappella-dot-net.github.io/opus-1-results/market-maker-d10.html?runs=d3z,d4z,d5z&cut=22) — IPC loopback is faster than SFC loopback:

| Run | Min (µs) | Mean (µs) | Sigma (µs) |
|-----|----------|-----------|------------|
| d3z |  7.24    | 12.53     | 2.58       |
| d4z |  7.04    | 12.26     | 2.59       |
| d5z |  3.58    |  6.60     | 2.19       |

[**IPC loopback vs. pure IPC (d5z vs. d6z)**](https://a-cappella-dot-net.github.io/opus-1-results/market-maker-d10.html?runs=d5z,d6z&cut=12) — Pure IPC is only usable when all Madrigal processes share a single box. Under that condition, performance is similar to IPC loopback:

| Run | Min (µs) | Mean (µs) | Sigma (µs) |
|-----|----------|-----------|------------|
| d5z |  3.58    |  6.35     | 1.53       |
| d6z |  3.52    |  6.37     | 1.64       |

### Effect of Channel on lh.d32 (includes the Serializer Loop Leg)

[**IPC loopback vs. SFC loopback**](https://a-cappella-dot-net.github.io/opus-1-results/lh-d32.html?runs=d3z,d4z,d5z&cut=14) — IPC loopback is faster:

| Run | Min (µs) | Mean (µs) | Sigma (µs) |
|-----|----------|-----------|------------|
| d3z | 4.78     | 6.87      | 1.26       |
| d4z | 4.57     | 6.63      | 1.26       |
| d5z | 2.31     | 3.92      | 1.31       |

[**Pure IPC vs. IPC loopback**](https://a-cappella-dot-net.github.io/opus-1-results/lh-d32.html?runs=d5z,d6z,s5z,s6z&cut=12) — Pure IPC is only usable when all Madrigal processes sit on one box. Under that condition, performance is similar to IPC loopback; the same holds on scorilo:

| Run | Min (µs) | Mean (µs) | Sigma (µs) |
|-----|----------|-----------|------------|
| d5z | 2.31     | 3.90      | 1.25       |
| d6z | 2.25     | 3.75      | 1.21       |
| s5z | 3.57     | 5.01      | 1.34       |
| s6z | 3.58     | 5.16      | 1.38       |

### Serialization Loop is more efficient than regular Pub/Sub Loop

**lh.d32 vs. mm.d10** — Despite the two serializer hops, lh.d32 is consistently faster than mm.d10 on every channel: at about 55–60% of it on channels 3–6, and at 75–85% on channels 1 and 2, where both are much slower. The serializer only sets the sequence number in the message header and republishes the received buffer, whereas each Aeron client decodes the full message into an object.

Mean over the samples up to 50 µs (this keeps at least 99% of the samples in every run):

| Run | Channel | lh.d32 mean (µs) | mm.d10 mean (µs) | Difference (µs) | lh.d32 / mm.d10 |
|-----|---------|------------------|------------------|-----------------|-----------------|
| d1z | 1       | 20.37            | 26.73            | 6.36            | 76%             |
| d2z | 2       | 22.72            | 27.41            | 4.69            | 83%             |
| d3z | 3       |  7.04            | 12.90            | 5.86            | 55%             |
| d4z | 4       |  6.77            | 12.59            | 5.82            | 54%             |
| d5z | 5       |  4.09            |  6.83            | 2.74            | 60%             |
| d6z | 6       |  3.88            |  6.84            | 2.96            | 57%             |
| s5z | 5       |  5.14            |  9.23            | 4.09            | 56%             |
| s6z | 6       |  5.35            |  9.40            | 4.05            | 57%             |

## Conclusions

Performance varies widely across configurations.

- **Best case (`d6z`)** — All components on the same box, Aeron IPC for inter-process communication, Solarflare NIC with Onload kernel bypass for the TCP leg between line handler and exchange (message does not reach the hardware interface).

- **Realistic case (`ds5z`)** — The exchange on a separate box; all other Madrigal components co-located. Using IPC loopback for the multicast leg and Solarflare with Onload for the TCP leg.

- **Degraded case (`sdss5z`)** — Components on the critical path spread across boxes so that every hop crosses the network, but still using Aeron multicast over the Solarflare card with Onload.

- **Worst case (`sdss1x`)** — No Solarflare or Onload; commodity NIC only, with critical components distributed so that every hop crosses the network.

The `mm.drt` metric is the sum of all component intervals by construction: `mm.d10` + `lh.d10` + `lh.d32` + `lh.d21` + `ex.d`. This equality holds exactly for individual samples; at the percentile level the sum does not hold, as the slowest samples of the different metrics do not occur in the same round trip. The gap can reach 20%. 

The table below shows the minimum and 90th percentile for each metric across the four runs discussed above. Both statistics cover all post-warm-up samples with no cutoff applied. In every run, `lh.d10` and `ex.d` stay at roughly 2 µs or below — most of `mm.drt` is spent in the three communication legs: `mm.d10`, `lh.d32`, and `lh.d21`.

<table>
<thead>
<tr style="background-color:#dddddd"><th>Run</th><th>Percentile</th><th>mm.drt (µs)</th><th>mm.d10 (µs)</th><th>lh.d10 (µs)</th><th>lh.d32 (µs)</th><th>lh.d21 (µs)</th><th>ex.d (µs)</th></tr>
</thead>
<tbody>
<tr><td>d6z</td><td>min</td><td>14.04</td><td>3.52</td><td>0.75</td><td>2.25</td><td>5.72</td><td>0.74</td></tr>
<tr><td>d6z</td><td>p90</td><td>25.87</td><td>9.13</td><td>1.52</td><td>5.10</td><td>9.57</td><td>2.00</td></tr>
<tr style="background-color:#eeeeee"><td>ds5z</td><td>min</td><td>17.23</td><td>3.42</td><td>0.76</td><td>2.20</td><td>8.64</td><td>1.16</td></tr>
<tr style="background-color:#eeeeee"><td>ds5z</td><td>p90</td><td>28.42</td><td>8.71</td><td>1.61</td><td>4.93</td><td>12.78</td><td>1.67</td></tr>
<tr><td>sdss5z</td><td>min</td><td>30.19</td><td>10.03</td><td>0.74</td><td>7.69</td><td>8.60</td><td>1.09</td></tr>
<tr><td>sdss5z</td><td>p90</td><td>67.84</td><td>26.80</td><td>1.11</td><td>23.50</td><td>25.86</td><td>1.66</td></tr>
<tr style="background-color:#eeeeee"><td>sdss1x</td><td>min</td><td>266.24</td><td>84.16</td><td>0.68</td><td>64.58</td><td>62.66</td><td>1.39</td></tr>
<tr style="background-color:#eeeeee"><td>sdss1x</td><td>p90</td><td>400.90</td><td>157.70</td><td>1.15</td><td>137.47</td><td>111.17</td><td>2.04</td></tr>
</tbody>
</table>

As a takeaway, to obtain the best results, place your critical components on the same box, and use Solarflare cards with Onload and IPC (pure or loopback).

## Experimental Data

[Logs and histograms of all runs](https://github.com/A-Cappella-dot-Net/opus-1-results/tree/master/madrigal-aeron-channels), measured with [opus-1](https://github.com/A-Cappella-dot-Net/opus-1).
