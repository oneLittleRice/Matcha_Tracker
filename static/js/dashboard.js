const $ = (id) => document.getElementById(id);
const labels = {in_stock:"有貨", out_of_stock:"缺貨", unknown:"未知"};
const stateZ = {out_of_stock:0, unknown:1, in_stock:2};

function escapeHtml(value) {
  return String(value ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
}
function showToast(message) {
  const el = $("toast"); el.textContent = message; el.classList.add("show");
  setTimeout(() => el.classList.remove("show"), 3000);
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
  if (!products.length) { host.innerHTML = '<div class="empty-state">尚無商品資料（請先登入官網帳號並等待抓取完成）</div>'; return; }
  host.innerHTML = products.map(p => `
    <div class="product-row">
      <div><div class="product-name">${escapeHtml(p.name)}</div><a class="product-url" href="${escapeHtml(p.url)}" target="_blank" rel="noopener noreferrer">${escapeHtml(p.url)}</a>${variantLine(p)}</div>
      <span>${escapeHtml(p.price || "—")}</span>
      <span>${(p.variants || []).length || "待解析"}</span>
      <span>${statusPill(p.stock_status)}</span>
      <span class="muted">${escapeHtml(sourceLabels[p.source] || p.source || "目錄資料")}</span>
    </div>`).join("");
}
function render3D(products) {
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
    renderProducts(data.products || []);
    render3D(data.products || []);

    const rt = data.runtime || {};
    const badge = $("loginStatusBadge");
    if (rt.logged_in) {
      badge.textContent = `已登入官網（${rt.active_account || "已驗證"}）`;
      badge.classList.add("ok");
    } else if (data.credentials_configured) {
      badge.textContent = `已設定帳號（${rt.active_account || "待驗證"}）`;
      badge.classList.remove("ok");
    } else {
      badge.textContent = "尚未登入官網";
      badge.classList.remove("ok");
    }

    const diagList = rt.diagnostics || [];
    const diagBox = $("liveDiagBox");
    if (diagList.length) {
      diagBox.innerHTML = diagList.slice(-4).map(escapeHtml).join("<br>");
    } else if (!data.credentials_configured) {
      diagBox.textContent = "請先在上方輸入官網帳號與密碼，送出後 Render 會自動登入官網抓取資料。";
    }

    const banner = $("errorBanner");
    if (rt.is_checking) {
      const pg = rt.progress || {};
      $("lastChecked").textContent = `檢查中：${pg.step || "…"}（${pg.seconds_in_step ?? 0}s）`;
      banner.hidden = true;
      scheduleFastPoll();
    } else if (rt.last_error) {
      $("lastChecked").textContent = "最近檢查失敗";
      const lines = diagList.map(escapeHtml).join("<br>");
      banner.innerHTML = `<b>${escapeHtml(rt.last_error)}</b>` + (lines ? `<br><br>診斷紀錄：<br>${lines}` : "");
      banner.hidden = false;
    } else {
      banner.hidden = true;
    }
  } catch (err) {
    showToast("無法載入儀表板：" + err.message);
  }
}

let fastPoll = null;
function scheduleFastPoll() {
  if (fastPoll) return;
  fastPoll = setTimeout(() => { fastPoll = null; loadDashboard(); }, 3000);
}

$("webLoginForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const btn = $("loginSubmitBtn");
  const email = $("loginEmail").value.trim();
  const password = $("loginPassword").value;
  if (!email || !password) return;

  btn.disabled = true;
  btn.textContent = "送出中…";
  try {
    const res = await fetch("/api/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ username: email, password }),
    });
    const data = await res.json();
    showToast(data.message || "已送出登入");
    $("loginPassword").value = "";
    setTimeout(loadDashboard, 600);
  } catch (err) {
    showToast("送出登入失敗：" + err.message);
  } finally {
    setTimeout(() => {
      btn.disabled = false;
      btn.textContent = "登入並抓取商品";
    }, 1000);
  }
});

$("logoutBtn").addEventListener("click", async () => {
  try {
    const res = await fetch("/api/logout", { method: "POST" });
    const data = await res.json();
    showToast(data.message || "已清除");
    loadDashboard();
  } catch (err) {
    showToast("清除失敗：" + err.message);
  }
});

$("checkBtn").addEventListener("click", async () => {
  const btn = $("checkBtn"); btn.disabled = true; btn.innerHTML = "<span>↻</span> 檢查中…";
  try {
    const res = await fetch("/api/check",{method:"POST"});
    const data = await res.json();
    showToast(data.message || "已送出檢查");
    if (res.status === 202 || res.status === 409) setTimeout(loadDashboard, 1000);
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
