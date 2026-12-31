// Fresh, headless Chrome profiles for tools/observer_core_trial.py. Input only via stdin.
// The browser loads the real HA-served module and speaks HA WebSocket on loopback.
import {spawn} from "node:child_process";
import {mkdtemp, rm} from "node:fs/promises";
import {join} from "node:path";
import {tmpdir} from "node:os";
import {once} from "node:events";
import {setTimeout as delay} from "node:timers/promises";

const chunks = [];
for await (const chunk of process.stdin) chunks.push(chunk);
const input = JSON.parse(Buffer.concat(chunks));
if (!/^http:\/\/127\.0\.0\.1:\d+$/.test(input.origin)) throw Error("local trial only");
const profile = await mkdtemp(join(tmpdir(), "ehx-trial-"));
const chrome = spawn("C:/Program Files/Google/Chrome/Application/chrome.exe", [
  "--headless", "--no-first-run", "--disable-background-networking", "--disable-extensions",
  "--disable-sync", "--disable-default-apps", "--disable-component-update", "--remote-debugging-pipe",
  "--user-data-dir=" + profile, "about:blank"
], {windowsHide:true, stdio:["ignore","ignore","ignore","pipe","pipe"]});
const exit = once(chrome,"exit");
let pending = new Map(), seq = 0, buf = "";
chrome.stdio[4].setEncoding("utf8").on("data", part => {
  buf += part;
  while (buf.includes("\0")) {
    const pos = buf.indexOf("\0");
    const msg = JSON.parse(buf.slice(0,pos));
    buf = buf.slice(pos+1);
    if (!pending.has(msg.id)) continue;
    pending.get(msg.id)(msg);
    pending.delete(msg.id);
  }
});
function send(method, params={}, sessionId) {
  const id = ++seq;
  return new Promise((resolve,reject) => {
    const timer = setTimeout(()=>reject(Error("timeout: "+method)),20000);
    pending.set(id, msg => {
      clearTimeout(timer);
      if (msg.error) reject(Error(method+" failed")); else resolve(msg.result);
    });
    chrome.stdio[3].write(JSON.stringify({id,method,params,sessionId})+"\0");
  });
}

async function exercise({token,origin,second,worker}) {
  if (location.origin !== origin) throw Error("wrong origin");
  const socket = new WebSocket(origin.replace("http:", "ws:") + "/api/websocket");
  const tasks = new Map();
  let seq=0;
  await new Promise((resolve,reject) => {
    socket.onerror=()=>reject(Error("socket"));
    socket.onmessage=({data})=>{
      const msg=JSON.parse(data);
      if (msg.type==="auth_required") socket.send(JSON.stringify({type:"auth",access_token:token}));
      if (msg.type==="auth_invalid") reject(Error("auth"));
      if (msg.type==="auth_ok") resolve();
      if (msg.type==="result" && tasks.has(msg.id)) {
        const [ok,fail]=tasks.get(msg.id);
        tasks.delete(msg.id);
        if (msg.success) ok(msg.result); else fail(msg.error);
      }
    };
  });
  const callWS=message=>new Promise((resolve,reject)=>{
    tasks.set(++seq,[resolve,reject]);
    socket.send(JSON.stringify({...message,id:seq}));
  });
  const registration=(await callWS({type:"get_panels"}))["effihavex-ai"];
  const {name,module_url}=registration.config._panel_custom;
  await import(module_url);
  const panel=document.createElement(name);
  panel.panel=registration;
  panel.hass={callWS,connection:socket,language:second?"en":"pl",config:await callWS({type:"get_config"}),
              user:await callWS({type:"auth/current_user"})};
  document.body.replaceChildren(panel);
  const el=id=>panel.shadowRoot.getElementById("observer-"+id);
  const wait=async (check,label)=>{
    for (let i=0;i<200;i++) {
      if (check()) return;
      await new Promise(r=>setTimeout(r,25));
    }
    throw Error("timeout "+label);
  };
  if (!second) {
    await wait(()=>el("source"),"sources");
    for (const [id,value] of [["source","sensor.canary"],["metric","import"]]) {
      el(id).value=value;
      el(id).dispatchEvent(new Event("change",{bubbles:true}));
    }
    if (el("save").disabled || el("unit").value!=="kWh") throw Error("preview");
    el("save").click();
  }
  await wait(()=>el("day") && el("live"),"saved mapping");
  el("day").click();
  await wait(()=>el("total")?.dataset.value==="9","day 9");
  const bar=el("chart").querySelector("button[aria-pressed=true]");
  if (bar.dataset.value!=="9" || !bar.title.includes("9 kWh") || !el("evidence").textContent.includes("9 kWh"))
    throw Error("chart vs evidence");
  const evidence=await callWS({type:"effihavex_ai/observer/export"});
  if (evidence.history.days[0].value!==9) throw Error("export");
  el("month").click();
  const days=()=>[...el("chart").querySelectorAll("button[data-date]")];
  await wait(()=>days().length===30, "30 days");
  const plot=el("chart").querySelector(".observer-plot");
  const frame=plot.getBoundingClientRect();
  if (plot.scrollWidth>plot.clientWidth+1 || days().some(button=>{
    const box=button.getBoundingClientRect();
    return box.left < frame.left-1 || box.right > frame.right+1 || box.bottom>frame.bottom+1;
  })) throw Error("30 day overflow");
  for (const i of [0,14,29]) {
    days()[i].click();
    if (days()[i].getAttribute("aria-pressed")!=="true") throw Error("day selection");
  }
  if (days().at(-1).dataset.value!=="9" || days()[0].dataset.value!=="") throw Error("day quality");
  const stored=await callWS({type:"effihavex_ai/glb",payload:{op:"get"}});
  if (stored.asset?.yaw!==45 || stored.asset.scale!==1.5 || stored.asset.objects.n0p0.floor_index!==2 ||
      stored.asset.objects.n0p0.entity_bindings.temperature!=="sensor.room") throw Error("glb");
  if (worker) {
    const control=id=>panel.shadowRoot.getElementById("worker-trial-"+id);
    panel.shadowRoot.getElementById("mode-expert").click();
    panel.shadowRoot.querySelector('[data-view="resources-compute"]').click();
    await wait(()=>control("run"),"trial unavailable");
    if (!control("run").disabled || control("consent").checked) throw Error("missing lock");
    control("probe").click();
    await wait(()=>control("result")?.textContent.includes("0.4.6"),"worker probe");
    if (!control("run").disabled) throw Error("probe changed consent");
    control("consent").click();
    control("run").click();
    await wait(()=>control("result")?.textContent.includes("9 kWh"),"worker vs recorder");
    if (!control("run").disabled || control("consent").checked) throw Error("reusable consent");
    const logCount = control("journal")?.querySelectorAll("li").length ?? 0;
    const minExpected = second ? 4 : 2;
    if (logCount < minExpected) throw Error("trial log");
  }
  panel.remove();
  socket.close();
  return {width:innerWidth, locale:second?"en":"pl", chart_kwh:9, month_days:30, glb:true,
    ...(worker ? {worker_kwh:9, consent_reset:true, trial_log_persistent:!!second, min_trial_log:second?4:2} : {})};
}

try {
  const {targetId} = await send("Target.createTarget",{url:"about:blank"});
  const {sessionId} = await send("Target.attachToTarget",{targetId,flatten:true});
  const page = (method,params)=>send(method,params,sessionId);
  const width = input.second ? 390 : 1440;
  await page("Emulation.setDeviceMetricsOverride",{width,height:960,mobile:false,deviceScaleFactor:1});
  const url = input.origin + "/api/effihavex_ai/panel/panel.css";
  const nav = await page("Page.navigate",{url});
  if (nav.errorText) throw Error(nav.errorText);
  let ready=false;
  for(let i=0;i<60;i++){
    await delay(50);
    const {result}=await page("Runtime.evaluate",{expression:"document.readyState === 'complete' && location.href === "+JSON.stringify(url)});
    if (result.value) { ready=true; break; }
  }
  if (!ready) throw Error("page unavailable");
  const {result,exceptionDetails}=await page("Runtime.evaluate",{
    expression:"("+exercise.toString()+")("+JSON.stringify(input)+")",awaitPromise:true,returnByValue:true});
  if (exceptionDetails) throw Error("Browser trial: "+(result.description||"script failed").split("\n")[0].slice(0,100));
  console.log(JSON.stringify(result.value));
} finally {
  if (chrome.exitCode===null) await send("Browser.close").catch(()=>chrome.kill());
  await exit;
  await rm(profile,{recursive:true,maxRetries:5,retryDelay:200,force:true});
}
