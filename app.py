import os, time
from datetime import datetime
import pandas as pd
import requests
from flask import Flask, jsonify, render_template, request

app = Flask(__name__)
BASE = "https://api.india.delta.exchange"
CACHE = {}

def api(path, params=None):
    r = requests.get(BASE + path, params=params, headers={"Accept":"application/json"}, timeout=20)
    r.raise_for_status()
    j = r.json()
    if not j.get("success"):
        raise RuntimeError(j.get("error", "Delta API error"))
    return j.get("result")

def cached(key, fn, ttl=120):
    now=time.time()
    if key in CACHE and now-CACHE[key][0] < ttl:
        return CACHE[key][1]
    val=fn(); CACHE[key]=(now,val); return val

@app.get("/")
def home():
    return render_template("index.html")

@app.get("/api/markets")
def markets():
    try:
        rows=cached("products", lambda: api("/v2/products"), 300)
        out=[]
        for p in rows or []:
            if not isinstance(p,dict) or not p.get("symbol"): continue
            if p.get("trading_status") not in (None,"operational","trading") and p.get("state") not in (None,"live","active"): continue
            out.append({"symbol":p["symbol"],"name":p.get("description") or p["symbol"]})
        return jsonify(ok=True, markets=sorted(out,key=lambda x:x["symbol"]))
    except Exception as e:
        app.logger.exception("market list")
        return jsonify(ok=False,error=str(e)),502

@app.get("/api/history")
def history():
    symbol=request.args.get("symbol","BTCUSD").upper()
    tf=request.args.get("timeframe","5m")
    allowed={"1m":60,"3m":180,"5m":300,"15m":900,"30m":1800,"1h":3600,"2h":7200,"4h":14400,"6h":21600,"12h":43200,"1d":86400,"1w":604800}
    if tf not in allowed: return jsonify(ok=False,error="Invalid timeframe"),400
    try:
        end=int(time.time()); start=end-allowed[tf]*300
        rows=api("/v2/history/candles",{"resolution":tf,"symbol":symbol,"start":start,"end":end})
        df=pd.DataFrame(rows or [])
        required={"time","open","high","low","close"}
        if df.empty or not required.issubset(df.columns): raise RuntimeError("Candles unavailable for this market/timeframe")
        df=df.sort_values("time").drop_duplicates("time")
        for c in ("open","high","low","close"): df[c]=pd.to_numeric(df[c],errors="coerce")
        df=df.dropna(subset=["open","high","low","close"])
        candles=[]
        for _,x in df.iterrows():
            candles.append({"time":int(x.time),"open":float(x.open),"high":float(x.high),"low":float(x.low),"close":float(x.close),"volume":float(x.get("volume",x.get("v",0)) or 0)})
        return jsonify(ok=True,symbol=symbol,timeframe=tf,candles=candles)
    except Exception as e:
        app.logger.exception("history")
        return jsonify(ok=False,error=str(e)),502

@app.get("/api/analysis")
def analysis():
    symbol=request.args.get("symbol","BTCUSD").upper()
    tf=request.args.get("timeframe","5m")
    try:
        # Use same public candle endpoint; indicator calculations are transparent rules, not a generative AI claim.
        h=history_data(symbol,tf)
        df=pd.DataFrame(h)
        c=df.close
        df["ema20"]=c.ewm(span=20,adjust=False).mean()
        df["ema50"]=c.ewm(span=50,adjust=False).mean()
        d=c.diff(); gain=d.clip(lower=0).ewm(alpha=1/14,adjust=False).mean(); loss=(-d.clip(upper=0)).ewm(alpha=1/14,adjust=False).mean()
        rs=gain/loss.replace(0,float("nan")); df["rsi"]=(100-100/(1+rs)).fillna(50)
        macd=c.ewm(span=12,adjust=False).mean()-c.ewm(span=26,adjust=False).mean()
        sig=macd.ewm(span=9,adjust=False).mean()
        last=df.iloc[-1]
        bullish=last.ema20>last.ema50 and last.rsi>50 and macd.iloc[-1]>sig.iloc[-1]
        bearish=last.ema20<last.ema50 and last.rsi<50 and macd.iloc[-1]<sig.iloc[-1]
        signal="BUY" if bullish else "SELL" if bearish else "WAIT"
        votes=sum([last.ema20>last.ema50,last.rsi>50,macd.iloc[-1]>sig.iloc[-1]])
        confidence=round(max(votes,3-votes)/3*100)
        reasons=[]
        reasons.append("EMA trend bullish" if last.ema20>last.ema50 else "EMA trend bearish" if last.ema20<last.ema50 else "EMA neutral")
        reasons.append(f"RSI {last.rsi:.1f} ("+("above 50" if last.rsi>50 else "below 50")+")")
        reasons.append("MACD bullish" if macd.iloc[-1]>sig.iloc[-1] else "MACD bearish")
        return jsonify(ok=True,analysis={"symbol":symbol,"timeframe":tf,"signal":signal,"confidence":confidence,"price":float(c.iloc[-1]),"ema20":float(last.ema20),"ema50":float(last.ema50),"rsi":float(last.rsi),"macd":float(macd.iloc[-1]),"reasons":reasons,"updated":datetime.now().strftime("%d-%m-%Y %H:%M:%S"),"disclaimer":"Rule-based technical analysis, not a guaranteed AI prediction. Confirm independently; no order is placed."})
    except Exception as e:
        app.logger.exception("analysis")
        return jsonify(ok=False,error=str(e)),502

def history_data(symbol,tf):
    allowed={"1m":60,"3m":180,"5m":300,"15m":900,"30m":1800,"1h":3600,"2h":7200,"4h":14400,"6h":21600,"12h":43200,"1d":86400,"1w":604800}
    if tf not in allowed: raise ValueError("Invalid timeframe")
    end=int(time.time()); start=end-allowed[tf]*300
    rows=api("/v2/history/candles",{"resolution":tf,"symbol":symbol,"start":start,"end":end})
    df=pd.DataFrame(rows or [])
    if df.empty: raise RuntimeError("No candle data")
    df=df.sort_values("time")
    for col in ("open","high","low","close"): df[col]=pd.to_numeric(df[col],errors="coerce")
    return df.dropna(subset=["close"]).to_dict("records")

if __name__=="__main__":
    app.run(host="0.0.0.0",port=int(os.environ.get("PORT",5000)),debug=False)
