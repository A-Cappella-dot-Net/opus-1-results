# opus-1-results — performance measurements

[![GitHub Cloners](https://img.shields.io/badge/dynamic/json?color=success&label=Cloners&query=uniques&url=https://gist.githubusercontent.com/puiuvlad/ec66404b865cd44d7a08c395baa35e81/raw/clone.json&logo=github)](https://github.com/A-Cappella-dot-Net/opus-1-results)
[![GitHub Visitors](https://img.shields.io/badge/dynamic/json?color=success&label=Visitors&query=uniques&url=https://gist.githubusercontent.com/puiuvlad/ec66404b865cd44d7a08c395baa35e81/raw/views.json&logo=github)](https://github.com/A-Cappella-dot-Net/opus-1-results)

Performance measurements of [opus-1](https://github.com/A-Cappella-dot-Net/opus-1): logs, histograms, profiler recordings, reports and tuning notes.

The main result is published at **<https://a-cappella-dot-net.github.io/opus-1-results/>**: the round-trip latency from a new-order-single to its acknowledgement (market maker, line handler, exchange) across process placements, Aeron channels and network cards.

## Contents

| Path | What is in it |
|---|---|
| [`docs`](docs) | The published site: the write-up (`index.md`), the run comparison pages and one report per run (`runs`) |
| [`nos-2-ack`](nos-2-ack) | Logs and HdrHistogram files of the runs behind the site, and `make-reports.sh`, which rebuilds its pages |
| [`tools`](tools) | Python scripts that turn `*.hlog` files into HTML reports (`hlog-report.py`) and run comparisons (`hlog-overlay.py`) |
| [`presto`](presto) | Presto ping-pong and publish-subscribe results (logs and spreadsheets), by machine |
| [`madrigal`](madrigal) | Earlier Madrigal and ping-pong logs |
| [`optimizations`](optimizations) | Java Flight Recorder recordings, one folder per optimization |
| [`performance-docs-aeron.txt`](performance-docs-aeron.txt) | Notes on Aeron latency over Onload |
| [`performance-docs-sf.txt`](performance-docs-sf.txt) | Notes on Solarflare latency tests |
| [`performance-solarflare-docs.txt`](performance-solarflare-docs.txt) | Notes on Onload loopback settings |

## Working with the logs in `nos-2-ack`

Run names such as `ds1x` encode placement, Aeron channel and network card; see [Test Naming Convention](docs/index.md#test-naming-convention) in `index.md` for this and for more details on the measurements. A run split over two hosts has `logs-<run>-d` (duras) and `logs-<run>-s` (scorilo).

The text logs are compressed; unpack one with `xz -d -k <file>`. To rebuild the pages (Python 3, no packages):

    cd nos-2-ack
    sh make-reports.sh
