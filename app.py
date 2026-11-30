import os, time
from datetime import datetime
import pandas as pd
import requests
from flask import Flask, jsonify, request, render_template_string

app=Flask(__name__)
BASE="https://api.india.delta.exchange"
CACHE={}
TF={"1m":60,"3m":180,"5m":300,"15m":900,"30m":1800,"1h":3600,"2h":7200,"4h":14400,"6h":21600,"12h":43200,"1d":86400,"1w":604800}

def api(path,params=None):
    r=requests.get(BASE+path,params=params,headers={"Accept":"application/json"},timeout=20); r.raise_for_status()
    j=r.json()
    if not j.get("success"): raise RuntimeError(j.get("error","Delta API error"))
    return j.get("result")

def cached(k,fn,ttl=120):
    now=time.time()
    if k in CACHE and now-CACHE[k][0]<ttl:return CACHE[k][1]
    v=fn();CACHE[k]=(now,v);return v

def history_data(symbol,tf):
    if tf not in TF:raise ValueError("Invalid timeframe")
    end=int(time.time());start=end-TF[tf]*300
    rows=api("/v2/history/candles",{"resolution":tf,"symbol":symbol,"start":start,"end":end})
    df=pd.DataFrame(rows or [])
    if df.empty:raise RuntimeError("No candle data")
    df=df.sort_values("time").drop_duplicates("time")
    for col in ("open","high","low","close"):df[col]=pd.to_numeric(df[col],errors="coerce")
    return df.dropna(subset=["close"]).to_dict("records")

def analysis_data(symbol,tf):
    df=pd.DataFrame(history_data(symbol,tf));c=df.close
    e20=c.ewm(span=20,adjust=False).mean();e50=c.ewm(span=50,adjust=False).mean()
    d=c.diff();g=d.clip(lower=0).ewm(alpha=1/14,adjust=False).mean();l=(-d.clip(upper=0)).ewm(alpha=1/14,adjust=False).mean()
    rsi=(100-100/(1+g/l.replace(0,float("nan")))).fillna(50)
    m=c.ewm(span=12,adjust=False).mean()-c.ewm(span=26,adjust=False).mean();s=m.ewm(span=9,adjust=False).mean()
    x,y,z=float(e20.iloc[-1]),float(e50.iloc[-1]),float(rsi.iloc[-1]);mv,sv=float(m.iloc[-1]),float(s.iloc[-1])
    votes=sum([x>y,z>50,mv>sv]);sig="BUY" if x>y and z>50 and mv>sv else "SELL" if x<y and z<50 and mv<sv else "WAIT"
    return {"symbol":symbol,"timeframe":tf,"signal":sig,"agreement":round(max(votes,3-votes)/3*100),"price":float(c.iloc[-1]),"ema20":x,"ema50":y,"rsi":z,"macd":mv,"macdSignal":sv,"reasons":[("EMA bullish" if x>y else "EMA bearish" if x<y else "EMA neutral"),f"RSI {z:.1f}",("MACD bullish" if mv>sv else "MACD bearish")],"updated":datetime.now().strftime("%d-%m-%Y %H:%M:%S")}

PAGE=r'''<!DOCTYPE html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Futures Pro Terminal</title>
<script src="https://unpkg.com/lightweight-charts@4.2.0/dist/lightweight-charts.standalone.production.js"></script>
<style>
*{box-sizing:border-box}body{margin:0;background:#08111f;color:#e8eef8;font:14px system-ui}main{max-width:1400px;margin:auto;padding:14px}header,.toolbar{display:flex;gap:10px;align-items:center;justify-content:space-between;flex-wrap:wrap}h1{font-size:22px;margin:4px 0}h2{font-size:16px;margin:0 0 12px}.muted,small{color:#9db1c9}.panel,.metric{background:#111e30;border:1px solid #293e58;border-radius:11px;padding:14px;margin:10px 0}.cards{display:grid;grid-template-columns:repeat(4,1fr);gap:10px}.metric strong{display:block;font-size:20px;margin-top:6px}.layout{display:grid;grid-template-columns:1.4fr 1fr;gap:10px}.fields{display:grid;grid-template-columns:repeat(2,1fr);gap:9px}label{font-size:12px;color:#aebfd3}input,select{display:block;width:100%;padding:9px;margin-top:5px;background:#091729;border:1px solid #304861;color:#fff;border-radius:7px}button{background:#1676c5;border:0;border-radius:7px;color:white;padding:9px 12px;margin:5px 4px 0 0;cursor:pointer}.secondary{background:#344b66}.danger{background:#803347}.box{background:#091729;border:1px solid #2a4058;border-radius:8px;padding:10px;margin:10px 0;line-height:1.8}.smallgrid{display:grid;grid-template-columns:repeat(4,1fr);gap:7px}.smallgrid div{background:#091729;padding:9px;border-radius:7px}.trade,.alert{background:#091729;border:1px solid #2a4058;border-radius:8px;padding:8px;margin:7px 0}.positive{color:#48d5a1}.negative{color:#ff7285}table{border-collapse:collapse;width:100%;min-width:650px}td,th{text-align:left;border-bottom:1px solid #2a4058;padding:8px;font-size:12px}#chart{height:410px}footer{font-size:11px;color:#93a6be;padding:10px}@media(max-width:850px){.layout{grid-template-columns:1fr}.cards,.smallgrid{grid-template-columns:repeat(2,1fr)}}@media(max-width:520px){main{padding:8px}.fields{grid-template-columns:1fr}#chart{height:320px}}
</style></head><body><main>
<header><div><h1>Crypto Futures Pro Terminal</h1><small>Delta public market data · rule-based analysis · paper trading</small></div><span class="box" id="conn">Connecting…</span></header>
<div class="panel toolbar"><label>Market<select id="market"><option>BTCUSD</option></select></label><label>Timeframe<select id="tf"><option>1m</option><option>3m</option><option selected>5m</option><option>15m</option><option>30m</option><option>1h</option><option>2h</option><option>4h</option><option>6h</option><option>12h</option><option>1d</option><option>1w</option></select></label><button id="reload">Reload data</button><span class="muted">Review only / no real orders</span></div>
<div class="cards"><div class="metric"><small>EMA20</small><strong id="ema20">—</strong></div><div class="metric"><small>EMA50</small><strong id="ema50">—</strong></div><div class="metric"><small>RSI14</small><strong id="rsi">—</strong></div><div class="metric"><small>MACD</small><strong id="macd">—</strong></div></div>
<div class="layout"><section class="panel"><h2>Candles + EMA overlays</h2><div id="chart"></div></section><section class="panel"><h2>Technical analysis</h2><div class="box"><b id="signal" style="font-size:26px">—</b><div id="agree">Indicator agreement —</div><ul id="reasons"></ul><small id="stamp"></small></div><h2>Multi-timeframe confirmation</h2><div id="mtf" class="box">Loading…</div><h2>Market data extensions</h2><div class="smallgrid"><div><small>Funding Rate</small><b>API needed</b></div><div><small>Open Interest</small><b>API needed</b></div><div><small>Long/Short</small><b>API needed</b></div><div><small>Liquidations</small><b>API needed</b></div></div><small>These data fields need a compatible provider endpoint; not fabricated here.</small></section></div>
<div class="layout"><section class="panel"><h2>Risk calculator & position size</h2><div class="fields"><label>Account balance<input id="balance" value="100000" type="number"></label><label>Risk %<input id="riskPct" value="1" type="number" step=".1"></label><label>Side<select id="side"><option>LONG</option><option>SHORT</option></select></label><label>Entry<input id="entry" type="number"></label><label>Stop Loss<input id="stop" type="number"></label><label>Target<input id="target" type="number"></label><label>Leverage<input id="lev" type="number" value="5"></label><label>Fee % per side<input id="fee" type="number" value="0.05" step=".01"></label></div><div id="riskout" class="box">Set entry/SL/target to calculate.</div><button id="paper">Create paper trade</button><small>Position quantity is based on allowed risk / SL distance. Liquidation estimate is simplified, not exchange-specific.</small></section>
<section class="panel"><h2>Paper trading + alerts</h2><h3>Open paper trades</h3><div id="open"></div><div class="fields"><label>Trade<select id="tradeid"></select></label><label>Exit price<input id="exit" type="number"></label></div><button id="close">Close paper trade</button><h3>Price alert</h3><div class="fields"><label>Symbol<input id="alertSymbol" value="BTCUSD"></label><label>Condition<select id="condition"><option value="above">Price above</option><option value="below">Price below</option></select></label><label>Level<input id="level" type="number"></label></div><button id="addAlert">Create alert</button><div id="alerts"></div></section></div>
<section class="panel"><h2>Journal & performance</h2><div class="smallgrid"><div><small>Closed trades</small><strong id="count">0</strong></div><div><small>Win rate</small><strong id="win">—</strong></div><div><small>Net P&amp;L</small><strong id="pnl">0</strong></div><div><small>Profit factor</small><strong id="pf">—</strong></div></div><div id="journal" style="overflow:auto;margin-top:10px"></div><button id="csv" class="secondary">Export CSV</button><button id="reset" class="danger">Reset local demo</button></section>
<footer>Demo features only. No exchange order execution. Funding/OI/liquidation feeds are not connected. Confirm all calculations and exchange contract rules before live trading; technical indicators are not predictions.</footer></main>
<script>
const $=id=>document.getElementById(id),KEY="futures_terminal_paper_v3";let state=JSON.parse(localStorage.getItem(KEY)||'{"open":[],"closed":[],"alerts":[]}'),chart,cs,e20s,e50s,price=0;
const f=x=>Number(x).toLocaleString(undefined,{maximumFractionDigits:2});
function save(){localStorage.setItem(KEY,JSON.stringify(state));render();}
async function get(url){let r=await fetch(url),j=await r.json();if(!r.ok||!j.ok)throw Error(j.error||"API error");return j;}
function makeChart(){let el=$("chart");chart=LightweightCharts.createChart(el,{width:el.clientWidth,height:el.clientHeight,layout:{background:{color:"#111e30"},textColor:"#d8e5f4"},grid:{vertLines:{color:"#22354b"},horzLines:{color:"#22354b"}},timeScale:{timeVisible:true}});cs=chart.addCandlestickSeries({upColor:"#22c99a",downColor:"#ff6078",borderUpColor:"#22c99a",borderDownColor:"#ff6078",wickUpColor:"#22c99a",wickDownColor:"#ff6078"});e20s=chart.addLineSeries({color:"#ffbd55",lineWidth:2});e50s=chart.addLineSeries({color:"#55a8ff",lineWidth:2});window.addEventListener("resize",()=>chart.applyOptions({width:el.clientWidth,height:el.clientHeight}));}
function calcIndicators(c){let cl=c.map(x=>x.close),a=2/21,b=2/51,E=[],F=[];cl.forEach((v,i)=>{E.push(i?E[i-1]+a*(v-E[i-1]):v);F.push(i?F[i-1]+b*(v-F[i-1]):v)});let g=0,l=0,R=[];cl.forEach((v,i)=>{let d=i?v-cl[i-1]:0;g=(g*13+Math.max(d,0))/14;l=(l*13+Math.max(-d,0))/14;R.push(100-100/(1+(l?g/l:99)))});return {E,F,R};}
async function refresh(){let sym=$("market").value||"BTCUSD",tf=$("tf").value;try{let [h,a]=await Promise.all([get(`/api/history?symbol=${sym}&timeframe=${tf}`),get(`/api/analysis?symbol=${sym}&timeframe=${tf}`)]);let candles=h.candles,ind=calcIndicators(candles),an=a.analysis;cs.setData(candles);e20s.setData(candles.map((c,i)=>({time:c.time,value:ind.E[i]})));e50s.setData(candles.map((c,i)=>({time:c.time,value:ind.F[i]})));chart.timeScale().fitContent();price=an.price;$("entry").value=price;if(!$("stop").value)$("stop").value=price*.997;if(!$("target").value)$("target").value=price*1.006;$("ema20").textContent=f(an.ema20);$("ema50").textContent=f(an.ema50);$("rsi").textContent=an.rsi.toFixed(2);$("macd").textContent=an.macd.toFixed(4);$("signal").textContent=an.signal;$("signal").style.color=an.signal==="BUY"?"#43d4a0":an.signal==="SELL"?"#ff6a80":"#ffc65d";$("agree").textContent="Indicator agreement "+an.agreement+"%";$("reasons").innerHTML=an.reasons.map(x=>`<li>${x}</li>`).join("");$("stamp").textContent=an.updated;$("conn").textContent="Delta public data OK";await mtf(sym);}catch(e){$("conn").textContent="Data issue: "+e.message;}}
async function mtf(sym){let T=["5m","15m","1h","4h"],vals=await Promise.all(T.map(t=>get(`/api/analysis?symbol=${sym}&timeframe=${t}`).then(j=>j.analysis).catch(()=>null)));$("mtf").innerHTML=vals.map((v,i)=>`${T[i]}: <b>${v?v.signal:"Unavailable"}</b>${v?" RSI "+v.rsi.toFixed(1):""}`).join("<br>");}
function risk(){let bal=+$("balance").value,r=bal*(+$("riskPct").value)/100,en=+$("entry").value,sl=+$("stop").value,tp=+$("target").value,le=Math.max(1,+$("lev").value||1),fee=(+$("fee").value)/100,s=$("side").value,valid=en>0&&sl>0&&tp>0&&(s==="LONG"?sl<en&&tp>en:sl>en&&tp<en);if(!valid){$("riskout").textContent="Input check: LONG SL<Entry<Target; SHORT Target<Entry<SL.";return null;}let q=r/Math.abs(en-sl),notional=q*en,margin=notional/le,fees=notional*fee*2,rr=Math.abs(tp-en)/Math.abs(en-sl),targetP=q*Math.abs(tp-en)-fees,liq=s==="LONG"?en*(1-1/le):en*(1+1/le);$("riskout").innerHTML=`Risk budget <b>${f(r)}</b><br>Quantity <b>${q.toFixed(6)}</b><br>Notional <b>${f(notional)}</b><br>Est. margin <b>${f(margin)}</b><br>Risk:Reward <b>1:${rr.toFixed(2)}</b><br>Est. round-trip fees <b>${f(fees)}</b><br>Target net (estimated) <b>${f(targetP)}</b><br>Simplified liquidation <b>${f(liq)}</b>`;return {side:s,entry:en,stop:sl,target:tp,qty:q,risk:r,leverage:le,fee};}
function render(){let wins=state.closed.filter(t=>t.pnl>0),loss=state.closed.filter(t=>t.pnl<0),g=wins.reduce((s,t)=>s+t.pnl,0),l=loss.reduce((s,t)=>s-t.pnl,0),net=g-l;$("count").textContent=state.closed.length;$("win").textContent=state.closed.length?(wins.length/state.closed.length*100).toFixed(1)+"%":"—";$("pnl").textContent=f(net);$("pf").textContent=l?(g/l).toFixed(2):g?"∞":"—";$("open").innerHTML=state.open.map(t=>`<div class="trade">${t.symbol} ${t.side} · ${t.qty.toFixed(5)} · Entry ${f(t.entry)} · SL ${f(t.stop)} · TP ${f(t.target)} · ${t.leverage}x</div>`).join("")||"<small>No open paper trades.</small>";$("tradeid").innerHTML=state.open.map(t=>`<option value="${t.id}">${t.symbol} ${t.side} @ ${f(t.entry)}</option>`).join("");$("alerts").innerHTML=state.alerts.map(a=>`<div class="alert">${a.symbol} ${a.condition} ${f(a.level)}: ${a.triggered?"Triggered":"Waiting"}</div>`).join("");$("journal").innerHTML=state.closed.length?`<table><tr><th>Market</th><th>Side</th><th>Entry</th><th>Exit</th><th>Qty</th><th>Net P&amp;L</th><th>Closed</th></tr>${state.closed.slice().reverse().map(t=>`<tr><td>${t.symbol}</td><td>${t.side}</td><td>${f(t.entry)}</td><td>${f(t.exit)}</td><td>${t.qty.toFixed(5)}</td><td class="${t.pnl>=0?"positive":"negative"}">${f(t.pnl)}</td><td>${new Date(t.closed).toLocaleString()}</td></tr>`).join("")}</table>`:"<small>Closed paper trades appear in journal.</small>";}
$("paper").onclick=()=>{let t=risk();if(!t)return;state.open.push({...t,id:Date.now(),symbol:$("market").value,opened:new Date().toISOString()});save();};
$("close").onclick=()=>{let t=state.open.find(x=>x.id==+$("tradeid").value),ex=+$("exit").value;if(!t||!ex)return alert("Select a trade and enter exit price.");let gross=(t.side==="LONG"?ex-t.entry:t.entry-ex)*t.qty,fees=(t.entry+ex)*t.qty*(+$("fee").value)/100;t.exit=ex;t.pnl=gross-fees;t.closed=new Date().toISOString();state.closed.push(t);state.open=state.open.filter(x=>x.id!==t.id);save();};
$("addAlert").onclick=()=>{let lv=+$("level").value;if(!lv)return alert("Enter alert price");state.alerts.push({symbol:$("alertSymbol").value,condition:$("condition").value,level:lv,triggered:false});save();};
function check(){state.alerts.forEach(a=>{if(!a.triggered&&((a.condition==="above"&&price>=a.level)||(a.condition==="below"&&price<=a.level))){a.triggered=true;let msg=`${a.symbol} ${a.condition} ${a.level}`;if("Notification"in window&&Notification.permission==="granted")new Notification("Price alert",{body:msg});else alert(msg);}});save();}
$("csv").onclick=()=>{let rows=[["Symbol","Side","Entry","Exit","Qty","Stop","Target","Net PnL","Opened","Closed"],...state.closed.map(t=>[t.symbol,t.side,t.entry,t.exit,t.qty,t.stop,t.target,t.pnl,t.opened,t.closed])],csv=rows.map(r=>r.map(v=>`"${String(v??"").replaceAll('"','""')}"`).join(",")).join("\n"),blob=new Blob([csv],{type:"text/csv"}),url=URL.createObjectURL(blob),a=document.createElement("a");a.href=url;a.download="paper-journal.csv";a.click();URL.revokeObjectURL(url);};
$("reset").onclick=()=>{if(confirm("Clear saved paper trades and alerts?")){state={open:[],closed:[],alerts:[]};save();}};
$("reload").onclick=refresh;$("market").onchange=refresh;$("tf").onchange=refresh;["balance","riskPct","entry","stop","target","lev","fee","side"].forEach(id=>$(id).addEventListener("input",risk));
makeChart();get("/api/markets").then(j=>{let sel=$("market");sel.innerHTML="";j.markets.forEach(m=>{let o=document.createElement("option");o.value=m.symbol;o.textContent=m.symbol;sel.append(o)});sel.value=j.markets.some(m=>m.symbol==="BTCUSD")?"BTCUSD":j.markets[0]?.symbol;refresh();}).catch(refresh);render();setInterval(()=>{refresh();if(price)check();},30000);
</script></body></html>'''

@app.get("/")
def home(): return render_template_string(PAGE)

@app.get("/api/markets")
def markets():
    try:
        products=cached("products",lambda:api("/v2/products"),300);out=[]
        for p in products or []:
            if not isinstance(p,dict) or not p.get("symbol"):continue
            if p.get("trading_status") not in (None,"operational","trading") and p.get("state") not in (None,"live","active"):continue
            out.append({"symbol":p["symbol"],"name":p.get("description") or p["symbol"]})
        return jsonify(ok=True,markets=sorted(out,key=lambda x:x["symbol"]))
    except Exception as e:
        app.logger.exception("market list");return jsonify(ok=False,error=str(e)),502

@app.get("/api/history")
def history():
    symbol=request.args.get("symbol","BTCUSD").upper();tf=request.args.get("timeframe","5m")
    try:
        candles=[{"time":int(x["time"]),"open":float(x["open"]),"high":float(x["high"]),"low":float(x["low"]),"close":float(x["close"]),"volume":float(x.get("volume",x.get("v",0)) or 0)} for x in history_data(symbol,tf)]
        return jsonify(ok=True,symbol=symbol,timeframe=tf,candles=candles)
    except Exception as e:
        app.logger.exception("history");return jsonify(ok=False,error=str(e)),502

@app.get("/api/analysis")
def analysis():
    try:return jsonify(ok=True,analysis=analysis_data(request.args.get("symbol","BTCUSD").upper(),request.args.get("timeframe","5m")))
    except Exception as e:
        app.logger.exception("analysis");return jsonify(ok=False,error=str(e)),502

if __name__=="__main__":app.run(host="0.0.0.0",port=int(os.environ.get("PORT",5000)),debug=False)
