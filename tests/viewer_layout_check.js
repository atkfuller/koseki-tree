// Appended to a copy of the viewer by tests/test_viewer_layout.py: for every family chip (as
// opened, then fully open) and every person as the top of a fully open chart, count crossing
// lines, overlapping lines, lines running through cards and cards that touch.
(() => {
  const S = window.__S, CW = 148, CH = 196, E = 0.5;
  const res = [];
  const inside = (v, a, b) => v > Math.min(a, b) + E && v < Math.max(a, b) - E;
  const ov = (a1, a2, b1, b2) => Math.min(Math.max(a1, a2), Math.max(b1, b2)) - Math.max(Math.min(a1, a2), Math.min(b1, b2));
  function check(tag) {
    const segs = S.segs, cards = S.cards, bad = [];
    const H = segs.filter(s => Math.abs(s[1] - s[3]) < E), V = segs.filter(s => Math.abs(s[0] - s[2]) < E);
    for (const h of H) for (const v of V)
      if (inside(v[0], h[0], h[2]) && inside(h[1], v[1], v[3])) bad.push(["cross", h, v]);
    for (let i = 0; i < H.length; i++) for (let j = i + 1; j < H.length; j++)
      if (Math.abs(H[i][1] - H[j][1]) < E && ov(H[i][0], H[i][2], H[j][0], H[j][2]) > E) bad.push(["h-overlap", H[i], H[j]]);
    for (let i = 0; i < V.length; i++) for (let j = i + 1; j < V.length; j++)
      if (Math.abs(V[i][0] - V[j][0]) < E && ov(V[i][1], V[i][3], V[j][1], V[j][3]) > E) bad.push(["v-overlap", V[i], V[j]]);
    for (const s of segs) for (const c of cards) {
      const x1 = c.x + 1, x2 = c.x + CW - 1, y1 = c.y + 1, y2 = c.y + CH - 1;
      const vertical = Math.abs(s[0] - s[2]) < E;
      if (ov(s[0], s[2], x1, x2) > 0 && ov(s[1], s[3], y1, y2) > 0 && (vertical ? s[0] > x1 && s[0] < x2 : s[1] > y1 && s[1] < y2))
        bad.push(["through-card", s, c.id]);
    }
    for (let i = 0; i < cards.length; i++) for (let j = i + 1; j < cards.length; j++) {
      const a = cards[i], b = cards[j];
      if (Math.abs(a.y - b.y) < CH && Math.abs(a.x - b.x) < CW + 20) bad.push(["cards-touch", a.id, b.id]);
    }
    res.push({ tag, cards: cards.length, lines: segs.length, problems: bad.length, first: bad.slice(0, 3) });
  }
  for (const c of document.querySelectorAll(".chip")) {
    c.click(); check(c.textContent + " / as opened");
    if (document.querySelector("#all").textContent === "Open all") document.querySelector("#all").click();
    check(c.textContent + " / open all");
  }
  let charts = 0, failing = 0;
  for (const p of window.TREE.people) {
    window.__setRoot(p.id);
    if (document.querySelector("#all").textContent === "Open all") document.querySelector("#all").click();
    check("top " + p.id);
    const r = res.pop();
    charts++;
    if (r.problems) { failing++; res.push(r); }
  }
  res.push({ tag: "every person as top", charts, failing });
  const pre = document.createElement("pre");
  pre.id = "result";
  pre.textContent = JSON.stringify(res);
  document.body.appendChild(pre);
})();
