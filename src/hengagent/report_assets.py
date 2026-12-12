"""Front-end layer for the HTML report: stylesheet, sort behaviour, theme control.

Split out of `report.py` so the markup stays readable and so every colour is
declared in exactly one place. The report has to remain a single offline file,
so there is no webfont, no CDN and no external stylesheet link: system fonts and
hand-written CSS only.

Design notes
------------
* Data-dense dashboard treatment: navy/neutral chrome, one blue accent, and
  green/red reserved exclusively for direction semantics so colour never lies
  about meaning.
* Light and dark are both first-class. Dark follows `prefers-color-scheme` until
  the reader picks a theme with the header control, which then wins.
* Text pairs are chosen for >=4.5:1 contrast in both modes; large numerals and
  borders sit above 3:1.
* Charts inherit colour through `currentColor` from the classes defined here, so
  one drawing renders correctly in both themes.
"""

from __future__ import annotations

CSS = """
/* ---------- tokens ---------- */
:root{
  color-scheme:light;
  --font-sans:-apple-system,BlinkMacSystemFont,"Segoe UI Variable Display","Segoe UI",Roboto,Helvetica,Arial,sans-serif;
  --font-mono:ui-monospace,SFMono-Regular,"SF Mono",Menlo,Consolas,"Liberation Mono",monospace;

  --bg:#f4f6fa; --bg-glass:rgba(244,246,250,.93);
  --surface:#ffffff; --surface-2:#eef2f8; --surface-3:#e4ebf5;
  --ink:#0a1424; --ink-2:#2b3950; --muted:#5a6c88;
  --line:#dde4ee; --line-2:#c6d2e2;

  --primary:#1d4ed8; --primary-2:#2563eb; --on-primary:#ffffff; --primary-soft:rgba(29,78,216,.08);
  --pos:#047857; --pos-bg:#e3f7ee; --pos-ink:#0a5c3f;
  --neg:#c02626; --neg-bg:#fcebeb; --neg-ink:#8c1d18;
  --flat-bg:#eef2f8; --flat-ink:#33415c;
  --warn:#92400e; --warn-bg:#fdf3e2; --warn-line:#f2d9ac;

  --shadow:0 1px 2px rgba(10,20,36,.05),0 10px 26px -18px rgba(10,20,36,.32);
  --hairline:rgba(255,255,255,.85);
  --r-sm:8px; --r:12px; --r-lg:16px;

  --src-lihkg:#7c3aed; --src-naver:#0ea5e9; --src-telegram:#f59e0b; --src-exa:#0d9488;
}

/* dark palette, declared once; applied by system preference or by the toggle */
@media (prefers-color-scheme:dark){
  :root:not([data-theme="light"]){
    color-scheme:dark;
    --bg:#070b12; --bg-glass:rgba(7,11,18,.93);
    --surface:#0e1622; --surface-2:#141e2c; --surface-3:#1b2738;
    --ink:#e9eff8; --ink-2:#c2cfdf; --muted:#94a5bd;
    --line:#1f2c3e; --line-2:#2c3d54;

    --primary:#8fb6ff; --primary-2:#6ba6ff; --on-primary:#071018; --primary-soft:rgba(127,176,255,.12);
    --pos:#4ade80; --pos-bg:rgba(74,222,128,.13); --pos-ink:#86efac;
    --neg:#f87171; --neg-bg:rgba(248,113,113,.14); --neg-ink:#fca5a5;
    --flat-bg:rgba(148,165,189,.14); --flat-ink:#cbd7e6;
    --warn:#fcd34d; --warn-bg:rgba(252,211,77,.12); --warn-line:rgba(252,211,77,.34);

    --shadow:0 1px 2px rgba(0,0,0,.4),0 12px 30px -20px rgba(0,0,0,.9);
    --hairline:rgba(255,255,255,.055);
    --src-lihkg:#a78bfa; --src-naver:#38bdf8; --src-telegram:#fbbf24; --src-exa:#2dd4bf;
  }
}
:root[data-theme="dark"]{
  color-scheme:dark;
  --bg:#070b12; --bg-glass:rgba(7,11,18,.93);
  --surface:#0e1622; --surface-2:#141e2c; --surface-3:#1b2738;
  --ink:#e9eff8; --ink-2:#c2cfdf; --muted:#94a5bd;
  --line:#1f2c3e; --line-2:#2c3d54;

  --primary:#8fb6ff; --primary-2:#6ba6ff; --on-primary:#071018; --primary-soft:rgba(127,176,255,.12);
  --pos:#4ade80; --pos-bg:rgba(74,222,128,.13); --pos-ink:#86efac;
  --neg:#f87171; --neg-bg:rgba(248,113,113,.14); --neg-ink:#fca5a5;
  --flat-bg:rgba(148,165,189,.14); --flat-ink:#cbd7e6;
  --warn:#fcd34d; --warn-bg:rgba(252,211,77,.12); --warn-line:rgba(252,211,77,.34);

  --shadow:0 1px 2px rgba(0,0,0,.4),0 12px 30px -20px rgba(0,0,0,.9);
  --hairline:rgba(255,255,255,.055);
  --src-lihkg:#a78bfa; --src-naver:#38bdf8; --src-telegram:#fbbf24; --src-exa:#2dd4bf;
}

/* ---------- base ---------- */
*{box-sizing:border-box}
html{-webkit-text-size-adjust:100%}
body{
  margin:0;color:var(--ink);background:var(--bg);
  font:14px/1.6 var(--font-sans);
  -webkit-font-smoothing:antialiased;text-rendering:optimizeLegibility;
  background-image:radial-gradient(900px 420px at 8% -10%,var(--primary-soft),transparent 62%);
  background-repeat:no-repeat;
}
.page{max-width:1240px;margin:0 auto;padding:26px 22px 76px;position:relative;z-index:1}
a{color:var(--primary);text-underline-offset:2px}
:focus-visible{outline:2px solid var(--primary);outline-offset:2px;border-radius:var(--r-sm)}
::selection{background:var(--primary-soft)}
code{
  font-family:var(--font-mono);font-size:12px;background:var(--surface-2);
  border:1px solid var(--line);border-radius:6px;padding:1px 5px;color:var(--ink-2)
}
.muted{color:var(--muted)}
.num-soft{color:var(--muted);font-variant-numeric:tabular-nums;font-size:12px}

/* ---------- masthead ---------- */
.masthead{
  display:grid;grid-template-columns:1fr auto;gap:18px;align-items:start;
  padding-bottom:18px;border-bottom:1px solid var(--line-2);margin-bottom:14px
}
.brand{display:flex;gap:14px;align-items:flex-start}
.mark{
  flex:0 0 auto;width:42px;height:42px;border-radius:11px;display:grid;place-items:center;
  background:linear-gradient(150deg,var(--primary),var(--primary-2));
  color:var(--on-primary);font:700 14px/1 var(--font-mono);letter-spacing:.02em;
  box-shadow:0 6px 18px -10px var(--primary);margin-top:2px
}
.eyebrow{
  font:600 10.5px/1 var(--font-mono);letter-spacing:.14em;text-transform:uppercase;
  color:var(--primary);margin-bottom:7px
}
h1{font-size:26px;line-height:1.2;margin:0;letter-spacing:-.028em;font-weight:680}
.sub{color:var(--muted);margin-top:6px;font-size:13px}
.author{text-align:right;font-size:12.5px;line-height:1.65;color:var(--muted);white-space:nowrap}
.author b{color:var(--ink);font-weight:650}
.author .stamp{font-family:var(--font-mono);font-size:11.5px;color:var(--muted)}
.icon-btn{
  margin-top:8px;width:34px;height:34px;padding:0;display:inline-grid;place-items:center;
  border:1px solid var(--line-2);border-radius:9px;background:var(--surface);
  color:var(--ink-2);cursor:pointer
}
.icon-btn svg{width:17px;height:17px;display:block}
.icon-btn:hover{background:var(--surface-2);color:var(--ink)}

/* ---------- section rail ---------- */
.rail{
  position:sticky;top:0;z-index:6;display:flex;gap:4px;align-items:center;
  margin:0 -22px 6px;padding:9px 22px;overflow-x:auto;
  background:var(--bg-glass);backdrop-filter:blur(14px) saturate(180%);
  -webkit-backdrop-filter:blur(14px) saturate(180%);
  border-bottom:1px solid var(--line);scrollbar-width:none
}
.rail::-webkit-scrollbar{display:none}
.rail a{
  flex:0 0 auto;font-size:11.5px;font-weight:600;letter-spacing:.02em;
  color:var(--muted);text-decoration:none;padding:5px 10px;border-radius:999px
}
.rail a:hover{background:var(--surface-2);color:var(--ink)}
.rail .mode{
  margin-left:auto;flex:0 0 auto;font:600 10px/1 var(--font-mono);letter-spacing:.1em;
  text-transform:uppercase;color:var(--primary);background:var(--primary-soft);
  border:1px solid var(--line-2);border-radius:999px;padding:5px 10px
}

/* ---------- banner ---------- */
.banner{
  display:block;
  border:1px solid var(--warn-line);border-left:3px solid var(--warn);
  background:var(--warn-bg);color:var(--warn);
  border-radius:var(--r);padding:11px 15px;margin:16px 0 4px;font-size:12.5px;line-height:1.65
}
.banner b{letter-spacing:.02em}
.banner code{background:transparent;border-color:var(--warn-line);color:inherit}
.banner.live{
  border-color:var(--line-2);border-left-color:var(--primary);
  background:var(--primary-soft);color:var(--ink-2)
}
.banner.live b{color:var(--primary)}

/* ---------- KPI cards ---------- */
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(168px,1fr));gap:10px;margin:18px 0 6px}
.card{
  position:relative;background:var(--surface);border:1px solid var(--line);
  border-radius:var(--r);padding:14px 15px 12px;overflow:hidden;
  box-shadow:var(--shadow),inset 0 1px 0 var(--hairline)
}
.card::before{
  content:"";position:absolute;inset:0 0 auto 0;height:2px;
  background:linear-gradient(90deg,var(--primary),transparent 78%);opacity:.9
}
.card .label{
  font:600 10px/1.3 var(--font-mono);letter-spacing:.1em;text-transform:uppercase;
  color:var(--muted)
}
.card .value{
  font-size:25px;font-weight:680;letter-spacing:-.03em;margin-top:6px;
  font-variant-numeric:tabular-nums;line-height:1.1
}
.card .hint{color:var(--muted);font-size:11.5px;margin-top:5px;line-height:1.45}
.card.good .value{color:var(--pos)}
.card.bad .value{color:var(--neg)}

/* ---------- sections ---------- */
.sec{
  display:flex;align-items:center;gap:12px;flex-wrap:wrap;
  margin:44px 0 10px;padding-top:16px;border-top:1px solid var(--line);
  scroll-margin-top:64px
}
.sec .n{
  font:600 10.5px/1 var(--font-mono);letter-spacing:.08em;color:var(--primary);
  background:var(--primary-soft);border:1px solid var(--line-2);
  border-radius:6px;padding:5px 6px
}
.sec h2{margin:0;font-size:19px;letter-spacing:-.022em;font-weight:660}
.tag{
  margin-left:auto;font:600 10px/1 var(--font-mono);letter-spacing:.09em;text-transform:uppercase;
  color:var(--muted);border:1px solid var(--line-2);border-radius:999px;padding:5px 9px;
  background:var(--surface)
}
h3{font-size:13.5px;margin:22px 0 8px;letter-spacing:-.01em;color:var(--ink-2);font-weight:640}
p.lede{color:var(--muted);margin:0 0 14px;max-width:92ch;font-size:13px}
.legend{display:flex;gap:14px;flex-wrap:wrap;font-size:11.5px;color:var(--muted);margin:0 0 10px}
.legend b{color:var(--ink-2);font-weight:600}

/* ---------- tables ---------- */
.tbl-wrap{
  background:var(--surface);border:1px solid var(--line);border-radius:var(--r);
  box-shadow:var(--shadow),inset 0 1px 0 var(--hairline);overflow:auto
}
.tbl-wrap>table{border:0;border-radius:0;box-shadow:none;background:transparent}
table{
  width:100%;border-collapse:collapse;background:var(--surface);
  border:1px solid var(--line);border-radius:var(--r);overflow:hidden;
  box-shadow:var(--shadow),inset 0 1px 0 var(--hairline);font-size:13px
}
th,td{padding:9px 12px;text-align:left;border-bottom:1px solid var(--line);vertical-align:middle}
th{
  font:600 10px/1.4 var(--font-mono);letter-spacing:.09em;text-transform:uppercase;
  color:var(--muted);background:var(--surface-2);white-space:nowrap;
  border-bottom:1px solid var(--line-2)
}
tr:last-child td{border-bottom:0}
tbody tr:hover{background:var(--surface-2)}
td.num,th.num{text-align:right;font-variant-numeric:tabular-nums}
.ticker{font-weight:650;font-family:var(--font-mono);font-size:12.5px;letter-spacing:-.01em}
.name{color:var(--muted);font-size:11.5px;line-height:1.4}

/* ---------- badges ---------- */
.badge{
  display:inline-block;padding:2px 8px;border-radius:6px;font-size:11px;font-weight:640;
  white-space:nowrap;letter-spacing:.01em;border:1px solid transparent
}
.up,.long{background:var(--pos-bg);color:var(--pos-ink);border-color:var(--pos-bg)}
.down,.short{background:var(--neg-bg);color:var(--neg-ink);border-color:var(--neg-bg)}
.flat{background:var(--flat-bg);color:var(--flat-ink);border-color:var(--line)}
.pos{color:var(--pos)}
.neg{color:var(--neg)}

/* ---------- micro charts ---------- */
.spark{display:block}
.spark.c-pos{color:var(--pos)}
.spark.c-neg{color:var(--neg)}
.sentbar{
  position:relative;display:inline-block;vertical-align:middle;width:86px;min-width:86px;
  height:8px;border-radius:4px;background:var(--surface-3);overflow:hidden
}
.sentbar::after{
  content:"";position:absolute;left:50%;top:0;bottom:0;width:1px;
  background:var(--line-2);transform:translateX(-.5px);z-index:0
}
.sentbar i{position:absolute;top:0;bottom:0;border-radius:4px;z-index:1}
.gauge{
  position:relative;display:inline-block;vertical-align:middle;height:7px;
  border-radius:4px;background:var(--surface-3);overflow:hidden
}
.gauge i{position:absolute;top:0;bottom:0;left:0;border-radius:4px}
.fill-pos{background:var(--pos)}
.fill-neg{background:var(--neg)}
.fill-neutral{background:var(--muted)}
.ci{
  position:relative;display:inline-block;vertical-align:middle;height:7px;
  border-radius:4px;background:var(--surface-3);overflow:visible
}
.ci i{position:absolute;top:0;bottom:0;background:var(--muted);opacity:.5;border-radius:4px}
.ci b{position:absolute;top:-3px;width:2px;height:13px;border-radius:1px;background:var(--ink)}
.c-pos{color:var(--pos)}
.c-neg{color:var(--neg)}
.c-ink{color:var(--ink)}
.c-grid{color:var(--line)}
.c-axis{color:var(--muted)}
.c-accent{color:var(--primary-2)}
.c-neutral{color:var(--muted)}

/* ---------- panels ---------- */
.grid2{display:grid;grid-template-columns:1fr 1fr;gap:14px;align-items:start}
.grid3{display:grid;grid-template-columns:repeat(auto-fit,minmax(288px,1fr));gap:14px;align-items:start}
.panel{
  background:var(--surface);border:1px solid var(--line);border-radius:var(--r);
  padding:15px 17px;box-shadow:var(--shadow),inset 0 1px 0 var(--hairline)
}
.panel h3{margin-top:0}
.panel p{margin:0 0 10px}

/* confusion matrix */
.cm{display:grid;grid-template-columns:88px 1fr 1fr;gap:6px;font-size:12px}
.cm-head{
  display:flex;align-items:center;font:600 9.5px/1.3 var(--font-mono);
  letter-spacing:.08em;text-transform:uppercase;color:var(--muted)
}
.cm-cell{border-radius:var(--r-sm);padding:10px 12px;border:1px solid var(--line)}
.cm-good{background:var(--pos-bg);border-color:transparent}
.cm-bad{background:var(--neg-bg);border-color:transparent}
.cm-n{font-size:20px;font-weight:700;line-height:1.1;font-variant-numeric:tabular-nums}
.cm-l{font-size:10.5px;color:var(--ink-2);margin-top:2px}
.cm-p{font-size:10px;color:var(--muted);font-variant-numeric:tabular-nums}

/* coverage + importance bars */
.cov{display:flex;flex-direction:column;gap:8px;margin:8px 0 4px}
.cov-row{display:grid;grid-template-columns:122px 1fr 54px;gap:10px;align-items:center;font-size:12px}
.cov-label{color:var(--ink-2);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.cov-track{height:9px;background:var(--surface-2);border-radius:5px;overflow:hidden}
.cov-track i{display:block;height:100%;border-radius:5px}
.cov-track i.src-lihkg{background:var(--src-lihkg)}
.cov-track i.src-naver{background:var(--src-naver)}
.cov-track i.src-telegram{background:var(--src-telegram)}
.cov-track i.src-exa{background:var(--src-exa)}
.cov-n{text-align:right;font-variant-numeric:tabular-nums;color:var(--ink-2)}
.imp{display:flex;flex-direction:column;gap:6px}
.imp-row{display:grid;grid-template-columns:146px 1fr 58px;gap:9px;align-items:center;font-size:12px}
.imp-row code{font-size:11px;padding:1px 4px}
.imp-track{position:relative;height:8px;background:var(--surface-2);border-radius:4px}
.imp-track::after{
  content:"";position:absolute;left:50%;top:-2px;bottom:-2px;width:1px;
  background:var(--line-2);transform:translateX(-.5px)
}
.imp-track i{position:absolute;top:0;bottom:0;border-radius:3px;min-width:2px}
.imp-n{text-align:right;font-variant-numeric:tabular-nums;color:var(--ink-2);font-size:11.5px}

/* ---------- checks / notes ---------- */
.checks{display:flex;flex-wrap:wrap;gap:7px;margin:11px 0 0}
.check{
  font-size:11.5px;border:1px solid var(--line-2);background:var(--surface);
  border-radius:999px;padding:3px 10px;color:var(--ink-2)
}
.check.ok{border-color:transparent;background:var(--pos-bg);color:var(--pos-ink);font-weight:600}
.check.warn{border-color:var(--warn-line);background:var(--warn-bg);color:var(--warn)}
.note{
  background:var(--surface);border:1px solid var(--line);border-left:3px solid var(--primary);
  border-radius:var(--r-sm);padding:14px 18px;margin-top:16px;color:var(--ink-2);font-size:12.5px
}
.note b{color:var(--ink)}
.note ul{margin:7px 0 0 18px;padding:0}
.note li{margin:5px 0}
.method{
  background:var(--surface);border:1px solid var(--line);border-radius:var(--r);
  padding:16px 20px;box-shadow:var(--shadow),inset 0 1px 0 var(--hairline)
}
.method ol{margin:8px 0 0 18px;padding:0;color:var(--ink-2);font-size:12.5px}
.method li{margin:6px 0}
.method b{color:var(--ink)}

/* ---------- controls ---------- */
.toolbar{display:flex;gap:6px;align-items:center;margin:0 0 10px;flex-wrap:wrap}
.toolbar span{font-size:11.5px;color:var(--muted)}
button{
  font:inherit;font-size:11.5px;font-weight:600;padding:4px 11px;border-radius:999px;
  border:1px solid var(--line-2);background:var(--surface);color:var(--ink-2);cursor:pointer
}
button:hover{background:var(--surface-2);color:var(--ink)}
button[aria-pressed="true"]:not(.icon-btn){background:var(--ink);color:var(--bg);border-color:var(--ink)}
.icon-btn[aria-pressed="true"]{border-color:var(--primary);color:var(--primary)}

/* ---------- footer ---------- */
footer{
  margin-top:48px;border-top:1px solid var(--line);padding-top:16px;color:var(--muted);
  font-size:12px;display:flex;justify-content:space-between;gap:12px;flex-wrap:wrap
}
footer b{color:var(--ink)}

/* ---------- watermark legibility in dark mode ---------- */
/* The watermark injects its own light-theme ink; re-tint it on dark surfaces so
   the author mark stays visible instead of sinking into the background. */
@media (prefers-color-scheme:dark){
  :root:not([data-theme="light"]) .wm{color:rgba(233,239,248,.038)}
  :root:not([data-theme="light"]) .wmv text{fill:#e9eff8;fill-opacity:.026}
}
:root[data-theme="dark"] .wm{color:rgba(233,239,248,.038)}
:root[data-theme="dark"] .wmv text{fill:#e9eff8;fill-opacity:.026}

/* ---------- responsive ---------- */
@media (max-width:900px){
  .grid2{grid-template-columns:1fr}
  .masthead{grid-template-columns:1fr}
  .author{text-align:left;white-space:normal}
  .author .icon-btn{float:right;margin-top:0}
  h1{font-size:22px}
  .cov-row{grid-template-columns:96px 1fr 46px}
  .imp-row{grid-template-columns:112px 1fr 52px}
}
@media (max-width:640px){
  .page{padding:20px 16px 56px}
  .rail{margin:0 -16px 6px;padding:8px 16px}
  .rail .mode{display:none}
  .cards{grid-template-columns:1fr 1fr;gap:8px}
  .card .value{font-size:22px}
  .sec{margin:34px 0 8px}
  .sec h2{font-size:17px}
  .sec .tag{display:none}
}

/* ---------- motion ---------- */
@media (prefers-reduced-motion:no-preference){
  button,.rail a,.icon-btn,.card,tbody tr{transition:background-color .16s ease,color .16s ease,border-color .16s ease}
  .page{animation:rise .4s cubic-bezier(.2,.7,.3,1) both}
  @keyframes rise{from{opacity:0;transform:translateY(6px)}to{opacity:1;transform:none}}
  /* one choreographed entrance, not per-element noise */
  .cards .card{animation:cardin .46s cubic-bezier(.2,.7,.3,1) both}
  .cards .card:nth-child(2){animation-delay:.035s}
  .cards .card:nth-child(3){animation-delay:.07s}
  .cards .card:nth-child(4){animation-delay:.105s}
  .cards .card:nth-child(5){animation-delay:.14s}
  .cards .card:nth-child(6){animation-delay:.175s}
  .cards .card:nth-child(7){animation-delay:.21s}
  .cards .card:nth-child(8){animation-delay:.245s}
  .cards .card:nth-child(9){animation-delay:.28s}
  @keyframes cardin{from{opacity:0;transform:translateY(8px)}to{opacity:1;transform:none}}
}

/* ---------- print ---------- */
@media print{
  :root{
    color-scheme:light;
    --bg:#fff;--surface:#fff;--surface-2:#f6f8fb;--surface-3:#eef2f8;
    --ink:#0a1424;--ink-2:#2b3950;--muted:#5a6c88;--line:#dde4ee;--line-2:#c6d2e2;
    --primary:#1d4ed8;--primary-soft:rgba(29,78,216,.07);
    --pos:#047857;--pos-bg:#e3f7ee;--pos-ink:#0a5c3f;
    --neg:#c02626;--neg-bg:#fcebeb;--neg-ink:#8c1d18;
    --flat-bg:#eef2f8;--flat-ink:#33415c;
    --warn:#92400e;--warn-bg:#fdf3e2;--warn-line:#f2d9ac;
    --shadow:none
  }
  body{background:#fff;background-image:none}
  .page{max-width:none;padding:0}
  .rail,.toolbar,.icon-btn,button{display:none!important}
  .card,.panel,table,.method,.note{break-inside:avoid;box-shadow:none}
  .sec{break-after:avoid}
  thead{display:table-header-group}
}
"""

SORT_JS = """
(function(){
  function sortTable(id,key,dir){
    var table=document.getElementById(id);
    if(!table)return;
    var body=table.tBodies[0];
    if(!body)return;
    var rows=Array.prototype.slice.call(body.rows);
    rows.sort(function(a,b){
      var av=parseFloat(a.getAttribute("data-"+key));
      var bv=parseFloat(b.getAttribute("data-"+key));
      if(isNaN(av))av=0;
      if(isNaN(bv))bv=0;
      if(av===bv){
        var as=a.getAttribute("data-symbol")||"";
        var bs=b.getAttribute("data-symbol")||"";
        return as<bs?-1:as>bs?1:0;
      }
      return dir*(bv-av);
    });
    rows.forEach(function(row){body.appendChild(row);});
    var group=table.closest("[data-table-group]");
    if(group){
      Array.prototype.forEach.call(group.querySelectorAll("button"),function(btn){
        var on=btn.getAttribute("data-key")===key&&btn.getAttribute("data-dir")===String(dir);
        btn.setAttribute("aria-pressed",on?"true":"false");
      });
      var live=group.querySelector("[data-live]");
      if(live)live.textContent="sorted by "+key+", "+rows.length+" assets";
    }
  }
  function boot(){
    Array.prototype.forEach.call(document.querySelectorAll("[data-table-group]"),function(group){
      var table=group.querySelector("table");
      if(table)sortTable(table.id,"mentions",-1);
    });
  }
  document.addEventListener("click",function(event){
    var btn=event.target.closest?event.target.closest("button[data-key]"):null;
    if(!btn)return;
    var group=btn.closest("[data-table-group]");
    if(!group)return;
    var table=group.querySelector("table");
    if(!table)return;
    var dir=parseInt(btn.getAttribute("data-dir"),10);
    if(isNaN(dir))dir=-1;
    sortTable(table.id,btn.getAttribute("data-key"),dir);
  });
  if(document.readyState==="loading")document.addEventListener("DOMContentLoaded",boot);
  else boot();
})();
"""

THEME_JS = """
(function(){
  var root=document.documentElement,KEY="cwt-theme";
  try{var saved=localStorage.getItem(KEY);if(saved)root.setAttribute("data-theme",saved);}catch(e){}
  function current(){
    var explicit=root.getAttribute("data-theme");
    if(explicit)return explicit;
    try{return matchMedia("(prefers-color-scheme: dark)").matches?"dark":"light";}catch(e){return "light";}
  }
  function paint(){
    var btn=document.getElementById("theme-toggle");
    if(!btn)return;
    var dark=current()==="dark";
    btn.setAttribute("aria-pressed",dark?"true":"false");
    btn.setAttribute("title",dark?"Switch to light theme":"Switch to dark theme");
    btn.setAttribute("aria-label",dark?"Switch to light theme":"Switch to dark theme");
  }
  document.addEventListener("click",function(event){
    var btn=event.target.closest?event.target.closest("#theme-toggle"):null;
    if(!btn)return;
    var next=current()==="dark"?"light":"dark";
    root.setAttribute("data-theme",next);
    try{localStorage.setItem(KEY,next);}catch(e){}
    paint();
  });
  try{
    var mq=matchMedia("(prefers-color-scheme: dark)");
    if(mq.addEventListener)mq.addEventListener("change",paint);
    else if(mq.addListener)mq.addListener(paint);
  }catch(e){}
  paint();
  document.addEventListener("DOMContentLoaded",paint);
})();
"""
