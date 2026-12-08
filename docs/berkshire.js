/* 버크셔 포트폴리오 탭 — window.BERKSHIRE_DATA(berkshire_data.js, 자동 생성)를 그린다.
   dashboard.html 의 TABS 에 { key: "berkshire", label: "버크셔 포트폴리오", render: (el) => buildBerkshirePane(el) } 로 연결 */
(function () {
  const C = { listed: "#257de0", unlisted: "#f47230", cash: "#00b894", one: "#1f5fd6", grid: "#eef1f6", text: "#1a2230", muted: "#7a8696" };
  const SHADE = [1, 0.66, 0.42];
  let charts = [];

  const css = `
.bk-status{display:flex;flex-wrap:wrap;gap:6px 14px;align-items:center;font-size:12.5px;color:#4a5566;margin:0 0 14px}
.bk-status b{color:#1a2230}
.bk-flag{display:block;width:100%;background:#fff8e6;border:1px solid #f3dfa6;color:#6b5310;border-radius:10px;padding:9px 12px;font-size:12.5px;line-height:1.6}
.bk-kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px;margin:0 0 16px}
.bk-kpi{background:#fff;border:1px solid #e3e8ef;border-radius:12px;padding:12px 14px}
.bk-kpi .l{font-size:12px;color:#7a8696}
.bk-kpi .v{font-size:21px;font-weight:700;letter-spacing:-.3px;margin-top:4px;font-variant-numeric:tabular-nums}
.bk-kpi .s{font-size:11.5px;color:#97a2b1;margin-top:2px}
.bk-sec{margin-bottom:16px}
.bk-grid{display:grid;grid-template-columns:minmax(220px,300px) 1fr;gap:18px;align-items:center}
@media (max-width:720px){.bk-grid{grid-template-columns:1fr}}
.bk-chart{position:relative;height:280px}
.bk-chart.tall{height:auto}
.bk-legend{display:flex;flex-direction:column;gap:10px;font-size:12.5px}
.bk-legend .h{display:flex;align-items:center;gap:8px;font-weight:600;color:#1a2230}
.bk-legend .sw{width:11px;height:11px;border-radius:3px;flex:none}
.bk-legend .it{color:#7a8696;margin:3px 0 0 19px;line-height:1.6}
.pce-tbl.bk-tbl{min-width:560px}
.pce-tbl.bk-tbl th{background:#f7f9fc;color:#4a5566;font-weight:600;white-space:nowrap}
.pce-tbl.bk-tbl .t{text-align:left;white-space:nowrap}
.pce-tbl.bk-tbl .w{text-align:left;white-space:normal;min-width:220px;color:#4a5566}
.pce-tbl.bk-tbl tr.tot td{font-weight:700;background:#fafbfd;border-top:1px solid #e3e8ef}
.pce-tbl.bk-tbl td.neg{color:#c0392b}
.bk-tag{display:inline-block;font-size:11px;padding:1px 7px;border-radius:9px;background:#eef3fd;color:#1f5fd6;margin-left:6px;vertical-align:1px}
.bk-tag.old{background:#fff3d6;color:#8a6a10}
`;

  const fmt = (v, d = 0) => (v == null || v === "" ? "" : Number(v).toLocaleString("en-US", { minimumFractionDigits: d, maximumFractionDigits: d }));
  const eok = (musd) => fmt(Math.round(musd / 100)); // 백만 달러 → 억 달러
  const pctf = (v, d = 1) => (v == null ? "" : Number(v).toFixed(d) + "%");
  function h(tag, cls, html) { const e = document.createElement(tag); if (cls) e.className = cls; if (html != null) e.innerHTML = html; return e; }
  const esc = (s) => String(s == null ? "" : s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

  let wrapEl = null; // 섹션을 바로 문서에 붙여서 차트가 크기를 잴 수 있게 한다
  function section(num, title, setObj, tag) {
    const sec = h("div", "section bk-sec");
    wrapEl.appendChild(sec);
    const head = h("div", "section-head");
    head.appendChild(h("div", "num", String(num)));
    const meta = h("div");
    meta.appendChild(h("h3", null, esc(title) + (tag || "")));
    const src = (setObj && setObj.meta || []).find((m) => m.label === "원자료");
    if (src) meta.appendChild(h("p", "src", esc(src.value)));
    head.appendChild(meta);
    sec.appendChild(head);
    const body = h("div", "pce-body");
    sec.appendChild(body);
    return { sec, body };
  }

  function note(setObj, body) {
    const extra = (setObj && setObj.meta || []).filter((m) => m.label !== "원자료");
    if (extra.length) body.appendChild(h("div", "pce-note", extra.map((m) => `${esc(m.label)}: ${esc(m.value)}`).join("<br>")));
  }

  function table(cols, rows) {
    const tw = h("div", "pce-tblwrap");
    let html = "<thead><tr>" + cols.map((c) => `<th class="${c.cls || ""}">${esc(c.label)}</th>`).join("") + "</tr></thead><tbody>";
    rows.forEach((r) => {
      html += `<tr class="${r.is_total ? "tot" : ""}">` + cols.map((c) => {
        const v = c.get ? c.get(r) : r[c.key];
        const neg = typeof v === "number" && v < 0 ? " neg" : "";
        return `<td class="${(c.cls || "") + neg}">${c.f ? c.f(v, r) : esc(v)}</td>`;
      }).join("") + "</tr>";
    });
    tw.appendChild(h("table", "pce-tbl bk-tbl", html + "</tbody>"));
    return tw;
  }

  function chart(box, cfg) {
    if (typeof Chart === "undefined") { box.appendChild(h("div", "pce-note", "차트 라이브러리를 불러오지 못했습니다. 아래 표를 참고하세요.")); return; }
    const cv = h("canvas");
    box.appendChild(cv);
    charts.push(new Chart(cv, cfg));
  }

  const baseOpts = (unit) => ({
    responsive: true, maintainAspectRatio: false, indexAxis: "y", animation: false,
    plugins: { legend: { display: false }, tooltip: { callbacks: { label: (c) => ` ${c.dataset.label ? c.dataset.label + ": " : ""}${fmt(c.parsed.x)}${unit}` } } },
    scales: {
      x: { grid: { color: C.grid }, border: { display: false }, ticks: { color: C.muted, callback: (v) => fmt(v) } },
      y: { grid: { display: false }, border: { display: false }, ticks: { color: C.text, autoSkip: false } },
    },
  });

  function staleTag(D, key) {
    const s = D.status && D.status.stale && D.status.stale[key];
    return s ? `<span class="bk-tag old">${esc(s)} 기준</span>` : "";
  }

  window.buildBerkshirePane = function (container) {
    charts.forEach((c) => { try { c.destroy(); } catch (e) { /* 이미 해제됨 */ } });
    charts = [];
    if (!document.getElementById("bk-style")) { const st = h("style"); st.id = "bk-style"; st.textContent = css; document.head.appendChild(st); }
    const wrap = h("div", "wrap");
    container.appendChild(wrap);
    wrapEl = wrap;
    const D = window.BERKSHIRE_DATA;
    if (!D || !D.holdings) { wrap.appendChild(h("div", "hint", "버크셔 데이터(berkshire_data.js)를 불러오지 못했습니다.")); return; }
    const S = D.status || {};

    // 상태 줄
    const st = h("div", "bk-status");
    st.innerHTML = `<span>기준일 <b>${esc(S.as_of)}</b></span><span>13F 제출 <b>${esc(S.f13_filed)}</b></span>` +
      `<span>${esc(S.tenq_form)} 제출 <b>${esc(S.tenq_filed)}</b></span><span>데이터 빌드 ${esc(S.built || "")} · 매일 SEC 공시 자동 확인</span>`;
    if (S.mode === "partial") {
      const olds = Object.entries(S.stale || {}).map(([k, q]) => ({ asset_split: "자산 구성", bridge: "13F↔10-Q 대사", subs: "자회사 영업부문" }[k] + " " + q)).join(", ");
      st.appendChild(h("span", "bk-flag", `${esc(S.quarter)} 13F 보유종목·재무상태표는 자동 반영됐고, ${esc(olds)}은 직전 분기 값입니다 (10-Q/10-K 수동 입력 대기).`));
    }
    if ((S.unclassified || []).length) {
      st.appendChild(h("span", "bk-flag", `신규 종목 산업군 미분류: ${esc(S.unclassified.join(", "))} — 보유종목 표에 '미분류'로 표시됩니다.`));
    }
    wrap.appendChild(st);

    // 요약 지표
    const split = D.asset_split.rows, hold = D.holdings.rows, bridge = D.bridge.rows;
    const total = split.reduce((a, r) => a + r.value_musd, 0);
    const bySlug = (s) => split.filter((r) => r.slug === s).reduce((a, r) => a + r.value_musd, 0);
    const totalAssets = D.balance.rows.find((r) => r.is_total).amount_musd;
    const f13 = hold.reduce((a, r) => a + r.value_usd, 0);
    const top5 = hold.slice().sort((a, b) => b.value_usd - a.value_usd).slice(0, 5).reduce((a, r) => a + r.value_usd, 0);
    const cashLike = D.balance.rows.filter((r) => /현금|단기국채/.test(r.item)).reduce((a, r) => a + r.amount_musd, 0);
    const kp = h("div", "bk-kpis");
    [
      ["총자산", (totalAssets / 1e6).toFixed(2) + "조 달러", esc(S.as_of) + " 재무상태표"],
      ["현금+단기국채", eok(cashLike) + "억 달러", "총자산의 " + pctf(cashLike / totalAssets * 100)],
      ["13F 총액", eok(f13 / 1e6) + "억 달러", hold.length + "개 종목 · 상위 5개 " + pctf(top5 / f13 * 100)],
      ["상장 : 비상장", pctf(bySlug("listed") / (bySlug("listed") + bySlug("unlisted")) * 100, 0) + " : " + pctf(bySlug("unlisted") / (bySlug("listed") + bySlug("unlisted")) * 100, 0), "현금성 제외 자산 기준" + (S.stale && S.stale.asset_split ? " (" + S.stale.asset_split + ")" : "")],
    ].forEach(([l, v, s]) => kp.appendChild(h("div", "bk-kpi", `<div class="l">${l}</div><div class="v">${v}</div><div class="s">${s}</div>`)));
    wrap.appendChild(kp);

    // 1. 총자산 구성
    {
      const { sec, body } = section(1, "총자산 구성: 상장·비상장·현금성", D.asset_split, staleTag(D, "asset_split"));
      const g = h("div", "bk-grid");
      body.appendChild(g);
      const box = h("div", "bk-chart");
      g.appendChild(box);
      const seen = {};
      const colors = split.map((r) => { const k = seen[r.slug] || 0; seen[r.slug] = k + 1; const c = C[r.slug] || C.one; return c + Math.round(SHADE[Math.min(k, 2)] * 255).toString(16).padStart(2, "0"); });
      chart(box, {
        type: "doughnut",
        data: { labels: split.map((r) => r.group + " · " + r.item), datasets: [{ data: split.map((r) => r.value_musd), backgroundColor: colors, borderColor: "#fff", borderWidth: 2 }] },
        options: { responsive: true, maintainAspectRatio: false, cutout: "58%", animation: false, plugins: { legend: { display: false },
          tooltip: { callbacks: { label: (c) => ` ${c.label}: ${eok(c.parsed)}억 달러 (${pctf(c.parsed / total * 100)})` } } } },
      });
      const lg = h("div", "bk-legend");
      ["listed", "unlisted", "cash"].forEach((slug) => {
        const rows = split.filter((r) => r.slug === slug);
        if (!rows.length) return;
        const v = rows.reduce((a, r) => a + r.value_musd, 0);
        const d = h("div");
        d.innerHTML = `<div class="h"><span class="sw" style="background:${C[slug]}"></span>${esc(rows[0].group)} ${pctf(v / total * 100)} · ${eok(v)}억 달러</div>` +
          `<div class="it">${rows.map((r) => `${esc(r.item)} ${eok(r.value_musd)}억`).join(" · ")}</div>`;
        lg.appendChild(d);
      });
      g.appendChild(lg);
      note(D.asset_split, body);
    }

    // 2. 재무상태표
    {
      const { sec, body } = section(2, "재무상태표 주요 계정", D.balance);
      body.appendChild(table([
        { label: "계정", key: "item", cls: "t" },
        { label: "금액(백만 달러)", key: "amount_musd", f: (v) => fmt(v) },
        { label: "총자산 대비", key: "pct_of_assets", f: (v) => pctf(v) },
      ], D.balance.rows));
      note(D.balance, body);
    }

    // 3. 13F ↔ 10-Q 대사
    {
      const { sec, body } = section(3, "13F 총액에서 재무제표 지분증권까지", D.bridge, staleTag(D, "bridge"));
      body.appendChild(table([
        { label: "항목", key: "item", cls: "t" },
        { label: "금액(백만 달러)", key: "amount_musd", f: (v) => fmt(v) },
        { label: "근거", key: "basis", cls: "w" },
      ], bridge));
      note(D.bridge, body);
    }

    // 4. 13F 보유종목
    {
      const { sec, body } = section(4, "13F 보유종목: 산업군별", D.holdings);
      const groups = {};
      hold.forEach((r) => { (groups[r.industry] = groups[r.industry] || { v: 0, n: 0, names: [] }); groups[r.industry].v += r.value_usd; groups[r.industry].n++; groups[r.industry].names.push(r.short); });
      const ind = Object.entries(groups).sort((a, b) => b[1].v - a[1].v);
      const box = h("div", "bk-chart tall");
      box.style.height = Math.max(200, ind.length * 34 + 30) + "px";
      body.appendChild(box);
      chart(box, {
        type: "bar",
        data: { labels: ind.map(([k, g]) => `${k} (${g.n})`), datasets: [{ data: ind.map(([, g]) => Math.round(g.v / 1e8)), backgroundColor: C.one, borderRadius: 4, barThickness: 16 }] },
        options: Object.assign(baseOpts("억 달러"), {
          plugins: { legend: { display: false }, tooltip: { callbacks: {
            label: (c) => ` ${fmt(c.parsed.x)}억 달러 (${pctf(ind[c.dataIndex][1].v / f13 * 100)})`,
            afterLabel: (c) => " " + ind[c.dataIndex][1].names.join(", ") } } },
        }),
      });
      const rows = hold.slice().sort((a, b) => b.value_usd - a.value_usd);
      body.appendChild(table([
        { label: "종목", key: "company", cls: "t", f: (v, r) => esc(v) + (r.slug === "etc" ? '<span class="bk-tag old">미분류</span>' : "") },
        { label: "산업군", key: "industry", cls: "t" },
        { label: "세부 업종", key: "sub_industry", cls: "t" },
        { label: "주식 수", key: "shares", f: (v) => fmt(v) },
        { label: "평가액(백만 달러)", key: "value_musd", f: (v) => fmt(v, v < 1 ? 1 : 0) },
        { label: "비중", key: "weight_pct", f: (v) => pctf(v, 2) },
      ], rows));
      note(D.holdings, body);
    }

    // 5. 일본 5대 상사
    {
      const jp = D.japan.rows, items = jp.filter((r) => !r.is_total);
      const { sec, body } = section(5, "일본 5대 상사 지분", D.japan);
      const box = h("div", "bk-chart");
      box.style.height = "230px";
      body.appendChild(box);
      chart(box, {
        type: "bar",
        data: { labels: items.map((r) => r.company), datasets: [
          { label: "취득원가", data: items.map((r) => r.cost_musd), backgroundColor: C.listed, borderRadius: 4, barThickness: 11 },
          { label: "시가", data: items.map((r) => r.market_musd), backgroundColor: C.unlisted, borderRadius: 4, barThickness: 11 },
        ] },
        options: Object.assign(baseOpts("백만 달러"), { plugins: Object.assign(baseOpts("백만 달러").plugins, { legend: { display: true, position: "top", align: "end", labels: { boxWidth: 11, boxHeight: 11, color: C.text } } }) }),
      });
      body.appendChild(table([
        { label: "회사", key: "company", cls: "t" },
        { label: "지분율", key: "ownership_pct", f: (v) => pctf(v) },
        { label: "취득원가", key: "cost_musd", f: (v) => fmt(v) },
        { label: "시가", key: "market_musd", f: (v) => fmt(v) },
        { label: "시가/원가", get: (r) => r.market_musd / r.cost_musd, f: (v) => fmt(v, 2) + "배" },
        { label: "연간 배당", key: "dividend_musd", f: (v) => fmt(v) },
      ], jp));
      body.appendChild(h("div", "pce-note", "단위: 백만 달러"));
      note(D.japan, body);
    }

    // 6. 상사 자원부문
    {
      const { sec, body } = section(6, "일본 상사 이익 중 금속·광물 자원 비중", D.japan_res);
      body.appendChild(table([
        { label: "회사", key: "company", cls: "t" },
        { label: "금속·광물 순이익", key: "mm_profit_bnyen", f: (v) => fmt(v, 1) },
        { label: "전체 순이익", key: "net_profit_bnyen", f: (v) => fmt(v, 1) },
        { label: "비중", key: "share_pct", f: (v) => pctf(v) },
        { label: "주요 권익", key: "interests", cls: "w" },
      ], D.japan_res.rows));
      body.appendChild(h("div", "pce-note", "단위: 십억 엔"));
      note(D.japan_res, body);
    }

    // 7. 비상장 자회사 영업부문
    {
      const subs = D.subs.rows, items = subs.filter((r) => !r.is_total).slice().sort((a, b) => b.pretax_musd - a.pretax_musd);
      const { sec, body } = section(7, "비상장 자회사 영업부문 세전이익", D.subs, staleTag(D, "subs"));
      const box = h("div", "bk-chart tall");
      box.style.height = Math.max(220, items.length * 28 + 30) + "px";
      body.appendChild(box);
      chart(box, {
        type: "bar",
        data: { labels: items.map((r) => r.segment), datasets: [{ data: items.map((r) => r.pretax_musd), backgroundColor: C.one, borderRadius: 4, barThickness: 14 }] },
        options: Object.assign(baseOpts("백만 달러"), { plugins: { legend: { display: false }, tooltip: { callbacks: {
          label: (c) => ` 세전이익 ${fmt(c.parsed.x)}백만 달러 (${pctf(items[c.dataIndex].share_pct)})`,
          afterLabel: (c) => " 매출 " + fmt(items[c.dataIndex].revenue_musd) + "백만 달러" } } } }),
      });
      body.appendChild(table([
        { label: "부문", key: "segment", cls: "t" },
        { label: "업종", key: "industry", cls: "t" },
        { label: "매출", key: "revenue_musd", f: (v) => fmt(v) },
        { label: "세전이익", key: "pretax_musd", f: (v) => fmt(v) },
        { label: "이익 비중", key: "share_pct", f: (v) => pctf(v) },
        { label: "주요 회사", key: "companies", cls: "w" },
      ], subs));
      body.appendChild(h("div", "pce-note", "단위: 백만 달러"));
      note(D.subs, body);
    }
  };
})();
