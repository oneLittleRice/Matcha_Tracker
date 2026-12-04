const $ = (id) => document.getElementById(id);
const labels = {in_stock:"有貨", out_of_stock:"缺貨", unknown:"未知"};
const stateZ = {out_of_stock:0, unknown:1, in_stock:2};

function escapeHtml(value) {
  return String(value ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
}
function showToast(message) {
  const el = $("toast"); el.textContent = message; el.classList.add("show");
  setTimeout(() => el.classList.remove("show"), 2800);
}
function statusPill(status) {
  const s = labels[status] ? status : "unknown";
  return `<span class="status ${s}">${labels[s]}</span>`;
}
const sourceLabels = {catalog:"目錄資料", product_page:"商品頁", live:"商品頁", snapshot:"上次快照"};
function variantLine(p) {
  const vs = p.variants || [];
  if (!vs.length) return "";
  const chips = vs.map(v => `${escapeHtml(v.name)}：${labels[v.stock_status] || "未知"}`).join("　·　");
  return `<div class="muted" style="font-size:11px;margin-top:4px;line-height:1.6">${chips}</div>`;
}
function renderProducts(products) {
  const host = $("productRows");
  if (!products.length) { host.innerHTML = '<div class="empty-state">沒有符合的商品</div>'; return; }
  host.innerHTML = products.map(p => `
    <div class="product-row">
      <div><div class="product-name">${escapeHtml(p.name)}</div><a class="product-url" href="${escapeHtml(p.url)}" target="_blank" rel="noopener noreferrer">${escapeHtml(p.url)}</a>${variantLine(p)}</div>
      <span>${escapeHtml(p.price || "—")}</span>
      <span>${(p.variants || []).length || "待解析"}</span>
      <span>${statusPill(p.stock_status)}</span>
      <span class="muted">${escapeHtml(sourceLabels[p.source] || p.source || "目錄資料")}</span>
    </div>`).join("");
}
let plotlyPromise = null, latestProducts = [];
function ensurePlotly() {
  if (window.Plotly) return Promise.resolve();
  if (!plotlyPromise) {
    plotlyPromise = new Promise((resolve, reject) => {
      const s = document.createElement("script");
      s.src = "https://cdn.plot.ly/plotly-2.35.2.min.js";
      s.async = true;
      s.onload = resolve;
      s.onerror = () => { plotlyPromise = null; reject(new Error("Plotly 載入失敗")); };
      document.head.appendChild(s);
    });
  }
  return plotlyPromise;
}
function render3D(products) {
  latestProducts = products;
  if (!products.length) return;
  ensurePlotly().then(() => drawChart(latestProducts)).catch(() => {
    const ph = $("chartPlaceholder"); if (ph) ph.textContent = "3D 圖表無法載入（不影響商品清單）";
  });
}
function drawChart(products) {
  const ph = $("chartPlaceholder"); if (ph) ph.remove();
  const xs=[], ys=[], zs=[], colors=[], texts=[];
  products.forEach((p, i) => {
    const variants = p.variants && p.variants.length ? p.variants : [{name:"商品層級",stock_status:p.stock_status}];
    variants.forEach((v, j) => {
      xs.push(i + 1); ys.push(j + 1); zs.push(stateZ[v.stock_status] ?? 1);
      colors.push(v.stock_status === "in_stock" ? "#a8ef79" : v.stock_status === "out_of_stock" ? "#ff7777" : "#87968c");
      texts.push(`${p.name}<br>${v.name || "未標示規格"}<br>狀態：${labels[v.stock_status] || "未知"}`);
    });
  });
  const trace = {type:"scatter3d",mode:"markers",x:xs,y:ys,z:zs,text:texts,hoverinfo:"text",
    marker:{size:6,color:colors,opacity:.92,line:{color:"#dff6d2",width:.4}}};
  const layout = {
    paper_bgcolor:"rgba(0,0,0,0)",plot_bgcolor:"rgba(0,0,0,0)",
    margin:{l:0,r:0,t:8,b:0},
    font:{family:"DM Mono, monospace",color:"#8fa99a",size:10},
    scene:{
      bgcolor:"rgba(0,0,0,0)",
      xaxis:{title:"商品序列",color:"#718b79",gridcolor:"#274334",zerolinecolor:"#274334",backgroundcolor:"rgba(0,0,0,0)"},
      yaxis:{title:"規格序列",color:"#718b79",gridcolor:"#274334",zerolinecolor:"#274334",backgroundcolor:"rgba(0,0,0,0)"},
      zaxis:{title:"狀態編碼",tickvals:[0,1,2],ticktext:["缺貨","未知","有貨"],range:[-.4,2.4],color:"#718b79",gridcolor:"#274334",zerolinecolor:"#274334",backgroundcolor:"rgba(0,0,0,0)"},
      camera:{eye:{x:1.55,y:1.65,z:1.15}}
    },
    showlegend:false
  };
  Plotly.react("stock3d",[trace],layout,{responsive:true,displayModeBar:false});
}
async function loadDashboard() {
  try {
    const statusRes = await fetch("/api/status");
    if (!statusRes.ok) throw new Error("API 回應異常");
    const data = await statusRes.json();
    $("totalProducts").textContent = data.total_products ?? 0;
    $("inStock").textContent = data.in_stock ?? 0;
    $("outStock").textContent = data.out_of_stock ?? 0;
    $("unknown").textContent = data.unknown ?? 0;
    $("lastChecked").textContent = data.last_checked ? `LAST CHECK ${data.last_checked}` : "尚未完成有效檢查";
    renderProducts(data.products || []); render3D(data.products || []);
    const rt = data.runtime || {};
    const banner = $("errorBanner");
    if (rt.is_checking) {
      const pg = rt.progress || {};
      $("lastChecked").textContent = `檢查中：${pg.step || "…"}（${pg.seconds_in_step ?? 0}s）`;
      banner.hidden = true;
      scheduleFastPoll();
    } else if (rt.last_error) {
      $("lastChecked").textContent = "最近檢查失敗";
      const lines = (rt.diagnostics || []).map(escapeHtml).join("<br>");
      banner.innerHTML = `<b>${escapeHtml(rt.last_error)}</b>` + (lines ? `<br><br>診斷：<br>${lines}` : "");
      banner.hidden = false;
    } else {
      banner.hidden = true;
    }
  } catch (err) { showToast("無法載入儀表板：" + err.message); }
}
let fastPoll = null;
function scheduleFastPoll() {
  if (fastPoll) return;
  fastPoll = setTimeout(() => { fastPoll = null; loadDashboard(); }, 4000);
}
$("checkBtn").addEventListener("click", async () => {
  const btn = $("checkBtn"); btn.disabled = true; btn.innerHTML = "<span>↻</span> 檢查中…";
  try {
    const res = await fetch("/api/check",{method:"POST"});
    const data = await res.json();
    showToast(data.message || "已送出檢查");
    if (res.status === 202 || res.status === 409) setTimeout(loadDashboard, 1500);
  } catch (e) { showToast("無法啟動檢查：" + e.message); }
  finally { setTimeout(() => {btn.disabled=false;btn.innerHTML="<span>↻</span> 立即檢查";}, 1300); }
});
$("searchInput").addEventListener("input", async (e) => {
  const q = e.target.value.trim();
  try {
    const res = await fetch("/api/search?q="+encodeURIComponent(q));
    renderProducts(await res.json());
  } catch (_) { showToast("搜尋失敗"); }
});
loadDashboard();
setInterval(loadDashboard, 60000);
