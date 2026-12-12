# Madrigal: Aeron channel and NIC comparison (December 2026)

Logs of the runs behind the reports at <https://a-cappella-dot-net.github.io/opus-1-results/>.

* `logs-<run>/` holds one directory per component. A run split over two hosts has `logs-<run>-d` (duras) and `logs-<run>-s` (scorilo).
* `*.hlog` are HdrHistogram interval logs (nanoseconds), stored as they are. The reports are built from these.
* `*.log.xz` are the text logs, compressed. Unpack one with `xz -d -k <file>`.
* `make-reports.sh` rebuilds the pages in `../docs` with the scripts in [`../tools`](../tools) (Python 3, no packages):

      sh make-reports.sh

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
