"""Look and feel, modelled on Apple's Home app: frosted panels, rounded tiles,
grouped inset lists and system colours, in light and dark."""

HEAD = """
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap" rel="stylesheet">
<link href="https://fonts.googleapis.com/css2?family=Material+Symbols+Rounded:opsz,wght,FILL,GRAD@20..48,300..600,0..1,0&display=block" rel="stylesheet">
<meta name="theme-color" content="#f2f2f7">
"""

CSS = r"""
:root{
  --bg:#f2f2f7; --wall-paper:radial-gradient(1200px 700px at 85% -10%,#ffe8d6 0%,transparent 60%),radial-gradient(900px 600px at -10% 110%,#dfe9ff 0%,transparent 60%),#f2f2f7;
  --glass:rgba(255,255,255,.72); --glass-line:rgba(0,0,0,.06); --card:#fff; --ink:#1d1d1f; --sub:#86868b; --sep:rgba(60,60,67,.14);
  --fill:rgba(118,118,128,.12); --tile:rgba(255,255,255,.55); --tile-on:#fff;
  --blue:#007aff; --orange:#ff9f0a; --amber:#ffb340; --green:#34c759; --red:#ff3b30;
  --wall:#3a3a3c; --plan:#fff; --shadow:0 1px 2px rgba(0,0,0,.04),0 8px 24px rgba(0,0,0,.06);
  --r1:#e9f2ff; --r2:#e8f7ee; --r3:#fff1e3; --r4:#f1ecff; --r5:#fdf6dc; --r6:#e6f6f8;
}
body.body--dark{
  --bg:#000; --wall-paper:radial-gradient(1200px 700px at 85% -10%,#2a1c10 0%,transparent 60%),radial-gradient(900px 600px at -10% 110%,#0f1a2e 0%,transparent 60%),#000;
  --glass:rgba(28,28,30,.72); --glass-line:rgba(255,255,255,.08); --card:#1c1c1e; --ink:#f5f5f7; --sub:#98989d; --sep:rgba(84,84,88,.45);
  --fill:rgba(118,118,128,.24); --tile:rgba(44,44,46,.6); --tile-on:#3a3a3c;
  --blue:#0a84ff; --orange:#ff9f0a; --green:#30d158; --red:#ff453a;
  --wall:#d1d1d6; --plan:#1c1c1e; --shadow:0 1px 2px rgba(0,0,0,.3),0 8px 24px rgba(0,0,0,.35);
  --r1:#16263d; --r2:#14291d; --r3:#33240f; --r4:#231c3a; --r5:#2e2a14; --r6:#11292d;
}
html,body,#app{height:100%}
body{margin:0;background:var(--wall-paper);background-attachment:fixed;color:var(--ink);
  font-family:-apple-system,BlinkMacSystemFont,"SF Pro Text","SF Pro Display",Inter,system-ui,sans-serif;
  -webkit-font-smoothing:antialiased;letter-spacing:-.01em}
.nicegui-content{padding:0;gap:0;height:100%}
.q-layout,.q-page-container{background:transparent}
.ms{font-family:"Material Symbols Rounded";font-weight:400;font-style:normal;font-size:22px;line-height:1;
  display:inline-block;font-variation-settings:"FILL" 1,"wght" 500,"opsz" 24;user-select:none}

/* shell */
.shell{display:grid;grid-template-columns:272px minmax(0,1fr);height:100vh;width:100%}
.sidebar{background:var(--glass);backdrop-filter:saturate(180%) blur(30px);-webkit-backdrop-filter:saturate(180%) blur(30px);
  border-right:1px solid var(--glass-line);padding:22px 14px;display:flex;flex-direction:column;gap:18px;overflow-y:auto}
.brand{display:flex;align-items:center;gap:10px;padding:0 8px;font-size:22px;font-weight:700;letter-spacing:-.02em}
.brand .ms{color:var(--orange);font-size:28px}
.sec{font-size:13px;font-weight:600;color:var(--sub);padding:0 10px;margin-bottom:-10px}
.nav{display:flex;flex-direction:column;gap:2px}
.nav-row{display:flex;align-items:center;gap:10px;padding:8px 10px;border-radius:10px;font-size:15px;cursor:pointer;transition:background .15s}
.nav-row:hover{background:var(--fill)}
.nav-row.sel{background:var(--blue);color:#fff}
.nav-row.sel .meta{color:rgba(255,255,255,.85)}
.nav-row .ic{width:28px;height:28px;border-radius:8px;display:grid;place-items:center;background:var(--fill);flex:none}
.nav-row .ic .ms{font-size:18px}
.nav-row.sel .ic{background:rgba(255,255,255,.22)}
.nav-row .meta{margin-left:auto;font-size:13px;color:var(--sub)}
.nav-row .meta.on{color:var(--orange);font-weight:600}
.foot{margin-top:auto;padding:10px;font-size:13px;color:var(--sub);display:flex;flex-direction:column;gap:6px}
.foot .dot{width:8px;height:8px;border-radius:50%;display:inline-block;margin-right:6px;background:var(--sub)}
.foot .dot.ok{background:var(--green)}
.foot .dot.warn{background:var(--orange)}

.main{display:flex;flex-direction:column;min-width:0;height:100vh;overflow-y:auto;padding:26px clamp(16px,3vw,40px) 120px}
.titlebar{flex:none;display:flex;align-items:flex-end;justify-content:space-between;gap:16px;flex-wrap:wrap}
.title{font-size:34px;font-weight:700;letter-spacing:-.025em;line-height:1.1;margin:0}
.subtitle{font-size:15px;color:var(--sub);margin-top:4px}
.pill{border:0;border-radius:999px;padding:8px 16px;min-height:36px;font:inherit;font-size:15px;font-weight:600;cursor:pointer;
  background:var(--fill);color:var(--blue);display:inline-flex;align-items:center;gap:6px;transition:transform .1s,background .15s}
.pill:active{transform:scale(.97)}
.pill.solid{background:var(--blue);color:#fff}
.pill.round{width:36px;padding:0;justify-content:center}

/* tiles */
.tiles{flex:none;display:flex;gap:12px;overflow-x:auto;padding:4px 2px 6px;margin:18px -2px 0;scrollbar-width:none}
.tiles::-webkit-scrollbar{display:none}
.tile{flex:none;width:168px;min-height:96px;border-radius:18px;padding:12px 14px;background:var(--tile);
  backdrop-filter:blur(20px);-webkit-backdrop-filter:blur(20px);border:1px solid var(--glass-line);
  display:flex;flex-direction:column;justify-content:space-between;cursor:pointer;transition:transform .12s,background .25s,box-shadow .25s}
.tile:active{transform:scale(.97)}
.tile .ti{width:34px;height:34px;border-radius:50%;display:grid;place-items:center;background:var(--fill);color:var(--sub)}
.tile .tn{font-size:15px;font-weight:600;margin-top:10px;line-height:1.2}
.tile .ts{font-size:13px;color:var(--sub)}
.tile.on{background:var(--tile-on);box-shadow:var(--shadow)}
.tile.on .ti{background:var(--orange);color:#fff}
.tile.on .ts{color:var(--ink)}
.tile.sel{outline:2.5px solid var(--blue);outline-offset:1px}
.tile.add{align-items:center;justify-content:center;color:var(--blue);font-weight:600;gap:6px;flex-direction:row}

/* plan */
.stage{flex:none;position:relative;margin-top:18px;border-radius:24px;background:var(--plan);box-shadow:var(--shadow);padding:18px;
  border:1px solid var(--glass-line)}
.stage .fp-plan{margin:0 auto;display:block}
.fp-plan svg text{font-family:-apple-system,BlinkMacSystemFont,"SF Pro Text",Inter,system-ui,sans-serif}
.toast{position:absolute;top:14px;left:50%;transform:translateX(-50%);background:var(--glass);backdrop-filter:blur(20px);
  -webkit-backdrop-filter:blur(20px);border:1px solid var(--glass-line);border-radius:999px;padding:8px 16px;font-size:14px;
  box-shadow:var(--shadow);white-space:nowrap;z-index:3;max-width:calc(100% - 24px);overflow:hidden;text-overflow:ellipsis}

/* floating edit toolbar */
.dock{position:fixed;bottom:22px;left:calc(272px + (100vw - 272px)/2);transform:translateX(-50%);z-index:20;
  display:flex;gap:4px;padding:6px;border-radius:22px;background:var(--glass);backdrop-filter:saturate(180%) blur(30px);
  -webkit-backdrop-filter:saturate(180%) blur(30px);border:1px solid var(--glass-line);box-shadow:0 10px 40px rgba(0,0,0,.16)}
.tool{display:flex;flex-direction:column;align-items:center;gap:2px;min-width:72px;padding:8px 10px;border-radius:16px;
  font-size:12px;font-weight:500;color:var(--ink);cursor:pointer;transition:background .15s}
.tool:hover{background:var(--fill)}
.tool.on{background:var(--blue);color:#fff}
.tool .ms{font-size:24px}
.tool.done{color:var(--blue);font-weight:600}

/* inspector: the main column makes room for it on wide screens */
.main.with-ins{padding-right:calc(340px + 44px)}

.inspector{position:fixed;top:22px;right:22px;width:340px;max-height:calc(100vh - 44px);overflow-y:auto;z-index:15;
  background:var(--glass);backdrop-filter:saturate(180%) blur(30px);-webkit-backdrop-filter:saturate(180%) blur(30px);
  border:1px solid var(--glass-line);border-radius:24px;box-shadow:0 10px 40px rgba(0,0,0,.14);padding:16px}
.ins-head{display:flex;align-items:center;gap:12px;margin-bottom:14px}
.ins-head .big{width:44px;height:44px;border-radius:12px;display:grid;place-items:center;background:var(--fill)}
.ins-head .big.on{background:var(--orange);color:#fff}
.ins-head .nm{font-size:20px;font-weight:700;letter-spacing:-.02em;line-height:1.15}
.ins-head .st{font-size:14px;color:var(--sub)}
.ins-head .close{margin-left:auto;width:30px;height:30px;border-radius:50%;background:var(--fill);display:grid;place-items:center;cursor:pointer;color:var(--sub)}
.ins-head .close .ms{font-size:18px}
.group-title{font-size:13px;color:var(--sub);padding:0 14px 6px;margin-top:14px}
.group{background:var(--card);border-radius:12px;overflow:hidden}
.grow{display:flex;align-items:center;gap:12px;min-height:46px;padding:4px 14px;position:relative;font-size:16px}
.grow+.grow::before{content:"";position:absolute;top:0;left:14px;right:0;border-top:.5px solid var(--sep)}
.grow .lbl{flex:none}
.grow .val{margin-left:auto;color:var(--sub);text-align:right;min-width:0}
.grow .q-field{margin-left:auto}
.grow .q-field__native,.grow .q-field__input{text-align:right;color:var(--sub);font-size:16px;padding:0}
.grow .q-field--dense .q-field__control{min-height:36px;height:36px}
.grow .q-field__control:before,.grow .q-field__control:after{display:none}
.grow.danger{color:var(--red);justify-content:center;cursor:pointer;font-weight:500}
.foot-note{font-size:13px;color:var(--sub);padding:6px 14px 0;line-height:1.4}
.code{font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:12.5px;color:var(--sub);overflow-wrap:anywhere}

/* iOS switch on top of Quasar's toggle */
.ios .q-toggle__inner{width:51px;height:31px;padding:0;font-size:31px}
.ios .q-toggle__track{width:51px;height:31px;border-radius:16px;opacity:1 !important;background:var(--fill);margin:0}
.ios .q-toggle__inner--truthy .q-toggle__track{background:var(--green)}
.ios .q-toggle__thumb{width:27px;height:27px;top:2px;left:2px;transition:left .2s}
.ios .q-toggle__thumb:after{background:#fff !important;box-shadow:0 3px 8px rgba(0,0,0,.15),0 1px 1px rgba(0,0,0,.16);width:27px;height:27px}
.ios .q-toggle__inner--truthy .q-toggle__thumb{left:22px}
.ios .q-toggle__thumb:before{display:none}

/* sliders */
.ios-slider .q-slider__track{height:4px;border-radius:2px;background:var(--fill)}
.ios-slider .q-slider__selection{background:var(--blue)}
.ios-slider .q-slider__thumb{color:#fff;width:28px;height:28px}
.ios-slider .q-slider__thumb-shape path{stroke:rgba(0,0,0,.08);stroke-width:1px}
.ios-slider .q-slider__focus-ring{display:none}

@media (max-width:900px){
  .shell{grid-template-columns:minmax(0,1fr)}
  .sidebar{display:none}
  .dock{left:50%;bottom:14px}
  .tool{min-width:60px;padding:8px 6px}
  .main.with-ins{padding-right:clamp(16px,3vw,40px)}
  .inspector{top:auto;bottom:0;right:0;left:0;width:auto;border-radius:24px 24px 0 0;max-height:62vh}
  .title{font-size:30px}
}
.fp-person{transition:transform .12s linear}
@media (prefers-reduced-motion:reduce){*{transition:none !important;animation:none !important}}
"""
