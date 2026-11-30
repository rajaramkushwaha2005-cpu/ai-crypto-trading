import os, time
from datetime import datetime
from flask import Flask, jsonify, request, Response
import pandas as pd
import requests

app = Flask(__name__)
BASE = "https://api.india.delta.exchange"
CACHE = {}
TFS = {"1m":60,"3m":180,"5m":300,"15m":900,"30m":1800,"1h":3600,"2h":7200,"4h":14400,"6h":21600,"12h":43200,"1d":86400,"1w":604800}

def api(path, params=None):
    r=requests.get(BASE+path,params=params,headers={"Accept":"application/json"},timeout=15)
    r.raise_for_status()
    j=r.json()
    if not j.get("success"): raise RuntimeError(j.get("error","Delta API error"))
    return j.get("result") or []

def candles(symbol, tf, limit=300):
    if tf not in TFS: raise ValueError("Invalid timeframe")
    limit=max(50,min(int(limit),1000)); end=int(time.time()); start=end-TFS[tf]*limit
    rows=api("/v2/history/candles",{"resolution":tf,"symbol":symbol.upper(),"start":start,"end":end})
    df=pd.DataFrame(rows or [])
    if df.empty or not {"time","open","high","low","close"}.issubset(df.columns): raise RuntimeError("Candles unavailable")
    df=df.sort_values("time").drop_duplicates("time")
    out=[]
    for _,x in df.iterrows():
        try: out.append({"time":int(x.time),"open":float(x.open),"high":float(x.high),"low":float(x.low),"close":float(x.close),"volume":float(x.get("volume",x.get("v",0)) or 0)})
        except (ValueError,TypeError): pass
    return out

def analyse(data):
    d=pd.DataFrame(data); c=d.close
    e20=c.ewm(span=20,adjust=False).mean(); e50=c.ewm(span=50,adjust=False).mean()
    diff=c.diff(); gain=diff.clip(lower=0).ewm(alpha=1/14,adjust=False).mean(); loss=(-diff.clip(upper=0)).ewm(alpha=1/14,adjust=False).mean()
    rsi=(100-100/(1+gain/loss.replace(0,float("nan")))).fillna(50)
    macd=c.ewm(span=12,adjust=False).mean()-c.ewm(span=26,adjust=False).mean(); sig=macd.ewm(span=9,adjust=False).mean()
    mid=c.rolling(20).mean(); sd=c.rolling(20).std(ddof=0)
    bull=e20.iloc[-1]>e50.iloc[-1] and rsi.iloc[-1]>50 and macd.iloc[-1]>sig.iloc[-1]
    bear=e20.iloc[-1]<e50.iloc[-1] and rsi.iloc[-1]<50 and macd.iloc[-1]<sig.iloc[-1]
    votes=sum([e20.iloc[-1]>e50.iloc[-1],rsi.iloc[-1]>50,macd.iloc[-1]>sig.iloc[-1]])
    return {"signal":"BUY" if bull else "SELL" if bear else "WAIT","agreement":round(max(votes,3-votes)/3*100),
      "price":float(c.iloc[-1]),"ema20":float(e20.iloc[-1]),"ema50":float(e50.iloc[-1]),"rsi":float(rsi.iloc[-1]),
      "macd":float(macd.iloc[-1]),"macdSignal":float(sig.iloc[-1]),
      "bbUpper":float(mid.iloc[-1]+2*sd.iloc[-1]) if pd.notna(sd.iloc[-1]) else None,
      "bbLower":float(mid.iloc[-1]-2*sd.iloc[-1]) if pd.notna(sd.iloc[-1]) else None,
      "reasons":[("EMA20 above EMA50" if e20.iloc[-1]>e50.iloc[-1] else "EMA20 below EMA50"),
      f"RSI {rsi.iloc[-1]:.1f} ("+("above" if rsi.iloc[-1]>50 else "below")+" 50)",
      "MACD bullish" if macd.iloc[-1]>sig.iloc[-1] else "MACD bearish"]}

@app.get("/api/markets")
def markets():
    try:
        now=time.time()
        if "markets" in CACHE and now-CACHE["markets"][0]<300: rows=CACHE["markets"][1]
        else:
            rows=api("/v2/products"); CACHE["markets"]=(now,rows)
        out=[{"symbol":p["symbol"],"name":p.get("description") or p["symbol"]} for p in rows if isinstance(p,dict) and p.get("symbol") and p.get("trading_status") in (None,"operational","trading")]
        return jsonify(ok=True,markets=sorted(out,key=lambda x:x["symbol"]))
    except Exception as e: app.logger.exception("markets"); return jsonify(ok=False,error=str(e)),502

@app.get("/api/history")
def history():
    try: return jsonify(ok=True,candles=candles(request.args.get("symbol","BTCUSD"),request.args.get("timeframe","5m"),request.args.get("limit",300)))
    except Exception as e: app.logger.exception("history"); return jsonify(ok=False,error=str(e)),502

@app.get("/api/analysis")
def analysis():
    try:
        sym=request.args.get("symbol","BTCUSD").upper(); tf=request.args.get("timeframe","5m")
        a=analyse(candles(sym,tf,300)); a.update({"symbol":sym,"timeframe":tf,"updated":datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S UTC")})
        return jsonify(ok=True,analysis=a)
    except Exception as e: app.logger.exception("analysis"); return jsonify(ok=False,error=str(e)),502

@app.get("/")
def home(): return Response(PAGE,mimetype="text/html")

PAGE = r'''<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>AI Crypto Futures Terminal</title><script src="https://unpkg.com/lightweight-charts@4.2.0/dist/lightweight-charts.standalone.production.js"></script>
<style>
:root{--bg:#07111f;--p:#101e30;--p2:#0b1727;--line:#263b55;--muted:#91a8c3;--txt:#e8f0fb;--green:#16c784;--red:#ea5365;--blue:#2785df}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--txt);font:13px Inter,system-ui,Arial}button,input,select{font:inherit}button{cursor:pointer;background:#1a3049;color:white;border:1px solid #36516f;border-radius:6px;padding:8px}button:hover,.active{background:#145c9c!important}input,select{background:var(--p2);color:white;border:1px solid #334b67;border-radius:6px;padding:8px;min-width:0}.top{display:flex;gap:9px;align-items:center;flex-wrap:wrap;padding:12px;background:#0b1727;border-bottom:1px solid var(--line)}.brand{font-size:17px;font-weight:800;margin-right:auto}.badge{color:#8ccaff;border:1px solid #315272;padding:5px 9px;border-radius:20px}.layout{display:grid;grid-template-columns:minmax(0,1fr) 330px;gap:10px;padding:10px}.panel,.metric{background:var(--p);border:1px solid var(--line);border-radius:9px;padding:11px;margin-bottom:10px}.metrics{display:grid;grid-template-columns:repeat(4,1fr);gap:7px;margin-bottom:10px}.metric small,.hint{color:var(--muted)}.metric strong{display:block;font-size:18px;margin-top:4px}.chartbox{height:500px;position:relative;background:#0b1625;border:1px solid var(--line)}#chart{position:absolute;inset:0}#draw{position:absolute;inset:0;width:100%;height:100%;pointer-events:none}.tools{display:flex;gap:5px;flex-wrap:wrap;margin:8px 0}.tools button{font-size:11px;padding:6px}.row{display:flex;justify-content:space-between;gap:8px;align-items:center}h3{font-size:14px;margin:0 0 10px}.fields{display:grid;grid-template-columns:1fr 1fr;gap:8px}.field{display:flex;flex-direction:column;gap:4px;color:var(--muted);font-size:11px}.field input,.field select{width:100%}.result{background:var(--p2);border:1px solid var(--line);border-radius:7px;padding:9px;line-height:1.8;margin:8px 0}.green{color:var(--green)}.red{color:var(--red)}.gold{color:#f0b84b}.hint{font-size:11px;line-height:1.5}.chat{height:175px;overflow:auto;background:var(--p2);padding:8px;border-radius:7px}.msg{padding:7px;margin:5px 0;background:#172b42;border-radius:6px}.msg.user{background:#123c60}.tablewrap{overflow:auto}table{border-collapse:collapse;width:100%;font-size:11px}td,th{text-align:left;padding:7px;border-bottom:1px solid var(--line)}th{color:var(--muted)}@media(max-width:1000px){.layout{grid-template-columns:1fr}.side{display:grid;grid-template-columns:1fr 1fr;gap:8px}}@media(max-width:650px){.side{display:block}.metrics{grid-template-columns:1fr 1fr}.chartbox{height:380px}.layout{padding:6px}}
</style></head><body>
<header class="top"><div class="brand">⚡ AI CRYPTO PRO FUTURES</div><span class="badge">DELTA INDIA</span><span id="conn" class="hint">Connecting…</span><select id="symbol"><option>BTCUSD</option></select><select id="tf"><option>1m</option><option>3m</option><option selected>5m</option><option>15m</option><option>30m</option><option>1h</option><option>2h</option><option>4h</option><option>6h</option><option>12h</option><option>1d</option><option>1w</option></select><button id="reload">Reload</button></header>
<div class="layout"><main>
<div class="metrics"><div class="metric"><small>Price</small><strong id="price">—</strong></div><div class="metric"><small>EMA20</small><strong id="ema20">—</strong></div><div class="metric"><small>EMA50</small><strong id="ema50">—</strong></div><div class="metric"><small>RSI14</small><strong id="rsi">—</strong></div></div>
<section class="panel"><div class="row"><h3>TradingView-style Chart Tools</h3><span class="hint">Drawings saved in browser</span></div><div class="tools" id="tools">
<button data-tool="crosshair" class="active">Cursor</button><button data-tool="trend">Trendline</button><button data-tool="horizontal">Horizontal</button><button data-tool="ray">Ray</button><button data-tool="vertical">Vertical</button><button data-tool="rectangle">Rectangle</button><button data-tool="fib">Fibonacci</button><button data-tool="long">Long Position</button><button data-tool="short">Short Position</button><button data-tool="text">Text</button><button data-tool="erase">Eraser</button><button id="undo">Undo</button><button id="clear">Clear</button><button id="fit">Fit</button><button id="toggleInd">Indicators On/Off</button></div><div class="chartbox" id="chartbox"><div id="chart"></div><canvas id="draw"></canvas></div><p class="hint">Choose a drawing tool then click once or twice on chart. Long/Short are visual planning drawings, not orders.</p></section>
<section class="panel"><div class="row"><h3>Signal & Multi-timeframe</h3><button id="refreshAnalysis">Refresh</button></div><div class="metrics"><div class="metric"><small>Signal</small><strong id="signal">—</strong></div><div class="metric"><small>Agreement</small><strong id="agree">—</strong></div><div class="metric"><small>MACD</small><strong id="macd">—</strong></div><div class="metric"><small>Bollinger</small><strong id="bb" style="font-size:12px">—</strong></div></div><div id="reasons" class="result">Loading…</div><button id="mtfBtn">Check 5m / 15m / 1h / 4h</button><div id="mtf" class="result">Not checked</div></section>
<section class="panel"><h3>Paper Positions & Journal</h3><div class="metrics"><div class="metric"><small>Balance</small><strong id="balance">₹100,000</strong></div><div class="metric"><small>Open</small><strong id="openCount">0</strong></div><div class="metric"><small>Net P&L</small><strong id="pnl">₹0</strong></div><div class="metric"><small>Win rate</small><strong id="win">—</strong></div></div><div class="tablewrap"><table><thead><tr><th>Side</th><th>Entry</th><th>Qty</th><th>SL</th><th>TP</th><th>Action</th></tr></thead><tbody id="positions"></tbody></table><table><thead><tr><th>Side</th><th>Entry</th><th>Exit</th><th>P&L</th><th>Closed</th></tr></thead><tbody id="journal"></tbody></table></div><button id="csv">Export CSV</button></section>
</main><aside class="side">
<section class="panel"><h3>AI Market Assistant</h3><div id="ai" class="result">Rule-based assistant loading…</div><div class="tools"><button class="quick" data-q="Analyze chart">Analyze Chart</button><button class="quick" data-q="Explain signal">Explain Signal</button><button class="quick" data-q="Risk review">Risk Review</button><button class="quick" data-q="Why no trade?">Why No Trade?</button></div><div id="chat" class="chat"><div class="msg">Ask about the current signal, indicators or risk.</div></div><div class="row"><input id="question" placeholder="Ask assistant…" style="flex:1;width:60%"><button id="ask">Ask</button></div><p class="hint">This is a transparent rule-based assistant, not a generative LLM. A private server-side AI API is required for free-form AI chat.</p></section>
<section class="panel"><h3>Futures Risk Calculator</h3><div class="fields">
<label class="field">Side<select id="side"><option>LONG</option><option>SHORT</option></select></label><label class="field">Leverage<input id="lev" type="number" value="5" min="1" max="125"></label>
<label class="field">Capital ₹<input id="capital" type="number" value="100000"></label><label class="field">Risk %<input id="risk" type="number" value="1" step=".1"></label>
<label class="field">Entry<input id="entry" type="number" value="58905"></label><label class="field">Stop Loss<input id="sl" type="number" value="58750"></label>
<label class="field">Target<input id="tp" type="number" value="59215"></label><label class="field">Fee per side %<input id="fee" type="number" value=".05" step=".01"></label></div><div id="calc" class="result">Enter values</div><button id="paper" style="width:100%">Add Paper Trade</button><p class="hint">Liquidation estimate is simplified and not exchange-accurate. Validate contract specs before live use.</p></section>
<section class="panel"><h3>Price Alerts</h3><div class="fields"><label class="field">Condition<select id="direction"><option value="above">Above</option><option value="below">Below</option></select></label><label class="field">Price<input id="alertPrice" type="number"></label></div><button id="addAlert">Add alert</button><div id="alerts"></div></section>
<section class="panel"><h3>Market Intelligence</h3><div class="result">Funding Rate: <b>Not connected</b><br>Open Interest: <b>Not connected</b><br>Long/Short Ratio: <b>Not connected</b><br>Liquidations: <b>Not connected</b></div><p class="hint">No market metrics are invented. These require supported data endpoints.</p></section>
</aside></div><p class="hint" style="text-align:center;padding:10px">Paper trading only. No exchange orders are sent. Technical analysis is not financial advice.</p>
<script>
const $=id=>document.getElementById(id),fmt=n=>Number(n).toLocaleString(undefined,{maximumFractionDigits:2});
let chart,cs,e20s,e50s,bu,bl,vs,data=[],analysis=null,tool="crosshair",first=null,drawings=JSON.parse(localStorage.getItem("drawings")||"[]"),showInd=true;
let paper=JSON.parse(localStorage.getItem("paper")||'{"balance":100000,"open":[],"closed":[]}'),alerts=JSON.parse(localStorage.getItem("alerts")||"[]");
function init(){chart=LightweightCharts.createChart($("chart"),{width:$("chartbox").clientWidth,height:$("chartbox").clientHeight,layout:{background:{color:"#0b1625"},textColor:"#9db0c8"},grid:{vertLines:{color:"#1d3046"},horzLines:{color:"#1d3046"}},timeScale:{timeVisible:true},rightPriceScale:{borderColor:"#30445d"}});cs=chart.addCandlestickSeries({upColor:"#16c784",downColor:"#ea5365",borderUpColor:"#16c784",borderDownColor:"#ea5365",wickUpColor:"#16c784",wickDownColor:"#ea5365"});e20s=chart.addLineSeries({color:"#f0b84b",lineWidth:2});e50s=chart.addLineSeries({color:"#4b9cff",lineWidth:2});bu=chart.addLineSeries({color:"#9876d8",lineStyle:2});bl=chart.addLineSeries({color:"#9876d8",lineStyle:2});vs=chart.addHistogramSeries({priceScaleId:"vol"});chart.priceScale("vol").applyOptions({scaleMargins:{top:.85,bottom:0},visible:false});new ResizeObserver(()=>{chart.applyOptions({width:$("chartbox").clientWidth,height:$("chartbox").clientHeight});sizeCanvas();paint()}).observe($("chartbox"));chart.timeScale().subscribeVisibleTimeRangeChange(paint)}
function ema(a,p){let k=2/(p+1),v=a[0];return a.map((x,i)=>{v=i?x*k+v*(1-k):x;return v})}
function indicators(){if(!data.length)return;let c=data.map(x=>x.close),a=ema(c,20),b=ema(c,50),u=[],l=[];c.forEach((v,i)=>{let z=c.slice(Math.max(0,i-19),i+1),m=z.reduce((s,x)=>s+x,0)/z.length,sd=Math.sqrt(z.reduce((s,x)=>s+(x-m)**2,0)/z.length);u.push(m+2*sd);l.push(m-2*sd)});e20s.setData(showInd?data.map((x,i)=>({time:x.time,value:a[i]})):[]);e50s.setData(showInd?data.map((x,i)=>({time:x.time,value:b[i]})):[]);bu.setData(showInd?data.map((x,i)=>({time:x.time,value:u[i]})):[]);bl.setData(showInd?data.map((x,i)=>({time:x.time,value:l[i]})):[]);vs.setData(showInd?data.map(x=>({time:x.time,value:x.volume||0,color:x.close>=x.open?"#164e43":"#542d3a"})):[])}
async function markets(){try{let j=await(await fetch("/api/markets")).json();if(j.ok){let old=$("symbol").value;$("symbol").innerHTML=j.markets.map(x=>`<option>${x.symbol}</option>`).join("");if(j.markets.some(x=>x.symbol===old))$("symbol").value=old}}catch(e){}}
async function load(fit=true){$("conn").textContent="Loading…";try{let j=await(await fetch(`/api/history?symbol=${$("symbol").value}&timeframe=${$("tf").value}&limit=300`)).json();if(!j.ok)throw Error(j.error);data=j.candles;cs.setData(data.map(x=>({time:x.time,open:x.open,high:x.high,low:x.low,close:x.close})));indicators();if(fit)chart.timeScale().fitContent();$("conn").textContent="● Connected";$("conn").className="green";$("price").textContent=fmt(data.at(-1).close);await getAnalysis();paint();checkAlerts()}catch(e){$("conn").textContent="Data error: "+e.message}}
async function poll(){try{let j=await(await fetch(`/api/history?symbol=${$("symbol").value}&timeframe=${$("tf").value}&limit=60`)).json();if(!j.ok)return;let x=j.candles.at(-1),old=data.at(-1);if(!old||x.time!==old.time||x.close!==old.close){if(old&&x.time===old.time)data[data.length-1]=x;else if(!old||x.time>old.time){data.push(x);if(data.length>500)data.shift()}cs.update({time:x.time,open:x.open,high:x.high,low:x.low,close:x.close});indicators();$("price").textContent=fmt(x.close);paint();checkAlerts()}$("conn").textContent="● Live polling"}catch(e){$("conn").textContent="Reconnecting…"}}
async function getAnalysis(){try{let j=await(await fetch(`/api/analysis?symbol=${$("symbol").value}&timeframe=${$("tf").value}`)).json();if(!j.ok)throw Error(j.error);analysis=j.analysis;$("ema20").textContent=fmt(analysis.ema20);$("ema50").textContent=fmt(analysis.ema50);$("rsi").textContent=analysis.rsi.toFixed(1);$("signal").textContent=analysis.signal;$("signal").className=analysis.signal==="BUY"?"green":analysis.signal==="SELL"?"red":"gold";$("agree").textContent=analysis.agreement+"%";$("macd").textContent=analysis.macd.toFixed(3);$("bb").textContent=fmt(analysis.bbUpper)+" / "+fmt(analysis.bbLower);$("reasons").innerHTML=analysis.reasons.join("<br>")+"<br><small>"+analysis.updated+"</small>";$("ai").textContent=`${analysis.symbol} ${analysis.timeframe}: ${analysis.signal}. ${analysis.reasons.join("; ")}. Agreement ${analysis.agreement}%. Rule-based, not a prediction.`}catch(e){$("reasons").textContent=e.message}}
async function mtf(){let a=[];for(let tf of ["5m","15m","1h","4h"]){try{let j=await(await fetch(`/api/analysis?symbol=${$("symbol").value}&timeframe=${tf}`)).json();a.push(tf+": "+(j.ok?j.analysis.signal:"unavailable"))}catch(e){a.push(tf+": unavailable")}}$("mtf").innerHTML=a.join("<br>")}
function sizeCanvas(){let c=$("draw"),r=$("chartbox").getBoundingClientRect();c.width=r.width*devicePixelRatio;c.height=r.height*devicePixelRatio;c.style.width=r.width+"px";c.style.height=r.height+"px";c.getContext("2d").setTransform(devicePixelRatio,0,0,devicePixelRatio,0,0)}
function coords(p){return{x:chart.timeScale().timeToCoordinate(p.time),y:cs.priceToCoordinate(p.price)}}
function paint(){if(!chart)return;let c=$("draw"),ctx=c.getContext("2d"),w=$("chartbox").clientWidth,h=$("chartbox").clientHeight;ctx.clearRect(0,0,w,h);ctx.lineWidth=1.5;ctx.font="12px Arial";drawings.forEach(d=>{let a=coords(d.a),b=d.b?coords(d.b):a;if(a.x==null||a.y==null)return;ctx.strokeStyle=d.color||"#f0bd58";ctx.fillStyle=(d.color||"#f0bd58")+"22";ctx.beginPath();if(d.type==="horizontal"){ctx.moveTo(0,a.y);ctx.lineTo(w,a.y)}else if(d.type==="vertical"){ctx.moveTo(a.x,0);ctx.lineTo(a.x,h)}else if(["trend","ray"].includes(d.type)){ctx.moveTo(a.x,a.y);ctx.lineTo(d.type==="ray"?w:b.x,b.y)}else if(["rectangle","long","short"].includes(d.type)){ctx.rect(a.x,a.y,b.x-a.x,b.y-a.y);ctx.fill();ctx.stroke();ctx.fillText(d.type.toUpperCase(),Math.min(a.x,b.x)+4,Math.min(a.y,b.y)+14)}else if(d.type==="fib"){ctx.moveTo(a.x,a.y);ctx.lineTo(b.x,b.y);ctx.stroke();[0,.236,.382,.5,.618,.786,1].forEach(k=>{let y=a.y+(b.y-a.y)*k;ctx.beginPath();ctx.moveTo(Math.min(a.x,b.x),y);ctx.lineTo(Math.max(a.x,b.x)+90,y);ctx.stroke();ctx.fillText((k*100).toFixed(1)+"%",Math.max(a.x,b.x)+3,y-3)})}else if(d.type==="text")ctx.fillText(d.text||"Note",a.x,a.y);ctx.stroke()})}
function point(e){let r=$("draw").getBoundingClientRect(),x=e.clientX-r.left,y=e.clientY-r.top,t=chart.timeScale().coordinateToTime(x),p=cs.coordinateToPrice(y);if(!t||p==null)return null;return{time:typeof t==="number"?t:t.timestamp,price:p}}
function setTool(t){tool=t;first=null;document.querySelectorAll("[data-tool]").forEach(b=>b.classList.toggle("active",b.dataset.tool===t));$("draw").style.pointerEvents=t==="crosshair"?"none":"auto"}
$("tools").onclick=e=>{let b=e.target.closest("[data-tool]");if(b){tool=b.dataset.tool;first=null;$("draw").style.pointerEvents=tool==="crosshair"?"none":"auto";document.querySelectorAll("[data-tool]").forEach(x=>x.classList.toggle("active",x===b));}};
$("draw").onclick=e=>{let p=point(e);if(!p)return;if(tool==="erase"){drawings.pop()}else if(["horizontal","vertical"].includes(tool)){drawings.push({type:tool,a:p})}else if(tool==="text"){let t=prompt("Chart note");if(t)drawings.push({type:"text",a:p,text:t})}else if(!first){first=p;return}else{drawings.push({type:tool,a:first,b:p});first=null}localStorage.setItem("drawings",JSON.stringify(drawings));paint()};
$("undo").onclick=()=>{drawings.pop();localStorage.setItem("drawings",JSON.stringify(drawings));paint()};$("clear").onclick=()=>{if(confirm("Clear all chart drawings?")){drawings=[];localStorage.setItem("drawings","[]");paint()}};$("fit").onclick=()=>chart.timeScale().fitContent();$("toggleInd").onclick=()=>{showInd=!showInd;indicators()};
function calc(){let side=$("side").value,en=+$("entry").value,sl=+$("sl").value,tp=+$("tp").value,cap=+$("capital").value,risk=+$("risk").value,lev=Math.max(1,+$("lev").value),fee=+$("fee").value/100,ok=en>0&&sl>0&&tp>0&&cap>0&&risk>0&&((side==="LONG"&&sl<en&&tp>en)||(side==="SHORT"&&sl>en&&tp<en));if(!ok){$("calc").textContent="Check values: LONG SL<entry<TP; SHORT TP<entry<SL.";return null}let cash=cap*risk/100,qty=cash/Math.abs(en-sl),notional=qty*en,margin=notional/lev,rr=Math.abs(tp-en)/Math.abs(en-sl),fees=notional*fee*2,liq=side==="LONG"?en*(1-1/lev):en*(1+1/lev);$("calc").innerHTML=`Risk ₹${fmt(cash)}<br>Quantity ${qty.toFixed(6)}<br>Notional ₹${fmt(notional)}<br>Estimated margin ₹${fmt(margin)}<br>Risk/reward 1:${rr.toFixed(2)}<br>Estimated fees ₹${fmt(fees)}<br>Simplified liquidation estimate ${fmt(liq)}`;return{side,entry:en,sl,tp,qty,riskCash:cash,lev}}
["side","entry","sl","tp","capital","risk","lev","fee"].forEach(id=>$(id).addEventListener("input",calc));
$("paper").onclick=()=>{let c=calc();if(!c)return;paper.open.push({...c,id:Date.now()});savePaper();renderPaper()};
function savePaper(){localStorage.setItem("paper",JSON.stringify(paper))}
function renderPaper(){let pnl=paper.closed.reduce((s,x)=>s+x.pnl,0),wins=paper.closed.filter(x=>x.pnl>0).length;$("balance").textContent="₹"+fmt(paper.balance);$("openCount").textContent=paper.open.length;$("pnl").textContent="₹"+fmt(pnl);$("win").textContent=paper.closed.length?(wins/paper.closed.length*100).toFixed(1)+"%":"—";$("positions").innerHTML=paper.open.map(t=>`<tr><td>${t.side}</td><td>${fmt(t.entry)}</td><td>${t.qty.toFixed(5)}</td><td>${fmt(t.sl)}</td><td>${fmt(t.tp)}</td><td><button onclick="closeTrade(${t.id})">Close</button></td></tr>`).join("");$("journal").innerHTML=paper.closed.slice().reverse().map(t=>`<tr><td>${t.side}</td><td>${fmt(t.entry)}</td><td>${fmt(t.exit)}</td><td>${fmt(t.pnl)}</td><td>${new Date(t.closed).toLocaleString()}</td></tr>`).join("")}
window.closeTrade=id=>{let t=paper.open.find(x=>x.id===id),ex=Number(prompt("Paper exit price"));if(!t||!ex)return;let gross=(t.side==="LONG"?ex-t.entry:t.entry-ex)*t.qty,fees=(t.entry+ex)*t.qty*(+$("fee").value/100);t.exit=ex;t.pnl=gross-fees;t.closed=Date.now();paper.balance+=t.pnl;paper.closed.push(t);paper.open=paper.open.filter(x=>x.id!==id);savePaper();renderPaper()};
$("csv").onclick=()=>{let rows=[["Side","Entry","Exit","Qty","Pnl"],...paper.closed.map(t=>[t.side,t.entry,t.exit,t.qty,t.pnl])],a=document.createElement("a");a.href=URL.createObjectURL(new Blob([rows.map(x=>x.join(",")).join("\n")],{type:"text/csv"}));a.download="trade-journal.csv";a.click()};
function renderAlerts(){$("alerts").innerHTML=alerts.map((a,i)=>`<div class="result">${a.dir} ${fmt(a.price)} — ${a.hit?"Triggered":"Waiting"} <button onclick="delAlert(${i})">×</button></div>`).join("")}
window.delAlert=i=>{alerts.splice(i,1);localStorage.setItem("alerts",JSON.stringify(alerts));renderAlerts()};
$("addAlert").onclick=()=>{let p=+$("alertPrice").value;if(!p)return;alerts.push({dir:$("direction").value,price:p,hit:false});localStorage.setItem("alerts",JSON.stringify(alerts));renderAlerts()};
function checkAlerts(){let x=data.at(-1);if(!x)return;alerts.forEach(a=>{if(!a.hit&&((a.dir==="above"&&x.close>=a.price)||(a.dir==="below"&&x.close<=a.price))){a.hit=true;let msg=`${$("symbol").value} alert ${a.dir} ${a.price}`;if("Notification"in window&&Notification.permission==="granted")new Notification("Price alert",{body:msg});else alert(msg)}});localStorage.setItem("alerts",JSON.stringify(alerts));renderAlerts()}
function reply(q){if(!analysis)return"Analysis loading.";let s=analysis.signal,t=analysis.reasons.join(". ");if(q.toLowerCase().includes("risk")){let c=calc();return t+". "+(c?`Current setup risks around ₹${fmt(c.riskCash)} with ${c.lev}x leverage.`:"Enter valid calculator values.")}if(q.toLowerCase().includes("no trade"))return s==="WAIT"?"Indicators are mixed. Wait for confirmation and check higher timeframes.":`Signal is ${s}, but still confirm higher timeframes, volatility, fees and stop distance.`;return `${s} signal. ${t}. Agreement ${analysis.agreement}%. Rule-based indicator explanation, not a guaranteed prediction.`}
function ask(q){if(!q.trim())return;let box=$("chat");box.innerHTML+=`<div class="msg user">${q.replace(/[<>]/g,"")}</div><div class="msg">${reply(q)}</div>`;box.scrollTop=box.scrollHeight}
$("ask").onclick=()=>{ask($("question").value);$("question").value=""};$("question").onkeydown=e=>{if(e.key==="Enter")$("ask").click()};document.querySelectorAll(".quick").forEach(b=>b.onclick=()=>ask(b.dataset.q));
$("reload").onclick=()=>load();$("symbol").onchange=()=>load();$("tf").onchange=()=>load();$("refreshAnalysis").onclick=()=>{getAnalysis();mtf()};$("mtfBtn").onclick=mtf;
init();markets().then(load);renderPaper();renderAlerts();calc();setInterval(poll,4000);setInterval(getAnalysis,30000);
</script></body></html>'''

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT",5000)), debug=False)
