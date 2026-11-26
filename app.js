/* PocketSignalG UI: requests one real provider snapshot only when user clicks. */
const $=id=>document.getElementById(id);
let busy=false;
function showUnavailable(message){
  $("statusText").textContent="LIVE DATA UNAVAILABLE";
  $("statusDot").className="dot red";
  $("sideStatus").textContent="Not connected";
  $("signalState").innerHTML='<span class="wait-icon">Ⅱ</span><strong>WAIT</strong><small>Live data unavailable</small>';
  $("emaState").textContent="No data";
  $("rsiState").textContent="No data";
  $("lastPrice").textContent="—";
  $("updatedAt").textContent="—";
  $("sourceName").textContent="OTCharts";
  $("feedMessage").textContent=message;
}
function showSignal(data){
  $("statusText").textContent=data.data_status==="VALIDATED"?"LIVE DATA VALIDATED":"LIVE DATA UNAVAILABLE";
  $("statusDot").className=data.data_status==="VALIDATED"?"dot green":"dot red";
  $("sideStatus").textContent=data.data_status==="VALIDATED"?"Connected":"Unavailable";
  $("signalState").innerHTML='<span class="wait-icon">Ⅱ</span><strong>'+data.signal+'</strong><small>'+data.reason+'</small>';
  $("emaState").textContent=data.ema_trend||"No data";
  $("rsiState").textContent=data.rsi_value==null?"No data":String(data.rsi_value);
  $("sourceName").textContent=data.provider||"OTCharts";
  $("feedMessage").textContent=data.data_status==="VALIDATED"?"Validated 1-minute candles received from OTCharts. Compare the displayed instrument with your Pocket Option chart before relying on signals.":data.reason;
  $("updatedAt").textContent=data.received_at?new Date(data.received_at*1000).toLocaleTimeString():"—";
  $("lastPrice").textContent="—";
}
async function checkHealth(){
  try{
    const r=await fetch("/api/health",{cache:"no-store"});
    const h=await r.json();
    if(!h.provider) showUnavailable(h.message);
    else $("feedMessage").textContent="OTCharts key detected locally. Select an OTC pair and request a live snapshot.";
  }catch(e){showUnavailable("Open this dashboard through http://127.0.0.1:8765. Start the local server first.");}
}
$("pair").addEventListener("change",e=>{$("marketName").textContent=e.target.options[e.target.selectedIndex].text;});
$("testFeed").addEventListener("click",async()=>{
  if(busy)return;
  busy=true;$("testFeed").disabled=true;$("testFeed").textContent="Checking…";
  const symbol=$("pair").value;
  try{
    const response=await fetch("/api/signal?symbol="+encodeURIComponent(symbol),{cache:"no-store"});
    const data=await response.json();
    showSignal(data);
  }catch(e){showUnavailable("Could not reach the local API. Confirm server.py is running.");}
  finally{busy=false;$("testFeed").disabled=false;$("testFeed").textContent="Get live signal";}
});
$("marketName").textContent=$("pair").selectedOptions[0].text;
checkHealth();
window.PocketSignalG={checkHealth};
