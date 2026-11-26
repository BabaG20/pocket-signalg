/* PocketSignalG: live-feed-first shell. No synthetic market data is generated. */
const $ = (id) => document.getElementById(id);
const state = { connected:false, candles:[], provider:null };
function setUnavailable(message='No provider configured. Signal generation is disabled.') {
  state.connected=false;
  $('statusText').textContent='LIVE DATA UNAVAILABLE';
  $('sideStatus').textContent='Not connected';
  $('statusDot').className='dot red';
  $('signalState').innerHTML='<span class="wait-icon">Ⅱ</span><strong>WAIT</strong><small>Live data is not connected</small>';
  $('emaState').textContent='No data'; $('rsiState').textContent='No data';
  $('lastPrice').textContent='—'; $('updatedAt').textContent='—';
  $('feedMessage').textContent=message;
}
function ema(values, period) {
  if(values.length < period) return null;
  const k=2/(period+1); let v=values.slice(0,period).reduce((a,b)=>a+b,0)/period;
  for(let i=period;i<values.length;i++) v=values[i]*k+v*(1-k);
  return v;
}
function rsi(values, period=14) {
  if(values.length < period+1) return null;
  let gains=0, losses=0;
  for(let i=values.length-period;i<values.length;i++){const d=values[i]-values[i-1];if(d>0)gains+=d;else losses-=d;}
  if(losses===0) return 100;
  return 100-(100/(1+gains/losses));
}
/* A signal is eligible only when a trusted adapter supplies >= 30 completed 1m candles.
   The EMA trend and RSI direction must agree. A stale/missing feed always disables signals. */
function evaluateCandles(candles) {
  if(!Array.isArray(candles)||candles.length<30) return {signal:'WAIT',reason:'At least 30 completed one-minute candles are required.'};
  const closes=candles.map(c=>Number(c.close));
  if(closes.some(x=>!Number.isFinite(x)||x<=0)) return {signal:'WAIT',reason:'Invalid candle data.'};
  const fast=ema(closes,9), slow=ema(closes,21), momentum=rsi(closes,14);
  if(fast===null||slow===null||momentum===null) return {signal:'WAIT',reason:'Insufficient indicator history.'};
  const up=fast>slow && momentum>50;
  const down=fast<slow && momentum<50;
  return {signal:up?'CALL':down?'PUT':'WAIT',ema:fast>slow?'Bullish':fast<slow?'Bearish':'Neutral',rsi:momentum.toFixed(1),reason:up||down?'EMA and RSI confirm the same direction.':'EMA and RSI do not confirm the same direction.'};
}
$('pair').addEventListener('change',e=>$('marketName').textContent=e.target.value);
$('testFeed').addEventListener('click',async()=>{
  const url=$('feedUrl').value.trim(), name=$('provider').value.trim();
  if(!name||!url){setUnavailable('Enter a provider name and feed endpoint. No signal will be generated until the feed is verified.');return;}
  if(!/^https:\/\//i.test(url)){setUnavailable('Use a secure HTTPS endpoint.');return;}
  // Endpoint probing is intentionally not done from this static browser client.
  // A server-side adapter must validate provider authentication, schema, timestamps and market parity.
  setUnavailable('Provider details saved for implementation planning only. A secure server-side adapter is required before live data can be trusted.');
  $('sourceName').textContent=name;
});
setUnavailable();
window.PocketSignalG = { evaluateCandles };
