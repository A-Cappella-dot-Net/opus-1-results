---
title: Madrigal Performance Measurements
---

# Madrigal Performance Measurements

## Introduction

My book, [*Building a Low-Latency Trading System — Design and Implementation*](https://a.co/d/0hU2AU81), measured the performance of Presto communication primitives as the round-trip time of a ping-pong test application. Here we measure the performance of a Madrigal application comprising a market maker, a line handler, and an exchange. We are interested in the round-trip latency: the time between the market maker sending a new order (NOS) and receiving the exchange's acknowledgement (ACK). In particular, we look at how various parameters affect the round-trip time: where each process runs, how the processes communicate with each other, and which network card and software stack they use.

As with Presto, latency is not a single number but a distribution. Repeating the same operation with the same parameters gives a different result every time. Counting how many samples fall into each latency bucket gives us the distribution.

Histograms for all test runs are available on the [`market-maker round-trip time`](market-maker-drt.html) page. You can choose which runs to include and set a cutoff latency — useful because the tails of these distributions can be quite long, obscuring the meaningful detail.

The best performance comes from running all processes on the same box, with Madrigal processes communicating over IPC and the line handler reaching the exchange through the Solarflare card using Onload to bypass the kernel. In this case (run `d6z`), 95% of samples fall [between 14 and 29 µs](market-maker-drt.html?runs=d6z&cut=28.8), though the slowest reached [about 660 µs](market-maker-drt.html?runs=d6z&cut=659.5).

The worst performance comes from placing each process on a different box from the one it talks to — including the line handler and the exchange — and communicating through a commodity NIC with no kernel bypass. In this case (run `sdss1x`), 95% of round trips fall [between 290 and 417 µs](market-maker-drt.html?runs=sdss1x&cut=417).

For a visual comparison of the gap, the two distributions can be plotted [side by side](market-maker-drt.html?runs=d6z,sdss1x&cut=417).


## Methodology

![What each latency metric covers along the path of an order (NOS) from market maker to line handler to exchange, and of its acknowledgement (ACK) back](mm-lh-ex.svg)

## Results

## Reports

| Report | Runs grouped by |
|---|---|
| [exchange.d](exchange-d.html) | host the exchange ran on |
| [lh.d10](lh-d10.html) | host lh ran on |
| [lh.d21](lh-d21.html) | NIC |
| [lh.d32](lh-d32.html) | Aeron channel |
| [market-maker.d10](market-maker-d10.html) | Aeron channel |
| [market-maker.drt](market-maker-drt.html) | not grouped |

In every report, pick the runs to compare and move the slider to set the latency at which both graphs are cut off.
Warm-up samples are left out, and latencies are in microseconds.

## Single-run reports

One page per run with all its metrics together, including how each behaved over time. The columns are the placements described below.

| Channel | `d` | `s` | `ds` | `sdss` |
|---|---|---|---|---|
| 1 | [d1x](runs/logs-d1x-report.html) [d1y](runs/logs-d1y-report.html) [d1z](runs/logs-d1z-report.html) | [s1x](runs/logs-s1x-report.html) | [ds1x](runs/logs-ds1x-report.html) [ds1y](runs/logs-ds1y-report.html) | [sdss1x](runs/logs-sdss1x-report.html) |
| 2 | [d2z](runs/logs-d2z-report.html) |  |  |  |
| 3 | [d3z](runs/logs-d3z-report.html) |  |  |  |
| 4 | [d4z](runs/logs-d4z-report.html) |  |  |  |
| 5 | [d5x](runs/logs-d5x-report.html) [d5y](runs/logs-d5y-report.html) [d5z](runs/logs-d5z-report.html) | [s5z](runs/logs-s5z-report.html) | [ds5z](runs/logs-ds5z-report.html) | [sdss5z](runs/logs-sdss5z-report.html) |
| 6 | [d6z](runs/logs-d6z-report.html) | [s6z](runs/logs-s6z-report.html) |  |  |

## How to read a run name

A run name is *placement* + *channel* + *NIC*, for example `ds1x`.

| Placement | market-maker | lh | serializer | exchange |
|---|---|---|---|---|
| `d` | duras | duras | duras | duras |
| `s` | scorilo | scorilo | scorilo | scorilo |
| `ds` | duras | duras | duras | scorilo |
| `sdss` | scorilo | duras | scorilo | scorilo |

| Channel | Aeron configuration |
|---|---|
| 1 | multicast on `192.168.1.0/24` (stock NIC), `USE_LOOPBACK=0` |
| 2 | multicast on `10.10.10.0/24` (Solarflare, no Onload), `USE_LOOPBACK=0` |
| 3 | `10.10.10.0/24`, daemons under Onload, `USE_LOOPBACK=1` (`EF_MCAST_SEND=3`, `HW_LOOP=0`) |
| 4 | as 3, `USE_LOOPBACK=2` (hardware loopback) |
| 5 | IPC with Onload daemons: `use.ipc.loopback=true`, `USE_LOOPBACK=3` |
| 6 | IPC with plain daemons: `use.ipc.loopback=true`, `USE_LOOPBACK=0` |

| NIC | TCP connection between lh and exchange |
|---|---|
| `x` | stock NIC |
| `y` | Solarflare without Onload |
| `z` | Solarflare with Onload |

## Data

[Logs and histograms of all runs](https://github.com/A-Cappella-dot-Net/opus-1-results/tree/master/madrigal-aeron-channels), measured with [opus-1](https://github.com/A-Cappella-dot-Net/opus-1).
