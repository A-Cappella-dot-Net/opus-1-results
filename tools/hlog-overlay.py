#!/usr/bin/env python3
"""
Overlays one metric of many runs on two graphs: latency distribution and percentile distribution.
Post-warm-up samples only (same detection as hlog-report.py). A slider on the page sets one cutoff latency for both
graphs (at its right end nothing is cut); the legend switches runs on and off and the axes follow.

  python tools/hlog-overlay.py d1x d1y d2z ... [--metric exchange.d] [--root C:/temp] [--cut US] [-o out.html]
  python tools/hlog-overlay.py --group duras=d1x,d1y --group scorilo=s1x,ds1x ...

--group NAME=RUN,RUN... (repeatable) lists the runs in one row per group (labelled --group-prefix + NAME), each with its own all / none buttons. Any runs
of any groups can be on show together. A run takes the first free colour when it is selected and keeps it while selected;
after eight colours the line style changes.

The page's address can override the initial selection and cutoff: page.html?runs=d1z,d6z&cut=80
"""
import argparse
import importlib.util
import json
import os
import sys

_spec = importlib.util.spec_from_file_location("hlog_report", os.path.join(os.path.dirname(os.path.abspath(__file__)), "hlog-report.py"))
R = importlib.util.module_from_spec(_spec)
sys.modules["hlog_report"] = R
_spec.loader.exec_module(R)

PAGE = """<!doctype html><html lang=en><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<title>__TITLE__</title><style>
:root{--bg:#fcfcfb;--fg:#0b0b0b;--muted:#52514e;--grid:#e4e3df;--c1:#2a78d6;--c2:#1baf7a;--c3:#eda100;--c4:#008300;--c5:#4a3aa7;--c6:#e34948;--c7:#e87ba4;--c8:#eb6834}
@media (prefers-color-scheme:dark){:root{--bg:#1a1a19;--fg:#fff;--muted:#c3c2b7;--grid:#34332f;--c1:#3987e5;--c2:#199e70;--c3:#c98500;--c4:#008300;--c5:#9085e9;--c6:#e66767;--c7:#d55181;--c8:#d95926}}
body{margin:0 auto;max-width:1200px;padding:20px 16px 40px;background:var(--bg);color:var(--fg);font:14px/1.45 system-ui,sans-serif}
h1{font-size:20px;margin:0 0 4px}h2{font-size:16px;margin:24px 0 4px}p{color:var(--muted);margin:2px 0 10px}
#bar{position:sticky;top:0;background:var(--bg);padding:6px 0;z-index:1}#legend{display:flex;flex-direction:column;gap:6px}.row{display:flex;flex-wrap:wrap;gap:6px;align-items:center}.row>span{min-width:11em}button.quiet{color:var(--muted);border-style:dashed}
#cutrow{display:flex;gap:10px;align-items:center;margin-top:8px}#slider{flex:1}#cutbox{width:6em;font:inherit;color:var(--fg);background:var(--bg);border:1px solid var(--grid);border-radius:6px;padding:2px 6px}
button{font:inherit;color:var(--fg);background:none;border:1px solid var(--grid);border-radius:6px;padding:2px 8px;cursor:pointer;display:flex;gap:6px;align-items:center}
button.off{opacity:.6}button[aria-pressed=true]{border-color:var(--muted);font-weight:600}svg{width:100%;height:auto;display:block}text{fill:var(--muted);font-size:11px}
#tip{position:fixed;pointer-events:none;display:none;background:var(--bg);border:1px solid var(--grid);border-radius:6px;padding:6px 8px;font-size:12px;font-variant-numeric:tabular-nums;z-index:2}
#tip div{display:flex;gap:6px;align-items:center}
table{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums}th,td{padding:4px 8px;text-align:right;border-bottom:1px solid var(--grid)}td:first-child,th:first-child{text-align:left}
</style>
<h1>__TITLE__</h1>
<p>Warmed-up samples only. The slider cuts both graphs at the same latency; at its right end nothing is cut. Click runs to add or remove them; double-click a run to show it alone. A selected run keeps its colour until you remove it.</p>
<p id=warn hidden></p><div id=bar><div id=legend></div><div id=cutrow><label for=slider>Cutoff latency</label><input type=range id=slider min=0 max=1000 step=1><input type=number id=cutbox step=0.1 aria-label="Cutoff latency in microseconds"><span>us</span></div></div>
<h2>Latency distribution</h2><div id=dist></div>
<h2>Percentile distribution</h2><div id=pct></div>
<h2>Runs</h2><table id=tab></table><p style="color:var(--muted);font-size:13px">Mean and sigma cover only the samples at or below the cutoff latency, so they change with the slider; the other columns cover all samples after the warm-up.</p><div id=tip></div>
<script>
const RUNS=__DATA__, GROUPS=__GROUPS__, START=__CUT__, PREFIX=__PREFIX__, W=1160, H=420, L=56, Rm=14, T=12, B=36;
const DASHES=["","7 4","2 3","10 3 2 3"];
// selected runs and their colour slot; a slot is freed when its run is removed, so the others are not repainted
const on=new Map();
function add(n){if(on.has(n))return;const used=new Set(on.values());let k=0;while(used.has(k))k++;on.set(n,k)}
// the slider is logarithmic: most of the interesting cutoffs are small compared with the largest sample
const CMIN=2, CMAX=Math.ceil(Math.max(...RUNS.map(r=>r.max)));
const clamp=v=>Math.min(CMAX,Math.max(CMIN,v));
// ?runs=d1z,d6z&cut=80 in the address sets the initial selection and cutoff
const params=new URLSearchParams(location.search);
const asked=(params.get("runs")||"").split(",").map(n=>n.trim()).filter(n=>n);
const askedCut=parseFloat(params.get("cut"));
let CUT=clamp(askedCut>0?askedCut:START);
const color=r=>"var(--c"+(on.get(r.name)%8+1)+")", dash=r=>DASHES[Math.floor(on.get(r.name)/8)%DASHES.length];
const swatch=r=>`<svg width="24" height="8" style="width:24px"><line x1="0" x2="24" y1="4" y2="4" style="stroke:${on.has(r.name)?color(r):"var(--grid)"}" stroke-width="2.5" stroke-dasharray="${on.has(r.name)?dash(r):""}"/></svg>`;
function ticks(lo,hi,n){const raw=(hi-lo)/n,m=10**Math.floor(Math.log10(raw)),s=[1,2,2.5,5,10].map(k=>k*m).find(k=>k>=raw),o=[];for(let t=Math.ceil(lo/s)*s;t<=hi+1e-9;t+=s)o.push(+t.toFixed(6));return o}
function chart(el,series,x0,x1,ymax,xt,xmap,xlabel,ylabel,head){
  const px=x=>L+(xmap(x)-xmap(x0))/(xmap(x1)-xmap(x0))*(W-L-Rm), py=y=>H-B-y/ymax*(H-T-B);
  let s=`<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${ylabel} against ${xlabel}">`;
  for(const t of ticks(0,ymax,6))s+=`<line x1="${L}" x2="${W-Rm}" y1="${py(t)}" y2="${py(t)}" style="stroke:var(--grid)"/><text x="${L-6}" y="${py(t)+4}" text-anchor="end">${t}</text>`;
  for(const [t,l] of xt)s+=`<line x1="${px(t)}" x2="${px(t)}" y1="${T}" y2="${H-B}" style="stroke:var(--grid)"/><text x="${px(t)}" y="${H-B+15}" text-anchor="middle">${l}</text>`;
  s+=`<text x="${(L+W-Rm)/2}" y="${H-4}" text-anchor="middle">${xlabel}</text><text transform="rotate(-90 12 ${H/2})" x="12" y="${H/2}" text-anchor="middle">${ylabel}</text>`;
  for(const q of series)s+=`<polyline fill="none" style="stroke:${color(q.r)}" stroke-width="2" stroke-linejoin="round" stroke-dasharray="${dash(q.r)}" points="${q.pts.map(p=>px(p[0]).toFixed(1)+","+py(p[1]).toFixed(1)).join(" ")}"/>`;
  el.innerHTML=s+`<line class="cross" y1="${T}" y2="${H-B}" style="stroke:var(--muted);display:none"/></svg>`;
  const svg=el.firstChild, cross=svg.querySelector(".cross"), tip=document.getElementById("tip");
  svg.onmousemove=e=>{
    const b=svg.getBoundingClientRect(), mx=(e.clientX-b.left)*W/b.width;
    if(!series.length||mx<L||mx>W-Rm){svg.onmouseleave();return}
    const ref=series.reduce((a,c)=>c.pts.length>a.pts.length?c:a);
    let i=0,best=1e9;ref.pts.forEach((p,k)=>{const d=Math.abs(px(p[0])-mx);if(d<best){best=d;i=k}});
    const x=ref.pts[i][0];cross.setAttribute("x1",px(x));cross.setAttribute("x2",px(x));cross.style.display="";
    tip.innerHTML=`<b>${head(x)}</b>`+series.filter(q=>i<q.pts.length).sort((a,c)=>c.pts[i][1]-a.pts[i][1]).map(q=>`<div>${swatch(q.r)}${q.r.name}<span style="margin-left:auto">${q.pts[i][1].toFixed(2)}</span></div>`).join("");
    tip.style.display="block";
    tip.style.left=Math.min(e.clientX+14,innerWidth-tip.offsetWidth-4)+"px";tip.style.top=Math.max(4,Math.min(e.clientY+14,innerHeight-tip.offsetHeight-4))+"px";
  };
  svg.onmouseleave=()=>{tip.style.display="none";cross.style.display="none"};
}
function draw(){
  const sel=RUNS.filter(r=>on.has(r.name));
  const low=sel.length?Math.floor(Math.min(...sel.map(r=>r.min))*10)/10:0, hi=CUT, lo=low<hi?low:0;
  const nb=Math.round(Math.min(600,Math.max(110,(hi-lo)/0.1))), w=(hi-lo)/nb;
  const dist=sel.map(r=>{const bins=Array(nb).fill(0);for(const [v,c] of r.items){if(v>hi)break;bins[Math.max(0,Math.min(nb-1,Math.floor((v-lo)/w)))]+=c}
    return {r,pts:bins.map((b,i)=>[lo+(i+.5)*w,100*b/r.n/w])}});
  chart(document.getElementById("dist"),dist,lo,hi,1.08*Math.max(0,...dist.flatMap(q=>q.pts.map(p=>p[1])))||1,
        ticks(lo,hi,12).map(t=>[t,t]),x=>x,"latency (us)","% of samples per us",x=>x.toFixed(2)+" us");
  const pct=sel.map(r=>({r,pts:r.pct.filter(p=>p[1]<=CUT)}));
  const ends=pct.filter(q=>q.pts.length).map(q=>q.pts[q.pts.length-1]), xmax=Math.max(10,...ends.map(p=>p[0]));
  const xt=[[1,"0%"],[2,"50%"],[10,"90%"],[20,"95%"],[100,"99%"],[1000,"99.9%"],[10000,"99.99%"]].filter(t=>t[0]<=xmax*1.0001);
  chart(document.getElementById("pct"),pct,1,xmax,ends.length?Math.min(CUT,1.05*Math.max(...ends.map(p=>p[1]))):1,
        xt,Math.log10,"percentile","latency (us)",x=>"p"+(100*(1-1/x)).toFixed(x<100?1:2)+" (us)");
  for(const b of legend.querySelectorAll("button[data-n]")){const r=RUNS.find(q=>q.name===b.dataset.n);b.innerHTML=swatch(r)+r.name;b.classList.toggle("off",!on.has(r.name));b.setAttribute("aria-pressed",on.has(r.name))}
}
const legend=document.getElementById("legend");
const redraw=()=>{draw();table()};
function button(row,label,click){const b=document.createElement("button");b.textContent=label;b.onclick=click;row.appendChild(b);return b}
for(const [g,names] of GROUPS){
  const row=document.createElement("div");row.className="row";legend.appendChild(row);
  const head=document.createElement("span");head.textContent=GROUPS.length>1?PREFIX+g:"Runs";row.appendChild(head);
  button(row,"all",()=>{names.forEach(add);redraw()}).className="quiet";
  button(row,"none",()=>{names.forEach(n=>on.delete(n));redraw()}).className="quiet";
  for(const n of names){
    const b=button(row,n,e=>{if(e.detail>1)return;on.has(n)?on.delete(n):add(n);redraw()});b.dataset.n=n;
    b.ondblclick=()=>{on.clear();add(n);redraw()};
  }
}
function table(){
  document.getElementById("tab").innerHTML="<tr><th>run</th><th>stable from (min)</th><th>samples</th><th>min</th><th>p50</th><th>p90</th><th>p99</th><th>p99.9</th><th>max</th><th>above "+CUT+" us</th><th>mean up to "+CUT+" us</th><th>sigma up to "+CUT+" us</th></tr>"+
    RUNS.filter(r=>on.has(r.name)).map(r=>{let k=0,n=0,s=0,q=0;for(const [v,c] of r.items){if(v>CUT)k+=c;else{n+=c;s+=v*c;q+=v*v*c}}
      const m=s/n, sd=Math.sqrt(Math.max(0,q/n-m*m)), f=n?m.toFixed(2):"-", g=n?sd.toFixed(2):"-";
      return `<tr><td>${swatch(r)} ${r.name}</td><td>${r.start}</td><td>${r.n}</td>`+[r.min,...r.stats,r.max].map(v=>`<td>${v.toFixed(2)}</td>`).join("")+`<td>${(100*k/r.n).toFixed(2)}%</td><td>${f}</td><td>${g}</td></tr>`}).join("");
}
const slider=document.getElementById("slider"), box=document.getElementById("cutbox");
const toPos=v=>Math.round(1000*Math.log(v/CMIN)/Math.log(CMAX/CMIN));
function setCut(v,from){
  CUT=clamp(Math.round(v*10)/10);
  if(from!==slider)slider.value=toPos(CUT);
  if(from!==box)box.value=CUT;
  draw();table();
}
slider.oninput=()=>setCut(CMIN*(CMAX/CMIN)**(slider.value/1000),slider);
box.min=CMIN;box.max=CMAX;box.onchange=()=>setCut(parseFloat(box.value)||CUT);
slider.value=toPos(CUT);box.value=CUT;
const known=asked.filter(n=>RUNS.some(r=>r.name===n)), unknown=asked.filter(n=>!known.includes(n));
(known.length?known:GROUPS[0][1]).forEach(add);
if(unknown.length){const w=document.getElementById("warn");w.textContent="Not in this report: "+unknown.join(", ")+(known.length?"":" (showing the usual selection)");w.hidden=false}
redraw();
</script>
"""


def load(root, run, metric):
    parts = R.run_parts(os.path.join(root, "logs-" + run))
    if not parts:
        sys.exit("run not found: " + run)
    metrics = R.read_logs(parts)
    if metric not in metrics:
        sys.exit("run %s has no metric %s (has: %s)" % (run, metric, ", ".join(sorted(metrics))))
    m = metrics[metric]
    complete, _, keep = R.select_intervals(m)
    items = sorted(m.merged(keep).items())
    total = sum(c for _, c in items)
    us = lambda p: R.percentile(items, total, p) / 1000.0
    # one common log grid in x = 1/(1-p), so that hovering compares the runs at the same percentile; each ends at its maximum
    end = 2.0 * total
    xs = [x for x in (10 ** (i / 60.0) for i in range(600)) if x < end] + [end]
    return {"name": run, "n": total, "start": round((keep[0][0] - complete[0][0]) / 60.0), "min": items[0][0] / 1000.0,
            "max": items[-1][0] / 1000.0, "stats": [us(50), us(90), us(99), us(99.9)],
            "pct": [[x, us(100 * (1 - 1 / x))] for x in xs], "items": [[v / 1000.0, c] for v, c in items]}


def shown(name):
    """Name used on the page: the component prefix is shortened (market-maker -> mm, exchange -> ex)."""
    for long, short in (("market-maker.", "mm."), ("exchange.", "ex.")):
        if name.startswith(long):
            return short + name[len(long):]
    return name


def main():
    ap = argparse.ArgumentParser(description="Overlay one metric of many runs")
    ap.add_argument("runs", nargs="*")
    ap.add_argument("--group", action="append", default=[], help="NAME=RUN,RUN,... one button per group")
    ap.add_argument("--metric", default="exchange.d")
    ap.add_argument("--root", default="C:/temp")
    ap.add_argument("--cut", type=float, default=6.0, help="initial position of the cutoff slider (us)")
    ap.add_argument("--group-prefix", default="Exchange on ", help="text before each group name")
    ap.add_argument("--title", default=None)
    ap.add_argument("-o", "--output", default="overlay.html")
    args = ap.parse_args()
    groups = [(g.split("=", 1)[0], g.split("=", 1)[1].split(",")) for g in args.group] or [("all", args.runs)]
    names = [n for _, runs in groups for n in runs]
    if not names:
        ap.error("give runs or --group")
    data = [load(args.root, r, args.metric) for r in dict.fromkeys(names)]
    page = (PAGE.replace("__TITLE__", shown(args.title or args.metric + ": " + str(len(data)) + " runs")).replace("__CUT__", json.dumps(args.cut))
            .replace("__PREFIX__", json.dumps(args.group_prefix))
            .replace("__GROUPS__", json.dumps(groups))
            .replace("__DATA__", json.dumps(data, separators=(",", ":"))))
    with open(args.output, "w", encoding="utf-8") as f:
        f.write(page)
    for d in data:
        print("%-5s start %3d n %6d min %.2f p50 %.2f p90 %.2f p99 %.2f p99.9 %.2f max %.2f" % (
            d["name"], d["start"], d["n"], d["min"], d["stats"][0], d["stats"][1], d["stats"][2], d["stats"][3], d["max"]))
    print("wrote " + args.output)


if __name__ == "__main__":
    main()
