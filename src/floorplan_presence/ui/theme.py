"""Look and feel.

The plan is the product, drawn like an architect's sheet. Around it: plain
lists with hairline dividers, one accent colour that only ever means
"someone is here", ink for everything else. Light and dark.
"""

HEAD = """
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Instrument+Sans:wght@400;500;600;700&display=swap" rel="stylesheet">
<link href="https://fonts.googleapis.com/css2?family=Material+Symbols+Outlined:opsz,wght,FILL,GRAD@20..24,400,0,0&display=block" rel="stylesheet">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-status-bar-style" content="default">
<meta name="apple-mobile-web-app-title" content="Floorplan">
"""

# Dragging handles on the plan, with mouse or finger. Sends plan-pixel
# coordinates to Python as a "fp_drag" event, a few times per frame at most.
DRAG_JS = """
<script>
(() => {
  let drag = null;
  const toSvg = (svg, e) => {
    const p = svg.createSVGPoint(); p.x = e.clientX; p.y = e.clientY;
    const q = p.matrixTransform(svg.getScreenCTM().inverse()); return [q.x, q.y];
  };
  document.addEventListener('pointerdown', (e) => {
    const h = e.target.closest && e.target.closest('[data-drag]');
    if (!h) return;
    e.preventDefault(); e.stopPropagation();
    drag = { id: h.dataset.drag, svg: h.ownerSVGElement, h, last: 0, start: toSvg(h.ownerSVGElement, e) };
    document.body.classList.add('fp-dragging');
  }, true);
  document.addEventListener('pointermove', (e) => {
    if (!drag) return;
    e.preventDefault();
    const [x, y] = toSvg(drag.svg, e);
    const [sx, sy] = drag.start;
    drag.h.setAttribute('transform', `translate(${x - sx} ${y - sy})`);
    const now = performance.now();
    if (now - drag.last > 45) { drag.last = now; emitEvent('fp_drag', { id: drag.id, x, y, sx, sy, phase: 'move' }); }
  }, { passive: false });
  const end = (e) => {
    if (!drag) return;
    const [x, y] = toSvg(drag.svg, e);
    const [sx, sy] = drag.start;
    emitEvent('fp_drag', { id: drag.id, x, y, sx, sy, phase: 'end' });
    drag = null; document.body.classList.remove('fp-dragging');
  };
  document.addEventListener('pointerup', end);
  document.addEventListener('pointercancel', end);
})();
</script>
"""

CSS = r"""
:root{
  --paper:#f5f5f1; --plan:#ffffff; --ink:#17191c; --ink2:#62676e; --ink3:#9a9ea4; --rule:#e3e3dd; --wall:#17191c;
  --accent:#ee4a1f; --accent-ink:#c2380f; --ok:#2c7a4b; --bad:#c0362c; --field:#ececE6;
  --font:"Instrument Sans",-apple-system,BlinkMacSystemFont,"Helvetica Neue",Arial,sans-serif;
}
body.body--dark{
  --paper:#111315; --plan:#181b1e; --ink:#ecece8; --ink2:#a1a6ac; --ink3:#6c7177; --rule:#2a2e32; --wall:#ecece8;
  --accent:#ff6a3d; --accent-ink:#ff8a64; --ok:#5cc489; --bad:#ff6b5e; --field:#22262a;
}
html,body{height:100%}
body{margin:0;background:var(--paper);color:var(--ink);font-family:var(--font);font-size:16px;line-height:1.45;
  -webkit-font-smoothing:antialiased;font-feature-settings:"tnum" 1}
.nicegui-content{padding:0;gap:0;align-items:stretch}
.q-field__native,.q-field__input,.q-item,.q-menu{font-family:var(--font)}
.mi{font-family:"Material Symbols Outlined";font-size:22px;line-height:1;font-weight:400;font-style:normal;display:inline-block;user-select:none}

/* frame */
.frame{width:100%;display:grid;grid-template-columns:minmax(0,1fr) 400px;height:100vh;height:100dvh}
.planside{display:flex;flex-direction:column;min-width:0;padding:22px 28px;gap:14px;overflow:hidden}
.panel{border-left:1px solid var(--rule);background:var(--paper);display:flex;flex-direction:column;min-height:0}
.panel-body{flex:1;overflow-y:auto;padding:4px 24px 40px}

.head{display:flex;align-items:flex-start;justify-content:space-between;gap:12px}
.home{font-size:26px;font-weight:600;letter-spacing:-.015em;line-height:1.1}
.summary{font-size:16px;color:var(--ink2);margin-top:4px}
.summary b{color:var(--accent-ink);font-weight:600}

.sheet{position:relative;flex:1;min-height:0;display:flex;align-items:center;justify-content:center;
  background:var(--plan);border:1px solid var(--rule);border-radius:6px}
.sheet{container-type:size}
.sheet .fp-plan{width:min(100cqw - 32px, (100cqh - 32px) * var(--ratio))}
.fp-plan svg text{font-family:var(--font)}
.fp-plan svg .room{font-size:24px;font-weight:600;fill:var(--ink)}
.fp-plan svg .area{font-size:19px;fill:var(--ink2)}
.fp-plan svg .zone{font-size:20px;font-weight:600;fill:var(--accent-ink);paint-order:stroke;stroke:var(--plan);stroke-width:6px}
.fp-plan svg .dim{font-size:19px;fill:var(--ink2);paint-order:stroke;stroke:var(--plan);stroke-width:8px}
.fp-plan svg .spot{font-size:17px;font-weight:700;fill:var(--plan)}
.fp-handle{cursor:grab;touch-action:none}
body.fp-dragging,body.fp-dragging *{cursor:grabbing !important;user-select:none}
.fp-person{transition:transform .12s linear}

.drawbar{position:absolute;left:12px;right:12px;bottom:12px;display:flex;align-items:center;gap:10px;flex-wrap:wrap;
  background:var(--ink);color:var(--plan);border-radius:8px;padding:10px 12px;font-size:15px}
.drawbar .grow{flex:1;min-width:160px}
.drawbar .btn{background:transparent;color:var(--plan);border-color:color-mix(in srgb,var(--plan) 40%,transparent)}
.drawbar .btn.primary{background:var(--plan);color:var(--ink);border-color:var(--plan)}

/* tabs */
.tabs{display:flex;gap:22px;padding:18px 24px 0;border-bottom:1px solid var(--rule);flex:none}
.tab{padding:6px 0 12px;font-size:15px;font-weight:500;color:var(--ink2);cursor:pointer;border-bottom:2px solid transparent;
  margin-bottom:-1px;display:flex;align-items:center;gap:6px;user-select:none}
.tab .mi{display:none;font-size:22px}
.tab.on{color:var(--ink);border-bottom-color:var(--ink)}
.tab .badge{font-size:12px;font-weight:600;color:var(--plan);background:var(--accent);border-radius:9px;padding:0 6px;line-height:18px}

/* panel content */
.h2{font-size:21px;font-weight:600;letter-spacing:-.01em;margin:22px 0 4px;line-height:1.2}
.h3{font-size:13px;font-weight:600;color:var(--ink2);margin:26px 0 2px}
.lead{font-size:17px;line-height:1.4;margin:20px 0 6px}
.lead b{color:var(--accent-ink);font-weight:600}
.muted{color:var(--ink2)}
.small{font-size:14px}
.note{font-size:14px;color:var(--ink2);margin:6px 0 0;line-height:1.4}
.back{display:inline-flex;align-items:center;gap:2px;color:var(--ink2);font-size:15px;cursor:pointer;margin-top:18px}
.back:hover{color:var(--ink)}

.rows{border-top:1px solid var(--rule)}
.row{display:flex;align-items:center;gap:12px;min-height:50px;padding:8px 0;border-bottom:1px solid var(--rule)}
.row.link{cursor:pointer}
.row.link:hover .rname{text-decoration:underline;text-underline-offset:3px}
.row .rname{font-weight:500}
.row .rsub{font-size:14px;color:var(--ink2)}
.row .rend{margin-left:auto;text-align:right;color:var(--ink2);font-size:15px;white-space:nowrap}
.row .rend.on{color:var(--accent-ink);font-weight:600}
.row .chev{color:var(--ink3);font-size:20px;margin-left:4px}
.row.sel .rname{color:var(--accent-ink)}
.row .field{margin-left:auto}
.row .q-field__native,.row .q-field__input{text-align:right}
.row .q-field--dense .q-field__control{min-height:34px;height:34px}
.row .q-field__control:before,.row .q-field__control:after{display:none}
.row .q-field--outlined .q-field__control:before{display:block;border-color:var(--rule)}

.btn{display:inline-flex;align-items:center;justify-content:center;gap:6px;min-height:40px;padding:0 14px;border-radius:6px;
  border:1px solid var(--rule);background:var(--plan);color:var(--ink);font:500 15px var(--font);cursor:pointer;user-select:none;white-space:nowrap}
.btn:hover{border-color:var(--ink3)}
.btn.primary{background:var(--ink);border-color:var(--ink);color:var(--plan)}
.btn.danger{color:var(--bad)}
.btn .mi{font-size:19px}
.btnrow{display:flex;flex-wrap:wrap;gap:8px;margin-top:12px}
.presets{display:flex;flex-wrap:wrap;gap:8px;margin-top:10px}

.bars{margin-top:8px}
.bar{display:grid;grid-template-columns:7.5em minmax(0,1fr) 4.2em;align-items:center;gap:10px;padding:7px 0}
.bar .track{height:10px;background:var(--field);border-radius:2px;overflow:hidden}
.bar .fill{height:100%;background:var(--accent)}
.bar .v{text-align:right;color:var(--ink2);font-size:14px}
.bar .n{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}

.tl{margin-top:6px}
.tl .ev{display:grid;grid-template-columns:3.4em minmax(0,1fr);gap:12px;padding:9px 0;border-bottom:1px solid var(--rule)}
.tl .t{color:var(--ink2);font-size:15px}
.tl .what b{font-weight:600}
.tl .what.in b{color:var(--accent-ink)}
.tl .what .d{color:var(--ink2);font-size:14px}
.seg{display:inline-flex;border:1px solid var(--rule);border-radius:6px;overflow:hidden;margin-top:12px}
.seg>div{padding:6px 12px;font-size:14px;cursor:pointer;color:var(--ink2)}
.seg>div.on{background:var(--ink);color:var(--plan)}
.seg>div.on *{color:inherit}

.status{font-size:14px;margin-top:8px}
.status.ok{color:var(--ok)}
.status.bad{color:var(--bad)}
.sentence{background:var(--field);border-radius:6px;padding:12px 14px;margin-top:12px;font-size:15px;line-height:1.45}
.code{font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:13px;color:var(--ink2);overflow-wrap:anywhere}

/* switches: plain, iOS-sized */
.sw .q-toggle__inner{width:46px;height:28px;padding:0;font-size:28px}
.sw .q-toggle__track{width:46px;height:28px;border-radius:14px;opacity:1 !important;background:var(--field);margin:0}
.sw .q-toggle__inner--truthy .q-toggle__track{background:var(--ink)}
.sw .q-toggle__thumb{width:22px;height:22px;top:3px;left:3px;transition:left .18s}
.sw .q-toggle__thumb:after{background:#fff !important;box-shadow:0 1px 3px rgba(0,0,0,.25);width:22px;height:22px}
.sw .q-toggle__inner--truthy .q-toggle__thumb{left:21px}
.sw .q-toggle__thumb:before{display:none}
.q-slider__track{height:3px}
.q-slider__selection{background:var(--ink)}
.q-slider__thumb{color:var(--ink)}
.q-slider__focus-ring{display:none}

/* phone */
@media (max-width:959px){
  .frame{display:block;height:auto}
  .planside{padding:16px 14px 0;overflow:visible}
  .home{font-size:24px}
  .sheet{flex:none;height:auto;min-height:0;padding:6px;container-type:normal;flex-direction:column}
  .sheet .fp-plan{width:100%}
  .panel{border-left:0;min-height:0}
  .panel-body{padding:0 16px calc(96px + env(safe-area-inset-bottom))}
  .tabs{position:fixed;left:0;right:0;bottom:0;z-index:30;justify-content:space-around;gap:0;padding:6px 6px calc(6px + env(safe-area-inset-bottom));
    border-top:1px solid var(--rule);border-bottom:0;background:color-mix(in srgb,var(--paper) 94%,transparent);backdrop-filter:blur(12px);-webkit-backdrop-filter:blur(12px)}
  .tab{flex-direction:column;gap:2px;font-size:12px;padding:6px 10px;border:0;margin:0;min-width:64px;position:relative}
  .tab .mi{display:block}
  .tab.on{color:var(--ink)}
  .tab .badge{position:absolute;top:2px;right:12px}
  .drawbar{position:static;margin:8px 0 0;width:100%}
  .bar{grid-template-columns:6.5em minmax(0,1fr) 3.8em}
}
@media (prefers-reduced-motion:reduce){.fp-person{transition:none}}
"""
