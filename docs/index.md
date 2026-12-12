---
title: Madrigal performance measurements
---

# Aeron channel and NIC comparison (December 2026)

*Draft: add your commentary here.*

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
