#!/bin/sh
# Rebuilds the pages in ../docs from the .hlog files in this directory (Python 3, no packages needed).
set -e
cd "$(dirname "$0")"
page() {   # output name, metric, starting cutoff in us, then the run groups
  out=$1; metric=$2; cut=$3; shift 3
  python ../tools/hlog-overlay.py --root . --metric "$metric" --title "$metric" --cut "$cut" "$@" -o "../docs/$out.html"
}
CHANNELS='--group 1=d1x,d1y,d1z,ds1x,ds1y,s1x,sdss1x --group 2=d2z --group 3=d3z --group 4=d4z --group 5=d5x,d5y,d5z,ds5z,s5z,sdss5z --group 6=d6z,s6z'

page exchange-d exchange.d 6 \
  --group duras=d1x,d1y,d1z,d2z,d3z,d4z,d5x,d5y,d5z,d6z --group scorilo=ds1x,ds1y,ds5z,s1x,s5z,s6z,sdss1x,sdss5z
page lh-d10 lh.d10 6 --group-prefix "lh on " \
  --group duras=d1x,d1y,d1z,d2z,d3z,d4z,d5x,d5y,d5z,d6z,ds1x,ds1y,ds5z,sdss1x,sdss5z --group scorilo=s1x,s5z,s6z
page lh-d21 lh.d21 50 --group-prefix "" \
  --group "x: stock NIC=d1x,d5x,ds1x,s1x,sdss1x" --group "y: Solarflare, no Onload=d1y,d5y,ds1y" \
  --group "z: Solarflare + Onload=d1z,d2z,d3z,d4z,d5z,d6z,ds5z,s5z,s6z,sdss5z"
page lh-d32 lh.d32 50 --group-prefix "Channel " $CHANNELS
page market-maker-d10 market-maker.d10 60 --group-prefix "Channel " $CHANNELS
page market-maker-drt market-maker.drt 150 \
  d1x d1y d1z d2z d3z d4z d5x d5y d5z d6z ds1x ds1y ds5z s1x s5z s6z sdss1x sdss5z
