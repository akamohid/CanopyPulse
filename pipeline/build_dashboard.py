#!/usr/bin/env python3
"""Builds canopy_dashboard.html (self-contained, no internet, no extra libraries) from the pipeline outputs.
Usage:  python build_dashboard.py                      (default folder: D:\\# Mohid-FYP\\canopy; needs pandas + numpy only)
        python build_dashboard.py "D:\\other\\folder"
Reads:  indices_daily.csv, spectra_daily.csv, tile_phenology_camera_curve.csv (optional)"""
import json, sys
from pathlib import Path
import numpy as np, pandas as pd

root = Path(sys.argv[1] if len(sys.argv) > 1 else r"D:\# Mohid-FYP\canopy")
idx = pd.read_csv(root / "indices_daily.csv", dtype={"camera": str}, parse_dates=["day"])
spec = pd.read_csv(root / "spectra_daily.csv", dtype={"camera": str}, parse_dates=["day"])
adj_names, adjf = [], root / "indices_daily_adj.csv"
if adjf.exists():                                       # sun-angle-adjusted values replace the raw ones for the indices they cover
    A = pd.read_csv(adjf, dtype={"camera": str}, parse_dates=["day"])
    adj_names = [c for c in A.columns if c in idx.columns and c not in {"camera", "roi_id", "day", "n_frames", "cx", "cy", "array_id", "treatment", "source", "tile_row", "tile_col", "brightness"}]
    idx = idx.merge(A[["camera", "roi_id", "day"] + adj_names].rename(columns={k: k + "__a" for k in adj_names}), on=["camera", "roi_id", "day"], how="left")
    for k in adj_names: idx[k] = idx[k + "__a"].fillna(idx[k])
    idx = idx.drop(columns=[k + "__a" for k in adj_names])
days = pd.DatetimeIndex(sorted(idx["day"].unique()))
C = ["245", "246"]
META = {"camera", "roi_id", "day", "n_frames", "source", "array_id", "treatment", "tile_row", "tile_col", "cx", "cy", "brightness"}
names = [c for c in idx.columns if c not in META]
BAD = ["MTCI", "Maccioni", "IRECI", "S2REP", "REP_LE", "REP_extrap", "REDSI", "MRESRI", "TTVI"]
MAPS = ["WI_WBI", "NDRE", "NDVI", "CIre"]
cl = lambda a: [None if not np.isfinite(v) else round(float(v), 4) for v in np.asarray(a, float).ravel()]

# explorer: per index and camera, median and 25/75% over tiles, per day
ex = {k: {c: [cl(idx[idx.camera == c].groupby("day")[k].agg(f).reindex(days)) for f in
              (np.nanmedian, lambda s: s.quantile(.25), lambda s: s.quantile(.75))] for c in C} for k in names}
# tile maps (7-day smoothed per tile)
tiles, maps = {}, {}
for c in C:
    g = idx[idx.camera == c]
    t = g.drop_duplicates("roi_id").sort_values("roi_id")
    tiles[c] = [[int(r.cx), int(r.cy)] for r in t.itertuples()]
    maps[c] = {k: [cl(v) for v in g.pivot(index="day", columns="roi_id", values=k).reindex(days)
                   .rolling(7, min_periods=3, center=True).median().T.to_numpy()] for k in MAPS}
# spectral waterfall: % change per band vs 15 Mar-15 Apr
sh = [f"shape_b{i:02d}" for i in range(25)]
wl = json.loads((root / "band_map.json").read_text())["wavelengths_nm"] if (root / "band_map.json").exists() else list(range(665, 976, 13))
wf = {}
for c in C:
    g = spec[spec.camera == c].groupby("day")[sh].median().reindex(days)
    rel = (g / g["2026-03-15":"2026-04-15"].median() - 1) * 100
    wf[c] = [cl(np.round(rel[b].rolling(7, min_periods=3, center=True).median(), 2)) for b in sh]
# events: days where BOTH cameras jump together (robust z of the residual from a 9-day median)
def events(k):
    z = {}
    for c in C:
        s = idx[idx.camera == c].groupby("day")[k].median().reindex(days)
        r = s - s.rolling(9, center=True, min_periods=4).median()
        z[c] = r / (1.4826 * (r - r.median()).abs().median())
    m = (z["245"].abs() > 3.5) & (z["246"].abs() > 3.5) & (np.sign(z["245"]) == np.sign(z["246"]))
    return [[k, str(d.date()), round(float(z["245"][d]), 1), round(float(z["246"][d]), 1)] for d in z["245"].index[m]]
ev = sorted(sum((events(k) for k in ("WI_WBI", "NDRE")), []), key=lambda e: -min(abs(e[2]), abs(e[3])))[:12]
# share of each tile's curve explained by the camera-wide curve
share = {}
for k in MAPS:
    r2 = []
    for c in C:
        P = idx[idx.camera == c].pivot(index="day", columns="roi_id", values=k).rolling(7, min_periods=3, center=True).median()["2026-03-15":]
        m = P.median(axis=1)
        r2 += [np.corrcoef(P[t].dropna(), m[P[t].dropna().index])[0, 1] ** 2 for t in P.columns]
    share[k] = round(float(np.median(r2)) * 100, 1)
cp = {}
f = root / "tile_phenology_camera_curve.csv"
if f.exists():
    for r in pd.read_csv(f, dtype={"camera": str}).itertuples():
        cp.setdefault(r.index, {})[r.camera] = str(r.onset_date)
BR = {"Chlorophyll & nitrogen": ["CIre", "MTCI", "NDRE", "IRECI", "S2REP", "REP_LE", "REP_extrap", "Maccioni", "SR705", "ND705", "VOG1", "VOG2", "NDI_704_665", "REAI", "Rededge_dr"],
      "Photosynthesis & GPP": ["NDVI", "NIRv", "kNDVI", "EVI2", "FCVI", "SCCCI", "RVI_SR", "RDVI", "R755", "R936"],
      "Canopy structure & biomass": ["TTVI", "NAOC", "ISI"],
      "Stress & water": ["RVSI", "REDSI", "MRESRI", "WI_WBI", "Ctr2", "Ctr4", "Ctr5", "NDI45"]}
branches = {b: [k for k in v if k in names] for b, v in BR.items()}
rest = [k for k in names if not any(k in v for v in BR.values())]
if rest: branches["Other"] = rest                      # any new index appears automatically
lstm, lf = {}, root / "lstm_all_results.csv"           # LSTM panel fills itself when this file exists
if lf.exists():
    g = pd.read_csv(lf).groupby(["index", "model", "h"]).skill_vs_persistence.mean().unstack("model")
    for (k, h), r in g.iterrows():
        lstm.setdefault(k, {})[str(h)] = [None if pd.isna(r.get(m)) else round(float(r[m]), 3) for m in ("lstm", "ridge_ar")]
D = {"days": [str(d.date()) for d in days], "names": names, "bad": BAD, "maps": MAPS, "ex": ex, "tiles": tiles,
     "maps_data": maps, "wl": wl, "wf": wf, "ev": ev, "share": share, "cp": cp, "branches": branches, "lstm": lstm, "adj": adj_names}

HTML = r"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover"><title>Canopy spectral monitoring, BIFoR FACE</title>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Public+Sans:wght@400;600;800&display=swap">
<style>
:root{--bg:#f3f5f2;--card:#fff;--ink:#12261e;--mut:#5d6f66;--line:#d3dbd6;--c245:#0e7c86;--c246:#c2790e;--acc:#a3246b;box-sizing:border-box;padding-top:env(safe-area-inset-top,0px);padding-bottom:env(safe-area-inset-bottom,0px)}
@media(prefers-color-scheme:dark){:root:not([data-theme="light"]){--bg:#0e1814;--card:#16241e;--ink:#e6efea;--mut:#98ab9f;--line:#2a3d34;--c245:#3cc3cf;--c246:#f0a63a;--acc:#ee6fb0}}
:root[data-theme="dark"]{--bg:#0e1814;--card:#16241e;--ink:#e6efea;--mut:#98ab9f;--line:#2a3d34;--c245:#3cc3cf;--c246:#f0a63a;--acc:#ee6fb0}
html{scroll-padding-top:env(safe-area-inset-top,0px)}*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.5 "Public Sans","Segoe UI",system-ui,sans-serif}
main{max-width:1120px;margin:0 auto;padding:28px 18px 60px}h1{font-size:clamp(28px,4.4vw,46px);line-height:1.05;margin:0 0 10px;font-weight:800;letter-spacing:-.02em}
h2{font-size:22px;margin:46px 0 6px;font-weight:800}p.l{color:var(--mut);margin:0 0 14px;max-width:70ch}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px}.row{display:flex;gap:14px;flex-wrap:wrap}.row>*{flex:1 1 340px;min-width:0}
.ctl{display:flex;gap:16px;align-items:center;flex-wrap:wrap;margin:10px 0}select,button,input{font:inherit;color:var(--ink)}
select,button{background:var(--card);border:1px solid var(--line);border-radius:7px;padding:6px 10px;cursor:pointer}button:focus-visible,select:focus-visible,input:focus-visible{outline:2px solid var(--acc);outline-offset:2px}
button.p{background:var(--ink);color:var(--bg);border-color:var(--ink);min-width:84px}
svg{width:100%;height:auto;display:block}text{fill:var(--mut);font-size:11px}.big{font-size:34px;font-weight:800;letter-spacing:-.02em}.mut{color:var(--mut)}
#tip{position:absolute;pointer-events:none;background:var(--ink);color:var(--bg);padding:6px 9px;border-radius:6px;font-size:12px;display:none;white-space:nowrap}
table{border-collapse:collapse;width:100%;font-size:14px}td,th{padding:6px 8px;border-bottom:1px solid var(--line);text-align:left}
.bar{height:10px;background:var(--c245);border-radius:5px}.lg{display:inline-block;width:12px;height:12px;border-radius:3px;margin-right:5px;vertical-align:-1px}
.mc{border:1px solid var(--line);border-radius:8px;padding:6px 8px;cursor:pointer;background:var(--card)}.mc.on{border-color:var(--acc);box-shadow:0 0 0 1px var(--acc)}#mini{display:grid;grid-template-columns:repeat(auto-fill,minmax(210px,1fr));gap:8px}
</style></head><body><main>
<h1>Watching a forest canopy change, week by week</h1>
<p class="l">Two cameras, 25 spectral bands, 1 January to 2 June 2026 at the BIFoR FACE site. Index values are relative to 15 March to 15 April because no calibration frames exist yet, so read trends, not absolute values.</p>
<div class="card"><div class="ctl"><button class="p" id="play">Play</button><input id="sl" type="range" min="0" value="0" style="flex:1;min-width:160px" aria-label="Day">
<label>Index <select id="mx"></select></label><label><input type="checkbox" id="rm"> Remove the shared signal</label></div>
<div class="row" id="maps"></div><p class="mut" style="margin:8px 0 0">Each square is a 24 px tile of canopy. With the shared signal removed, only how a tile differs from its camera's median remains.</p></div>

<h2>Season curves</h2><p class="l">Pick a branch, then click any of its indices. The chart shows the median of canopy tiles with the 25-75% range. Pink lines mark where a rise begins; the grey line is the 10 March switch from 8-bit to 10-bit images.</p>
<div class="card" style="margin-bottom:14px"><div class="ctl" id="br"></div><div id="mini"></div></div>
<div class="card" style="position:relative"><div class="ctl"><label>Index <select id="ix"></select></label><label>Smoothing <input id="sm" type="range" min="1" max="15" value="7"> <span id="sv">7</span> d</label><label><input type="checkbox" id="rate"> Show daily change</label>
<span><i class="lg" style="background:var(--c245)"></i>Camera 245 <i class="lg" style="background:var(--c246);margin-left:10px"></i>Camera 246</span></div><div id="ex"></div><div id="tip"></div></div>

<h2>Which wavelengths moved</h2><p class="l">Percent change of each band's share of the spectrum since mid-March. Near-infrared bands rise and the 923-975 nm water-absorption bands fall as the canopy leafs out.</p>
<div class="row" id="wf"></div>

<h2>Shared events and how much is shared</h2>
<div class="row"><div class="card"><b>Days both cameras jumped together</b><p class="mut" style="margin:2px 0 8px">Robust z-scores against a 9-day median; likely weather or lighting.</p><table id="ev"></table></div>
<div class="card"><b>Share of a tile's curve explained by its camera-wide curve</b><div id="sh"></div><p class="mut">High values mean the season's main signal is common to the whole scene, so it mixes canopy change with sky and illumination.</p></div></div>
<h2>Forecast skill by index (LSTM)</h2><p class="l">Average over both cameras and four start dates, against 'tomorrow = today': right of the centre is better. Pink is the LSTM, grey a linear model on the same inputs.</p>
<div class="card" id="lst"></div>
</main><script>
const D=__DATA__,days=D.days,n=days.length,C=["245","246"],$=s=>document.querySelector(s);
const fmt=d=>new Date(d).toLocaleDateString("en-GB",{day:"numeric",month:"short"});
const roll=(a,w)=>{if(w<2)return a;const h=w>>1;return a.map((_,i)=>{const s=a.slice(Math.max(0,i-h),i+h+1).filter(v=>v!=null).sort((x,y)=>x-y);return s.length?s[s.length>>1]:null})};
const hex=c=>[1,3,5].map(i=>parseInt(c.slice(i,i+2),16));
const ramp=(st,t)=>{t=Math.max(0,Math.min(1,t));const p=t*(st.length-1),i=Math.min(Math.floor(p),st.length-2),f=p-i,a=hex(st[i]),b=hex(st[i+1]);return"rgb("+a.map((v,j)=>Math.round(v+(b[j]-v)*f)).join(",")+")"};
const SEQ=["#26264f","#2a6f97","#3fa796","#cfd96a","#f4a83a"],DIV=["#2f5fa8","#e8ecea","#b5461f"];
const pct=(a,q)=>{const s=a.filter(v=>v!=null).sort((x,y)=>x-y);return s[Math.floor(q*(s.length-1))]};
const med=a=>{const s=a.filter(v=>v!=null).sort((x,y)=>x-y);return s.length?s[s.length>>1]:null};
const lab=k=>k+(D.bad.includes(k)?" (unreliable here)":"");
// ---- hero
$("#mx").innerHTML=D.maps.map(k=>`<option>${k}</option>`).join("");$("#sl").max=n-1;
C.forEach(c=>{$("#maps").insertAdjacentHTML("beforeend",`<div><b style="color:var(--c${c})">Camera ${c}</b> <span class="mut" id="r${c}"></span><svg viewBox="0 0 409 217" id="m${c}">${D.tiles[c].map((t,i)=>`<rect id="t${c}_${i}" x="${t[0]-12}" y="${t[1]-12}" width="24" height="24" rx="2" fill="#888"/>`).join("")}</svg></div>`)});
let st={i:0,play:false,dom:[0,1],dm:{}};
function setScale(){const k=$("#mx").value,rm=$("#rm").checked,all=[];st.dm={};
 C.forEach(c=>{const M=D.maps_data[c][k];st.dm[c]=days.map((_,i)=>med(M.map(r=>r[i])));M.forEach(r=>r.forEach((v,i)=>{if(v!=null)all.push(rm?v-st.dm[c][i]:v)}))});
 st.dom=rm?[-Math.max(Math.abs(pct(all,.02)),Math.abs(pct(all,.98))),Math.max(Math.abs(pct(all,.02)),Math.abs(pct(all,.98)))]:[pct(all,.02),pct(all,.98)];paint()}
function paint(){const k=$("#mx").value,rm=$("#rm").checked,i=st.i,[lo,hi]=st.dom;$("#sl").value=i;
 C.forEach(c=>{D.maps_data[c][k].forEach((r,j)=>{const v=r[i],e=$(`#t${c}_${j}`);if(v==null){e.setAttribute("fill","#8883");return}const x=rm?v-st.dm[c][i]:v;e.setAttribute("fill",ramp(rm?DIV:SEQ,(x-lo)/(hi-lo||1)))});
  $("#r"+c).textContent=fmt(days[i])+" ,  scene median "+(st.dm[c][i]==null?"-":st.dm[c][i].toFixed(3))});}
$("#mx").onchange=$("#rm").onchange=setScale;$("#sl").oninput=e=>{st.i=+e.target.value;paint()};
$("#play").onclick=()=>{st.play=!st.play;$("#play").textContent=st.play?"Pause":"Play";if(st.play&&st.i>=n-1)st.i=0};
setInterval(()=>{if(st.play){st.i++;if(st.i>=n){st.i=n-1;st.play=false;$("#play").textContent="Play"}paint()}},110);
// ---- season curves
$("#ix").innerHTML=`<optgroup label="Usable for trends">${D.names.filter(k=>!D.bad.includes(k)).map(k=>`<option>${k}</option>`).join("")}</optgroup><optgroup label="Unreliable without calibration">${D.bad.map(k=>`<option>${k}</option>`).join("")}</optgroup>`;
function drawEx(){const k=$("#ix").value,w=+$("#sm").value,rate=$("#rate").checked,W=1000,H=340,m={l:56,r:14,t:12,b:26};$("#sv").textContent=w;
 const S=C.map(c=>{const e=D.ex[k][c];let md=roll(e[0],w),a=roll(e[1],w),b=roll(e[2],w);if(rate){md=md.map((v,i)=>i&&i<n-1&&md[i+1]!=null&&md[i-1]!=null?(md[i+1]-md[i-1])/2:null);a=b=null}return{c,md,a,b}});
 const vs=S.flatMap(s=>[...s.md,...(s.a||[]),...(s.b||[])]).filter(v=>v!=null);let lo=Math.min(...vs),hi=Math.max(...vs);const pd=(hi-lo)*.06||1;lo-=pd;hi+=pd;
 const X=i=>m.l+i*(W-m.l-m.r)/(n-1),Y=v=>H-m.b-(v-lo)/(hi-lo)*(H-m.t-m.b);
 const path=a=>{let d="",pen=0;a.forEach((v,i)=>{if(v==null){pen=0;return}d+=(pen?"L":"M")+X(i).toFixed(1)+" "+Y(v).toFixed(1);pen=1});return d};
 let g="";for(let j=0;j<5;j++){const v=lo+(hi-lo)*j/4;g+=`<line x1="${m.l}" x2="${W-m.r}" y1="${Y(v)}" y2="${Y(v)}" stroke="var(--line)"/><text x="${m.l-6}" y="${Y(v)+4}" text-anchor="end">${Math.abs(v)<10?v.toFixed(3):v.toFixed(1)}</text>`}
 days.forEach((d,i)=>{if(d.endsWith("-01"))g+=`<text x="${X(i)}" y="${H-8}" text-anchor="middle">${fmt(d).split(" ")[1]}</text>`});
 const sw=days.indexOf("2026-03-10");g+=`<line x1="${X(sw)}" x2="${X(sw)}" y1="${m.t}" y2="${H-m.b}" stroke="var(--mut)" stroke-dasharray="3 4"/>`;
 S.forEach(s=>{if(s.a){const ok=s.a.map((v,i)=>v!=null&&s.b[i]!=null?i:-1).filter(i=>i>=0);g+=`<path d="M${ok.map(i=>X(i)+" "+Y(s.b[i])).join("L")}L${ok.reverse().map(i=>X(i)+" "+Y(s.a[i])).join("L")}Z" fill="var(--c${s.c})" opacity=".16"/>`}
  g+=`<path d="${path(s.md)}" fill="none" stroke="var(--c${s.c})" stroke-width="2.4"/>`;const o=D.cp[k]&&D.cp[k][s.c];if(o&&!rate){const i=days.indexOf(o);if(i>=0)g+=`<line x1="${X(i)}" x2="${X(i)}" y1="${m.t}" y2="${H-m.b}" stroke="var(--acc)" stroke-width="1.6"/>`}});
 $("#ex").innerHTML=`<svg viewBox="0 0 ${W} ${H}" id="exs">${g}<line id="cx" y1="${m.t}" y2="${H-m.b}" stroke="var(--ink)" opacity="0" /><rect x="${m.l}" y="0" width="${W-m.l-m.r}" height="${H}" fill="transparent" id="hv"/></svg>`;
 const sv=$("#exs"),tip=$("#tip"),box=$("#ex");$("#hv").onmousemove=e=>{const r=sv.getBoundingClientRect(),x=(e.clientX-r.left)/r.width*W,i=Math.round((x-m.l)/((W-m.l-m.r)/(n-1)));if(i<0||i>=n)return;
  const cx=$("#cx");cx.setAttribute("x1",X(i));cx.setAttribute("x2",X(i));cx.setAttribute("opacity",".5");tip.style.display="block";
  tip.innerHTML=`<b>${fmt(days[i])}</b><br>`+S.map(s=>`Camera ${s.c}: ${s.md[i]==null?"-":s.md[i].toFixed(4)}`).join("<br>");
  const b=box.getBoundingClientRect(),p=box.parentNode.getBoundingClientRect();tip.style.left=Math.min(e.clientX-p.left+14,p.width-150)+"px";tip.style.top=(e.clientY-p.top+14)+"px"};
 $("#hv").onmouseleave=()=>{tip.style.display="none";$("#cx").setAttribute("opacity","0")}}
$("#ix").value="WI_WBI";$("#ix").onchange=$("#sm").oninput=$("#rate").onchange=drawEx;
const spark=k=>{const W=240,H=70,S=C.map(c=>roll(D.ex[k][c][0],7)),v=S.flat().filter(x=>x!=null);if(!v.length)return"";const lo=Math.min(...v),hi=Math.max(...v),X=i=>4+i*(W-8)/(n-1),Y=x=>H-6-(x-lo)/((hi-lo)||1)*(H-12);
 return`<svg viewBox="0 0 ${W} ${H}">${S.map((s,j)=>{let d="",pen=0;s.forEach((x,i)=>{if(x==null){pen=0;return}d+=(pen?"L":"M")+X(i).toFixed(1)+" "+Y(x).toFixed(1);pen=1});return`<path d="${d}" fill="none" stroke="var(--c${C[j]})" stroke-width="1.8"/>`}).join("")}</svg>`};
let curBr=Object.keys(D.branches)[0];
function drawBr(){$("#br").innerHTML=Object.keys(D.branches).map(b=>`<button class="${b===curBr?"p":""}" data-b="${b}">${b} <span class="mut">${D.branches[b].length}</span></button>`).join("");
 $("#mini").innerHTML=D.branches[curBr].map(k=>`<div class="mc${k===$("#ix").value?" on":""}" data-k="${k}"><b>${k}</b>${D.bad.includes(k)?' <span class="mut">(unreliable here)</span>':""}${D.adj.includes(k)?' <span class="mut">sun-angle adjusted</span>':""}${spark(k)}</div>`).join("")}
$("#br").onclick=e=>{const b=e.target.closest("button");if(b){curBr=b.dataset.b;drawBr()}};
$("#mini").onclick=e=>{const c=e.target.closest(".mc");if(c){$("#ix").value=c.dataset.k;drawEx();drawBr()}};
$("#ix").addEventListener("change",drawBr);drawBr();
(function(){const el=$("#lst"),ks=Object.keys(D.lstm||{});if(!ks.length){el.innerHTML='<span class="mut">No LSTM results found. Run canopy_lstm.ps1, then rebuild this page.</span>';return}
 let h="7";const draw=()=>{const lim=Math.max(.5,...ks.flatMap(k=>(D.lstm[k][h]||[]).map(v=>Math.abs(v||0))));
  let o='<div class="ctl">'+["1","7","14"].map(x=>`<button class="${x===h?"p":""}" data-h="${x}">${x}-day forecast</button>`).join("")+"</div>";
  const bar=(v,c)=>v==null?"":`<div style="height:7px;margin:1px 0;background:${c};width:${Math.min(50,Math.abs(v)/lim*50)}%;margin-left:${v<0?50-Math.min(50,Math.abs(v)/lim*50):50}%"></div>`;
  Object.entries(D.branches).forEach(([b,L])=>{const rows=L.filter(k=>D.lstm[k]&&D.lstm[k][h]);if(!rows.length)return;o+=`<div class="mut" style="margin:12px 0 4px">${b}</div>`;
   rows.forEach(k=>{const[a,r]=D.lstm[k][h];o+=`<div style="display:grid;grid-template-columns:130px 1fr 48px;gap:8px;align-items:center;font-size:13px"><span>${k}${D.bad.includes(k)?"*":""}</span><div>${bar(a,"var(--acc)")}${bar(r,"var(--mut)")}</div><span>${a==null?"-":a.toFixed(2)}</span></div>`})});
  el.innerHTML=o+'<p class="mut" style="margin:10px 0 0">* unreliable without calibration. Values: LSTM skill.</p>'};
 el.onclick=e=>{const b=e.target.closest("button");if(b){h=b.dataset.h;draw()}};draw()})();
// ---- waterfall
function drawWf(c){const W=520,H=300,m={l:40,r:6,t:6,b:22},cw=(W-m.l-m.r)/n,ch=(H-m.t-m.b)/25,Z=D.wf[c],all=Z.flat(),L=Math.max(Math.abs(pct(all,.02)),Math.abs(pct(all,.98)));let g="";
 Z.forEach((r,b)=>r.forEach((v,i)=>{if(v!=null)g+=`<rect x="${m.l+i*cw}" y="${m.t+(24-b)*ch}" width="${cw+.4}" height="${ch+.4}" fill="${ramp(DIV,.5+v/(2*L))}"/>`}));
 for(let b=0;b<25;b+=6)g+=`<text x="${m.l-4}" y="${m.t+(24-b)*ch+ch*.8}" text-anchor="end">${D.wl[b]}</text>`;
 days.forEach((d,i)=>{if(d.endsWith("-01"))g+=`<text x="${m.l+i*cw}" y="${H-6}">${fmt(d).split(" ")[1]}</text>`});
 return`<div class="card"><b style="color:var(--c${c})">Camera ${c}</b> <span class="mut">nm, ±${L.toFixed(0)}% scale</span><svg viewBox="0 0 ${W} ${H}">${g}</svg></div>`}
$("#wf").innerHTML=C.map(drawWf).join("");
// ---- events and shared share
$("#ev").innerHTML="<tr><th>Date</th><th>Index</th><th>Cam 245 z</th><th>Cam 246 z</th></tr>"+(D.ev.length?D.ev.map(e=>`<tr><td>${fmt(e[1])}</td><td>${e[0]}</td><td>${e[2]}</td><td>${e[3]}</td></tr>`).join(""):"<tr><td colspan=4>None above the threshold.</td></tr>");
$("#sh").innerHTML=Object.entries(D.share).map(([k,v])=>`<div style="margin:10px 0 2px">${k} <b>${v}%</b></div><div class="bar" style="width:${v}%"></div>`).join("");
setScale();drawEx();
</script></body></html>"""

out = root / "canopy_dashboard.html"
out.write_text(HTML.replace("__DATA__", json.dumps(D, separators=(",", ":"))), encoding="utf-8")
print(f"wrote {out}  ({out.stat().st_size / 1e6:.2f} MB)")
