---
title: Madrigal Performance Measurements
---

# Madrigal Performance Measurements

## Introduction

The book measured the performance of Presto as the round-trip latency of a ping-pong exchange.
Here we measure the performance of Madrigal, as the round-trip latency from a new order (NOS) to its acknowledgement (ACK).
In particular, we look at how various parameters affect it: where each process runs, how the processes communicate with each other, and which network card and software stack they use.

As with Presto, latency is not a single number but a distribution.
Repeating the same operation gives a different result every time, so what interests us is how those results are spread, which a histogram shows.

Take the [`market-maker.drt`](market-maker-drt.html) metric, the full round trip from the moment the market maker sends a NOS to the moment it receives the ACK.

**Best case (run [`d6z`](market-maker-drt.html?runs=d6z&cut=28.8)).**
All processes run on the same box, the Madrigal processes talk to each other over IPC, and the line handler talks to the exchange through the Solarflare card, using Onload to bypass the OS kernel.
95% of the samples are [between 14 and 28.8 µs](market-maker-drt.html?runs=d6z&cut=28.8), although the slowest one took [about 660 µs](market-maker-drt.html?runs=d6z&cut=659.5).

**Worst case (run [`sdss1x`](market-maker-drt.html?runs=sdss1x&cut=417)).**
Each process sits on a different box from the one it talks to, including the line handler and the exchange, and they communicate through a stock network card with no kernel-bypass software.
95% of the round trips take [between 290 and 417 µs](market-maker-drt.html?runs=sdss1x&cut=417).

Plotted [side by side](market-maker-drt.html?runs=d6z,sdss1x&cut=417), the difference between the two is striking.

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

| Placement | exchange | lh | market-maker |
|---|---|---|---|
| `d` | duras | duras | duras |
| `s` | scorilo | scorilo | scorilo |
| `ds` | scorilo | duras | duras |
| `sdss` | scorilo | duras | scorilo |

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
