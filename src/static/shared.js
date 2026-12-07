// Shared by app.html (classic tabs) and wizard.html (wizard). Plain script: everything is global.
// Pages using it declare `let errors = {}` (excReason reads it) and the #outs / #out-view / #out-date boxes.
const $ = id => document.getElementById(id);
const VERSION = "2.0.10";  // bump on every change + CHANGELOG.md
const STATUS = { approved:"מאושר", corrected:"תוקן", unclear:"דרוש בדיקה ידנית", re_extract:"חילוץ מחדש" };
const KEY = new Set(["debtor_id","debt_amount"]);  // most important: on top, highlighted on the scan
const FIELDS = [
  ["debtor_id","ת.ז. חייב"], ["debt_amount","יתרת החוב (ספרות)"],
  ["doc_type","סוג מסמך"], ["case_number","מספר תיק"], ["debtor_name","שם החייב"],
  ["creditor","זוכה"], ["case_type","סוג תיק"],
  ["debt_amount_words_text","סכום במילים (טקסט)"], ["debt_amount_words","סכום במילים (מספר)"],
  ["debt_amount_text_layer","סכום בשכבת הטקסט"], ["monthly_alimony","מזונות חודשיים"],
  ["doc_date","תאריך המסמך"], ["received_date","תאריך קבלה"], ["reply_deadline","מועד למענה"],
  ["is_resend","משלוח חוזר"], ["addressee","נמען"], ["is_signed","חתום"], ["is_handwritten","כתב יד"], ["bureau_address","לשכה"],
];
const BOOL = new Set(["is_resend","is_signed","is_handwritten"]);
const DOC_TYPES = ["order","cancellation","internal_note","general_notice","summary_list","unreadable"];

async function api(path, body) {
  const opt = body === undefined ? {} :
    { method:"POST", headers:{ "Content-Type":"application/json", "X-Requested-With":"gui" }, body:JSON.stringify(body) };
  const r = await fetch(path, opt);
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(data.error || r.statusText);
  return data;
}
function el(tag, attrs = {}, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "class") e.className = v; else if (k.startsWith("on")) e[k] = v; else e.setAttribute(k, v);
  }
  for (const k of kids) if (k != null) e.append(k);
  return e;
}
function msg(id, text, bad = false) { $(id).textContent = text; $(id).className = "msg" + (bad ? " bad" : ""); }

function renderScan(r, scan = $("scan")) {
  const ext = (r.scan_path.split(".").pop() || "").toLowerCase(), src = `/file?row=${encodeURIComponent(r.row_id)}`;
  if (!r.scan_path) return scan.replaceChildren(el("div", { class:"empty" }, "אין קובץ סרוק לשורה זו"));
  if (["pdf", "png", "jpg", "jpeg"].includes(ext)) {  // server draws the ת.ז / יתרת החוב boxes on the page
    const note = el("div", { class:"hl-note" }, "טוען…"), img = el("img", { alt:r.source_file, title:"לחצו לפתיחת הקובץ המקורי" });
    img.onclick = () => window.open(ext === "pdf" ? `${src}#page=${r.page}` : src);
    scan.replaceChildren(note, img);
    fetch(`/scan?row=${encodeURIComponent(r.row_id)}`).then(async x => {
      if (!x.ok) return note.textContent = "הקובץ לא נמצא";
      const how = JSON.parse(x.headers.get("X-Highlight") || "{}"), names = { debtor_id:"ת.ז", debt_amount:"יתרת החוב" };
      img.src = URL.createObjectURL(await x.blob());
      note.textContent = "מסומן בצהוב: " + Object.entries(names).map(([f, n]) =>
        `${n} – ${{ text:"מיקום מדויק", claude:"מיקום משוער" }[how[f]] || "לא נמצא בעמוד"}`).join(" · ");
    });
    return;
  }
  const pre = el("pre", {}, "טוען…"); scan.replaceChildren(pre);
  fetch(src).then(x => x.ok ? x.text() : "הקובץ לא נמצא").then(t => pre.textContent = t);
}

// approved/corrected/unreadable row whose saved values fail the checks -> will be an exception
function isError(r) { return errors[r.row_id] && (r.status === "approved" || r.status === "corrected" || r.doc_type === "unreadable"); }
function excReason(r) {  // why a row will NOT be calculated; "" = it will (reads the page's global `errors`)
  if (!r.status) return "עדיין לא אושר";
  if (r.status === "unclear") return "סומן 'לא ברור'";
  if (r.status === "re_extract") return "ממתין לחילוץ מחדש";
  return errors[r.row_id] || "";
}

// cancellation rows: the server says what approving does (r.info = {level, text}); green = closes the case
function infoBox(r) {
  if (!r.info) return null;
  const ok = r.info.level === "ok";
  return el("div", { style:`padding:8px;border-radius:6px;margin-bottom:8px;border:1px solid ${ok ? "#a6e3c1" : "#f5d76e"};background:${ok ? "#ecfdf3" : "#fff8db"};color:${ok ? "#1a7f4b" : "#b54708"}` },
    (ok ? "ℹ " : "⚠ ") + r.info.text);
}

function chime() {  // short two-note sound, no audio file needed
  try {
    const ctx = new AudioContext();
    [[660, 0], [880, .15]].forEach(([f, t]) => {
      const o = ctx.createOscillator(), g = ctx.createGain();
      o.frequency.value = f; o.connect(g); g.connect(ctx.destination);
      g.gain.setValueAtTime(.2, ctx.currentTime + t); g.gain.exponentialRampToValueAtTime(.001, ctx.currentTime + t + .4);
      o.start(ctx.currentTime + t); o.stop(ctx.currentTime + t + .4);
    });
  } catch {}
}
function progress(files, units, done) {
  // files done = every unit of the file came back; redo has no "files" event, so it counts pages only
  const perFile = {}; units.forEach(u => perFile[u.file] = (perFile[u.file] || 0) + 1);
  const pages = units.length, pageTotal = units.at(-1)?.total ?? files?.total_units ?? 0;
  let label, value, max;
  if (files) {
    max = files.files.length;
    value = files.files.filter(f => (perFile[f.file] || 0) >= f.units).length;
    label = `${value} מתוך ${max} קבצים הושלמו · ${pages}/${pageTotal} עמודים`;
  } else { max = pageTotal; value = pages; label = `${pages} מתוך ${pageTotal} עמודים הושלמו`; }
  return el("div", { class:"prog" + (done ? " done" : "") },
    el("div", {}, done ? "✓ " + label : label), el("progress", { max:max || 1, value }));
}
function table(head, body, cls = "") {
  return el("table", { class:"t " + cls }, el("thead", {}, el("tr", {}, ...head.map(h => el("th", {}, h)))),
    el("tbody", {}, ...body.map(r => el("tr", {}, ...r.map((c, i) =>
      el("td", cls && i === r.length - 1 ? { class:"flags" } : {}, String(c ?? "")))))));
}

// ---- outputs
const OUT_INFO = {
  "summary.md": ["📋 סיכום הריצה", "מה חושב, כמה טיוטות, יתרות אחרי הריצה"],
  "exceptions.md": ["⚠ דוח חריגים", "מה דורש טיפול ידני + שאלות פתוחות"],
  "עיקולים_פעילים.csv": ["📄 עיקולים_פעילים.csv", "רשימת העיקולים המעודכנת"],
  "עובדים.csv": ["📄 עובדים.csv", "העובדים + הניכוי החודשי שלהם"],
};
async function loadOutputs() {
  const names = await api("/api/outputs"), box = $("outs");
  if (!names.length) { $("out-date").textContent = ""; return box.replaceChildren(el("div", { class:"msg" }, "עוד לא הייתה ריצה. לחצו \"הפעל עיבוד\".")); }
  const btn = n => el("button", { "data-name":n, onclick:() => viewOutput(n) }, ...(n.startsWith("emails/")
    ? ["✉ תיק " + n.slice(7, -3)] : [OUT_INFO[n]?.[0] || n, el("small", {}, OUT_INFO[n]?.[1] || "")]));
  const mails = names.filter(n => n.startsWith("emails/")), csvs = names.filter(n => n.endsWith(".csv"));
  box.replaceChildren(el("button", { onclick:() => openFile("") }, "📁 פתח את תיקיית הפלט"), el("h4", {}, "דוחות"), ...names.filter(n => n.endsWith(".md") && !n.startsWith("emails/")).map(btn),
    el("h4", {}, `טיוטות תשובה ללשכה (${mails.length}) – לבדוק ולשלוח ידנית`), ...(mails.length ? [...mails.map(btn), el("button", { onclick:() => openFile("emails") }, "📁 פתח את תיקיית הטיוטות")] : [el("div", { class:"msg" }, "אין")]),
    ...(csvs.length ? [el("h4", {}, "קבצי נתונים מעודכנים"), ...csvs.map(btn)] : []));
  if ($("out-view").hidden) viewOutput(names[0]);
}
async function viewOutput(name) {
  document.querySelectorAll("#outs button").forEach(b => b.classList.toggle("on", b.dataset.name === name));
  const r = await fetch("/output?name=" + encodeURIComponent(name)), view = $("out-view");
  view.hidden = false; view.classList.toggle("csv", name.endsWith(".csv"));
  if (!r.ok) return view.replaceChildren("הקובץ לא נמצא");
  const bar = el("div", { class:"open-bar" }, el("button", { onclick:() => openFile(name) }, "📂 פתח את הקובץ"));
  const text = (await r.text()).replace(/^﻿/, "");
  if (name === "summary.md") $("out-date").textContent = "· " + (text.match(/תאריך ריצה: ([\d.]+)/)?.[0] || "");
  if (name.endsWith(".csv")) { const [head, ...body] = csv(text); return view.replaceChildren(bar, table(head, body)); }
  view.replaceChildren(bar, ...md(text));
}
function openFile(name) {  // opens in the default Windows app; "" = output folder
  api("/api/open", { name }).catch(e => alert("לא ניתן לפתוח: " + e.message));
}
function csv(text) {  // RFC-4180-ish: quotes, "" escapes, commas/newlines inside quotes
  const out = [[""]]; let q = false;
  for (let i = 0; i < text.length; i++) {
    const c = text[i], row = out.at(-1);
    if (q) { if (c === '"' && text[i + 1] === '"') { row[row.length - 1] += c; i++; } else if (c === '"') q = false; else row[row.length - 1] += c; }
    else if (c === '"') q = true; else if (c === ",") row.push(""); else if (c === "\n") out.push([""]); else if (c !== "\r") row[row.length - 1] += c;
  }
  return out.filter(r => r.join(""));
}
// ponytail: tiny markdown subset (#, |table|, >, -, 1., ---, **b**, `code`) – only what outputs.py writes
function inline(s) {
  const out = [], re = /\*\*(.+?)\*\*|`(.+?)`/g; let i = 0, m;
  while ((m = re.exec(s))) { out.push(s.slice(i, m.index), m[1] != null ? el("b", {}, m[1]) : el("code", { dir:"auto" }, m[2])); i = re.lastIndex; }
  out.push(s.slice(i)); return out;
}
function md(text) {
  const lines = text.split(/\r?\n/), out = [];
  for (let i = 0; i < lines.length; i++) {
    const l = lines[i].trimEnd(), h = l.match(/^(#{1,3}) (.*)/), li = l.match(/^(?:- |\d+\. )(.*)/);
    if (l.startsWith("|")) {
      const t = []; while (i < lines.length && lines[i].startsWith("|")) t.push(lines[i++].trim().slice(1, -1).split("|").map(c => c.trim()));
      i--; const [head, , ...body] = t;
      out.push(el("table", { class:"t" }, el("thead", {}, el("tr", {}, ...head.map(c => el("th", {}, ...inline(c))))),
        el("tbody", {}, ...body.map(r => el("tr", {}, ...r.map(c => el("td", {}, ...inline(c))))))));
    } else if (h) out.push(el("h" + h[1].length, {}, ...inline(h[2])));
    else if (l.startsWith(">")) out.push(el("div", { class:"warn" }, ...inline(l.replace(/^>\s*/, ""))));
    else if (li) {
      const tag = /^\d/.test(l) ? "ol" : "ul", last = out.at(-1);
      const list = last?.tagName === tag.toUpperCase() ? last : (out.push(el(tag)), out.at(-1));
      list.append(el("li", {}, ...inline(li[1])));
    } else if (l === "---") out.push(el("hr"));
    else if (/^_.*_$/.test(l)) out.push(el("p", {}, el("i", {}, l.slice(1, -1))));
    else if (l) out.push(el("p", {}, ...inline(l)));
  }
  return out;
}
