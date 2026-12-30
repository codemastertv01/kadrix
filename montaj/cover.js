/* =====================================================================
   cover.js — Muqova (obloshka) muharriri.

   Muqova brauzer kanvasida chiziladi va AYNAN shu rasm (JPEG) serverga
   yuboriladi — ekranda ko'rganingiz = YouTube'ga ketadigan muqova.

   Dizayn (S.st.cover.designs[kind]):
     bg     — fon: rang/gradient, yuklangan rasm yoki videodan kadr,
              zoom, surish, yorqinlik, kontrast, to'yinganlik, xiralik,
              tus, qorong'i gradient, vinyetka
     layers — qatlamlar: text | image | shape | icon
   kind: "yt" (1280×720) yoki "vertical" (1080×1920)
   ===================================================================== */
"use strict";
const CSIZE = {yt:[1280,720], vertical:[1080,1920]};
const CV = {kind:"yt", sel:null, imgs:{}, vids:{}, boxes:[], drag:null, raf:0, tab:"bg", W:1280, H:720};

/* ------------------------------------------------------------ holat */
function cvState(){
  if(!S.st.cover) S.st.cover = {use:true, intro:0, designs:{}, dirty:{}};
  const c = S.st.cover; c.designs = c.designs || {}; c.dirty = c.dirty || {};
  if(c.use === undefined) c.use = true;
  return c;
}
function cvDesign(kind){ const c = cvState(); kind = kind || CV.kind; if(!c.designs[kind]) c.designs[kind] = cvTemplate("hype", kind); return c.designs[kind] }
function cvTitle(){ const y = S.st.yt || {}; return (y.thumb || y.title || "Type your title").trim() }

/* ------------------------------------------------------------ shablonlar */
const CV_TPL = [["hype","Hype (MrBeast)"],["question","Question box"],["doc","Documentary"],["number","Big number"],
                ["neon","Neon"],["banner","Red banner"],["minimal","Minimal"],["blank","Background only"]];
function cvBaseBg(){
  const c0 = S.p && S.p.files.clips[0];
  const m = c0 && S.meta[c0.id];
  return {src: c0 ? "clip" : "color", fid: c0 ? c0.id : null, t: m && m.dur ? +(m.dur*0.4).toFixed(2) : 2,
    color:"#1d2633", color2:"#7a5532", angle:135, zoom:1, px:0, py:0, bright:1, contrast:1.08, sat:1.15, blur:0,
    tint:"#000000", tint_a:0, overlay:"none", overlay_color:"#000000", overlay_a:0.7, vignette:0.25};
}
function T(o){ return Object.assign({id:uid(), type:"text", text:"", x:0.5, y:0.5, w:0.8, font:"Montserrat Black", size:110, color:"#FFFFFF",
  accent:"#FFD400", accent_last:true, upper:true, align:"center", lh:1.05, ls:0, outline:0.08, outline_color:"#000000", shadow:0.05,
  shadow_color:"#000000", glow:0, glow_color:"#27D3FF", bg:false, bg_color:"#FFD400", bg_alpha:1, radius:0.25, pad:0.3, rot:0, opacity:1, hidden:false}, o) }
function I(o){ return Object.assign({id:uid(), type:"icon", icon:"arrow", x:0.6, y:0.6, size:200, color:"#FF2A2A", outline:4, outline_color:"#FFFFFF",
  shadow:0.4, rot:0, opacity:1, hidden:false}, o) }
function SH(o){ return Object.assign({id:uid(), type:"shape", shape:"rect", x:0.5, y:0.5, w:0.4, h:0.15, fill:"#E50914", alpha:1, stroke:0,
  stroke_color:"#FFFFFF", radius:0.2, rot:0, opacity:1, hidden:false}, o) }
function cvTemplate(name, kind){
  if(String(name).startsWith("d:")){      // a ready design's cover (designs/*.json)
    const d = (window.DESIGNS || []).find(x => "d:" + x.id === name);
    if(d) return designCover(d, kind);
    name = "hype";
  }
  const v = kind === "vertical", t = cvTitle().replace(/\*/g,""), bg = cvBaseBg();
  const words = t.split(/\s+/), num = (t.match(/\d[\d\s.,]*/) || [""])[0].trim();
  let layers = [];
  switch(name){
    case "hype":
      Object.assign(bg, {sat:1.35, contrast:1.15, bright:1.05, overlay: v ? "bottom" : "left", overlay_a:0.8});
      layers = v ? [T({text:t, x:0.5, y:0.68, w:0.9, size:118}), I({x:0.5, y:0.47, size:220, rot:90})]
                 : [T({text:t, x:0.3, y:0.5, w:0.52, size:112, align:"left"}), I({x:0.72, y:0.62, size:210, rot:-25})];
      break;
    case "question":
      Object.assign(bg, {bright:0.85, sat:1.2});
      layers = [T({text:t, x:0.5, y: v ? 0.2 : 0.22, w: v ? 0.88 : 0.86, size: v ? 92 : 78, font:"Poppins Black", color:"#111111", accent:"#E50914",
                   outline:0, shadow:0, bg:true, bg_color:"#FFD400", radius:0.35, pad:0.35, rot:-2}),
                T({text:"?", x: v ? 0.8 : 0.88, y: v ? 0.62 : 0.68, w:0.3, size: v ? 420 : 330, font:"Anton Regular", color:"#FFD400", accent_last:false,
                   outline:0.06, rot:12, glow:0.6, glow_color:"#FF8A00"})];
      break;
    case "doc":
      Object.assign(bg, {overlay:"bottom", overlay_a:0.9, sat:0.95, contrast:1.12, vignette:0.45});
      layers = [T({text:"DOCUMENTARY", x: v ? 0.5 : 0.07, y: v ? 0.66 : 0.66, w:0.8, size: v ? 38 : 30, font:"Poppins SemiBold", color:"#FFD400",
                   align: v ? "center" : "left", ls:10, outline:0, shadow:0.04, accent_last:false}),
                T({text:t, x: v ? 0.5 : 0.07, y: v ? 0.76 : 0.8, w: v ? 0.88 : 0.8, size: v ? 96 : 84, font:"DM Serif Display Regular", upper:false,
                   align: v ? "center" : "left", outline:0, shadow:0.06, accent_last:false})];
      break;
    case "number":
      Object.assign(bg, {bright:0.65, sat:1.1, vignette:0.5});
      layers = [T({text: num || "2500", x:0.5, y: v ? 0.42 : 0.42, w:0.95, size: v ? 380 : 330, font:"Anton Regular", color:"#FFD400", accent_last:false,
                   outline:0.04, glow:0.8, glow_color:"#FF8A00"}),
                T({text: num ? t.replace(num, "").trim() : t, x:0.5, y: v ? 0.62 : 0.8, w:0.9, size: v ? 90 : 76, accent_last:false})];
      break;
    case "neon":
      Object.assign(bg, {bright:0.5, sat:0.8, contrast:1.1, tint:"#0a0030", tint_a:0.35});
      layers = [T({text:t, x:0.5, y:0.5, w:0.88, size: v ? 120 : 104, font:"Righteous", upper:false, outline:0.02, outline_color:"#27D3FF",
                   glow:1, glow_color:"#27D3FF", accent:"#FF4FA3", shadow:0})];
      break;
    case "banner":
      Object.assign(bg, {sat:1.25, contrast:1.12});
      layers = [SH({x:0.5, y: v ? 0.72 : 0.78, w:1.2, h: v ? 0.13 : 0.22, rot:-3, radius:0}),
                T({text:t, x:0.5, y: v ? 0.72 : 0.78, w:0.9, size: v ? 86 : 80, font:"Anton Regular", rot:-3, outline:0, shadow:0.03, accent:"#FFD400"}),
                SH({shape:"circle", x: v ? 0.8 : 0.88, y: v ? 0.12 : 0.17, w: v ? 0.26 : 0.16, h: v ? 0.146 : 0.284, fill:"#FFD400", stroke:6, stroke_color:"#111111"}),
                T({text:"NEW", x: v ? 0.8 : 0.88, y: v ? 0.12 : 0.17, w:0.3, size: v ? 64 : 46, color:"#111111", outline:0, shadow:0, rot:-12, accent_last:false})];
      break;
    case "minimal":
      Object.assign(bg, {vignette:0.3, contrast:1.05});
      layers = [T({text:t, x: v ? 0.5 : 0.33, y: v ? 0.78 : 0.82, w: v ? 0.86 : 0.6, size: v ? 70 : 56, font:"Poppins Bold", upper:false,
                   align: v ? "center" : "left", outline:0, shadow:0, bg:true, bg_color:"#000000", bg_alpha:0.6, radius:0.3, pad:0.35, accent_last:false})];
      break;
  }
  return {tpl:name, bg, layers};
}

/* ------------------------------------------------------------ manbalar (rasm, video kadr) */
function cvImage(fid){
  if(!fid || !S.p) return null;
  let im = CV.imgs[fid];
  if(!im){ im = new Image(); im.onload = () => cvDraw(true); im.src = `media/${S.p.id}/${fid}`; CV.imgs[fid] = im }
  return im.complete && im.naturalWidth ? im : null;
}
function cvVideo(fid, t){
  if(!fid || !S.p) return null;
  let v = CV.vids[fid];
  if(!v){ v = document.createElement("video"); v.muted = true; v.preload = "auto"; v.playsInline = true;
    // ko'rinmas, lekin DOM'da — aks holda brauzer kadrni yuklamasligi mumkin
    v.style.cssText = "position:fixed;left:-9999px;top:0;width:2px;height:2px;opacity:0;pointer-events:none";
    document.body.appendChild(v);
    v.onseeked = () => { v._ready = true; cvDraw(true) };
    // brauzer ijro etilmayotgan videoning kadrlarini yuklamasligi mumkin —
    // ovozsiz qisqa play/pause ma'lumotni yuklashga majburlaydi
    v.onloadedmetadata = () => { v.play().catch(() => {}).finally(() => { v.pause(); v.currentTime = cvClampT(v, v._want) }) };
    v.src = `media/${S.p.id}/${fid}`; CV.vids[fid] = v }
  if(v._want !== t){ v._want = t; v._ready = false; if(v.readyState >= 1) v.currentTime = cvClampT(v, t) }
  return v._ready && v.videoWidth ? v : null;
}
function cvClampT(v, t){ return Math.min(Math.max(0.01, t || 0.01), Math.max(0.01, (v.duration || 1) - 0.05)) }
function cvAssetsReady(d){
  const waits = [];
  if(d.bg.src === "image" && d.bg.fid){ cvImage(d.bg.fid); const im = CV.imgs[d.bg.fid]; if(im && !im.complete) waits.push(new Promise(r => { im.addEventListener("load", r, {once:true}); im.addEventListener("error", r, {once:true}) })) }
  if(d.bg.src === "clip" && d.bg.fid){ const v = (cvVideo(d.bg.fid, d.bg.t), CV.vids[d.bg.fid]); if(v && !v._ready) waits.push(new Promise(r => { v.addEventListener("seeked", r, {once:true}); setTimeout(r, 4000) })) }
  d.layers.filter(l => l.type === "image").forEach(l => { cvImage(l.fid); const im = CV.imgs[l.fid]; if(im && !im.complete) waits.push(new Promise(r => { im.addEventListener("load", r, {once:true}); im.addEventListener("error", r, {once:true}) })) });
  const fonts = new Set(d.layers.filter(l => l.type === "text").map(l => l.font));
  fonts.forEach(f => waits.push(document.fonts.load(`40px ${fontFamily(f)}`).catch(() => {})));
  return Promise.all(waits);
}

/* ------------------------------------------------------------ chizish */
function cvRound(ctx, x, y, w, h, r){ ctx.beginPath(); if(ctx.roundRect) ctx.roundRect(x, y, w, h, Math.max(0, Math.min(r, w/2, h/2))); else ctx.rect(x, y, w, h) }
function cvRGBA(hex, a){ const n = parseInt((hex||"#000000").slice(1),16); return `rgba(${n>>16&255},${n>>8&255},${n&255},${a})` }
function drawCover(ctx, d, W, H, opt){
  opt = opt || {};
  const boxes = [];
  ctx.save(); ctx.clearRect(0, 0, W, H);
  const b = d.bg;
  // 1) fon
  const g = ctx.createLinearGradient(0, 0, W*Math.cos(b.angle*Math.PI/180), H*Math.sin(b.angle*Math.PI/180));
  g.addColorStop(0, b.color); g.addColorStop(1, b.color2 || b.color);
  ctx.fillStyle = g; ctx.fillRect(0, 0, W, H);
  const src = b.src === "image" ? cvImage(b.fid) : b.src === "clip" ? cvVideo(b.fid, b.t) : null;
  if(src){
    const iw = src.naturalWidth || src.videoWidth, ih = src.naturalHeight || src.videoHeight;
    const extra = b.blur > 0 ? 1 + b.blur/150 : 1;
    const sc = Math.max(W/iw, H/ih) * b.zoom * extra, dw = iw*sc, dh = ih*sc;
    const dx = (W - dw)/2 - b.px*(dw - W)/2, dy = (H - dh)/2 - b.py*(dh - H)/2;
    ctx.filter = `brightness(${b.bright}) contrast(${b.contrast}) saturate(${b.sat})${b.blur > 0 ? ` blur(${b.blur*W/1280}px)` : ""}`;
    ctx.drawImage(src, dx, dy, dw, dh);
    ctx.filter = "none";
  }
  // 2) tus va gradient
  if(b.tint_a > 0){ ctx.fillStyle = cvRGBA(b.tint, b.tint_a); ctx.fillRect(0, 0, W, H) }
  if(b.overlay !== "none"){
    const dir = {left:[0,0,W*0.8,0], right:[W,0,W*0.2,0], bottom:[0,H,0,H*0.25], top:[0,0,0,H*0.75]}[b.overlay];
    if(dir){ const gr = ctx.createLinearGradient(...dir); gr.addColorStop(0, cvRGBA(b.overlay_color, b.overlay_a)); gr.addColorStop(1, cvRGBA(b.overlay_color, 0)); ctx.fillStyle = gr }
    else ctx.fillStyle = cvRGBA(b.overlay_color, b.overlay_a);
    ctx.fillRect(0, 0, W, H);
  }
  if(b.vignette > 0){ const r = ctx.createRadialGradient(W/2, H/2, Math.min(W,H)*0.35, W/2, H/2, Math.hypot(W,H)*0.55);
    r.addColorStop(0, "rgba(0,0,0,0)"); r.addColorStop(1, `rgba(0,0,0,${b.vignette})`); ctx.fillStyle = r; ctx.fillRect(0, 0, W, H) }
  // 3) qatlamlar
  for(const l of d.layers){
    if(l.hidden) continue;
    ctx.save();
    ctx.translate(l.x*W, l.y*H); ctx.rotate((l.rot||0)*Math.PI/180); ctx.globalAlpha = l.opacity ?? 1;
    let bw = 0, bh = 0;
    if(l.type === "text") [bw, bh] = cvText(ctx, l, W);
    else if(l.type === "image") [bw, bh] = cvImg(ctx, l, W);
    else if(l.type === "shape") [bw, bh] = cvShape(ctx, l, W, H);
    else if(l.type === "icon") [bw, bh] = cvIcon(ctx, l);
    ctx.restore();
    boxes.push({id:l.id, cx:l.x*W, cy:l.y*H, w:bw, h:bh, rot:l.rot||0});
  }
  // 4) tanlov ramkasi (faqat muharrirda)
  if(!opt.export && CV.sel){
    const bx = boxes.find(x => x.id === CV.sel);
    if(bx){ const k = opt.k || 1;
      ctx.save(); ctx.translate(bx.cx, bx.cy); ctx.rotate(bx.rot*Math.PI/180);
      ctx.strokeStyle = "#FFD400"; ctx.lineWidth = 2/k; ctx.setLineDash([8/k, 6/k]); ctx.strokeRect(-bx.w/2 - 6/k, -bx.h/2 - 6/k, bx.w + 12/k, bx.h + 12/k);
      ctx.setLineDash([]); ctx.fillStyle = "#FFD400"; ctx.strokeStyle = "#111"; ctx.lineWidth = 2/k;
      const hs = (CV_TOUCH ? 26 : 16)/k; ctx.fillRect(bx.w/2 + 6/k - hs/2, bx.h/2 + 6/k - hs/2, hs, hs); ctx.strokeRect(bx.w/2 + 6/k - hs/2, bx.h/2 + 6/k - hs/2, hs, hs);
      ctx.restore() }
  }
  if(!opt.export) cvDrawGuides(ctx, W, H, opt.k || 1);
  ctx.restore();
  return boxes;
}
function cvLines(ctx, l, W){
  let text = l.text || ""; if(l.upper) text = text.toUpperCase();
  const maxW = l.w > 0 ? l.w*W : 1e9, lines = [];
  for(const para of text.split("\n")){ let cur = "";
    for(const w of para.split(/\s+/).filter(Boolean)){ const c = (cur + " " + w).trim();
      if(cur && ctx.measureText(c.replace(/\*/g,"")).width > maxW){ lines.push(cur); cur = w } else cur = c }
    lines.push(cur) }
  return lines.filter((x,i) => x || lines.length === 1);
}
function cvText(ctx, l, W){
  ctx.font = `${l.size}px ${fontFamily(l.font)}`; ctx.textBaseline = "middle";
  try{ ctx.letterSpacing = (l.ls||0) + "px" }catch(e){}
  const lines = cvLines(ctx, l, W);
  const words = lines.map(ln => ln.split(" "));
  const widths = lines.map(ln => ctx.measureText(ln.replace(/\*/g,"")).width);
  const lh = l.size*l.lh, tw = Math.max(1, ...widths), th = lh*lines.length;
  const pad = l.bg ? l.pad*l.size : 0, bw = tw + 2*pad, bh = th + 2*pad*0.75;
  if(l.bg){ ctx.save(); ctx.fillStyle = cvRGBA(l.bg_color, l.bg_alpha);
    if(l.shadow > 0){ ctx.shadowColor = "rgba(0,0,0,.45)"; ctx.shadowOffsetX = ctx.shadowOffsetY = l.shadow*l.size }
    cvRound(ctx, -bw/2, -bh/2, bw, bh, l.radius*bh/2); ctx.fill(); ctx.restore() }
  const totalWords = words.flat().length;
  const startX = ln => l.align === "left" ? -tw/2 : l.align === "right" ? tw/2 - widths[ln] : -widths[ln]/2;
  const pass = mode => {
    lines.forEach((ln, i) => {
      let x = startX(i); const y = -th/2 + lh*(i + 0.5);
      words[i].forEach((w, j) => {
        const isLast = i === lines.length-1 && j === words[i].length-1;
        const acc = w.includes("*") || (l.accent_last && isLast && totalWords > 1);
        const word = w.replace(/\*/g,""), sw = ctx.measureText(word).width, space = ctx.measureText(" ").width;
        if(mode === "stroke") ctx.strokeText(word, x, y);
        else { ctx.fillStyle = acc ? (l.accent || l.color) : l.color; ctx.fillText(word, x, y) }
        x += sw + space;
      });
    });
  };
  ctx.textAlign = "left"; ctx.lineJoin = "round"; ctx.miterLimit = 2;
  if(l.glow > 0){ ctx.save(); ctx.shadowColor = l.glow_color; ctx.shadowBlur = l.size*0.35*l.glow; ctx.fillStyle = l.glow_color; pass("fill"); pass("fill"); ctx.restore() }
  if(l.outline > 0){ ctx.save(); ctx.strokeStyle = l.outline_color; ctx.lineWidth = l.outline*l.size*2;
    if(l.shadow > 0 && !l.bg){ ctx.shadowColor = cvRGBA(l.shadow_color, 0.7); ctx.shadowOffsetX = ctx.shadowOffsetY = l.shadow*l.size }
    pass("stroke"); ctx.restore() }
  ctx.save();
  if(l.shadow > 0 && !l.bg && !(l.outline > 0)){ ctx.shadowColor = cvRGBA(l.shadow_color, 0.7); ctx.shadowOffsetX = ctx.shadowOffsetY = l.shadow*l.size }
  pass("fill"); ctx.restore();
  try{ ctx.letterSpacing = "0px" }catch(e){}
  return [Math.max(bw, 20), Math.max(bh, 20)];
}
function cvImg(ctx, l, W){
  const im = cvImage(l.fid);
  const w = l.scale*W, h = im ? w*im.naturalHeight/im.naturalWidth : w;
  if(!im){ ctx.strokeStyle = "#fff"; ctx.setLineDash([6,6]); ctx.strokeRect(-w/2, -h/2, w, h); return [w, h] }
  ctx.save();
  if(l.shadow > 0){ ctx.shadowColor = "rgba(0,0,0,.6)"; ctx.shadowBlur = l.shadow*40; ctx.shadowOffsetY = l.shadow*12 }
  if(l.flip) ctx.scale(-1, 1);
  const r = (l.round||0) * Math.min(w,h)/2;
  if(r > 0 || l.border > 0){ cvRound(ctx, -w/2, -h/2, w, h, r) }
  if(r > 0){ ctx.save(); ctx.fill(); ctx.restore(); ctx.save(); ctx.clip(); ctx.shadowColor = "transparent"; ctx.drawImage(im, -w/2, -h/2, w, h); ctx.restore() }
  else ctx.drawImage(im, -w/2, -h/2, w, h);
  if(l.border > 0){ ctx.shadowColor = "transparent"; ctx.strokeStyle = l.border_color; ctx.lineWidth = l.border; cvRound(ctx, -w/2, -h/2, w, h, r); ctx.stroke() }
  ctx.restore();
  return [w, h];
}
function cvShape(ctx, l, W, H){
  const w = l.w*W, h = l.h*H;
  ctx.fillStyle = cvRGBA(l.fill, l.alpha);
  ctx.beginPath();
  if(l.shape === "circle") ctx.ellipse(0, 0, w/2, h/2, 0, 0, Math.PI*2);
  else if(l.shape === "arrow"){ const sh = h*0.42;
    ctx.moveTo(-w/2, -sh/2); ctx.lineTo(w/2 - h*0.55, -sh/2); ctx.lineTo(w/2 - h*0.55, -h/2); ctx.lineTo(w/2, 0);
    ctx.lineTo(w/2 - h*0.55, h/2); ctx.lineTo(w/2 - h*0.55, sh/2); ctx.lineTo(-w/2, sh/2); ctx.closePath() }
  else if(l.shape === "line"){ ctx.rect(-w/2, -Math.max(2,h)/2, w, Math.max(2, h)) }
  else cvRound(ctx, -w/2, -h/2, w, h, l.radius*Math.min(w,h)/2);
  ctx.fill();
  if(l.stroke > 0){ ctx.strokeStyle = l.stroke_color; ctx.lineWidth = l.stroke; ctx.lineJoin = "round"; ctx.stroke() }
  return [w, h];
}
function cvIcon(ctx, l){
  const d = OVC().icons[l.icon]; if(!d) return [l.size, l.size];
  const p = new Path2D(d), s = l.size/24;
  ctx.save(); ctx.scale(s, s); ctx.translate(-12, -12);
  if(l.shadow > 0){ ctx.shadowColor = "rgba(0,0,0,.55)"; ctx.shadowBlur = 6*l.shadow; ctx.shadowOffsetY = 1.5*l.shadow }
  if(l.outline > 0){ ctx.strokeStyle = l.outline_color; ctx.lineWidth = l.outline*2/s; ctx.lineJoin = "round"; ctx.stroke(p); ctx.shadowColor = "transparent" }
  ctx.fillStyle = l.color; ctx.fill(p);
  ctx.restore();
  return [l.size, l.size];
}

/* ------------------------------------------------------------ Muqova studiyasi (muharrir) */
const SNAP_PX = 7;                       // yopishish masofasi (ekran pikselida)
const CV_TOUCH = matchMedia("(pointer:coarse)").matches;   // barmoq bilan — kattaroq tutqich
const cvNarrow = () => innerWidth <= 860;
function cvMTab(t){ const b = $("#cvBody"); if(!b) return; b.dataset.mt = t;
  $$("#cvMTabs button").forEach(x => x.classList.toggle("on", x.dataset.mt === t));
  if(t === "add") cvPaletteDraw() }
CV.k = 1; CV.guides = null; CV.hist = {}; CV.restoring = false; CV.open = false;

function cvDraw(soon){
  if(CV.raf) return;
  CV.raf = requestAnimationFrame(() => {
    CV.raf = 0;
    const c = $("#cvCanvas"); if(!c || !CV.open) return;
    const [W, H] = CSIZE[CV.kind];
    if(c.width !== W || c.height !== H){ c.width = W; c.height = H }
    CV.boxes = drawCover(c.getContext("2d"), cvDesign(), W, H, {k: CV.k});
    if(soon) cvPaletteDraw();
  });
}
/* ---- bo'lim kartochkasi (asosiy sahifada) */
function renderCover(){
  if(!S.cfg || !$("#coverCard")) return;
  const c = cvState(), cov = (S.p && S.p.covers) || {};
  $("#cvUse").checked = c.use !== false;
  $("#cvIntro").value = String(c.intro || 0);
  $("#cvCards").innerHTML = [["yt","YouTube 16:9","1280×720"],["vertical","Shorts / Reels / TikTok 9:16","1080×1920"]].map(([k,l,sz]) => {
    const saved = cov[k], dirty = c.dirty[k], has = !!c.designs[k];
    const img = saved ? `<img src="cover/${S.p.id}/${k}?v=${encodeURIComponent(saved.updated)}">` :
      `<div class="cvph">${has ? "Design exists but isn't saved" : "Not designed yet —<br>the automatic cover will be used"}</div>`;
    const st = saved ? (dirty ? `<span style="color:var(--warn)">● unsaved changes</span>` : `<span style="color:var(--ok)">● saved ${esc((saved.updated||"").slice(11,16))}</span>`)
      : `<span style="color:var(--faint)">○ automatic</span>`;
    return `<div class="cvc ${k}"><div class="cvth">${img}</div><div class="cvi"><b>${l}</b><small>${sz} · ${st}</small>
      <button class="btn sm primary" data-edit="${k}" type="button">${has || saved ? "Edit" : "Create"}</button></div></div>` }).join("");
  $$("#cvCards [data-edit]").forEach(b => b.onclick = () => openStudio(b.dataset.edit));
  cvStatus();
  if(CV.open) cvStudioRender();
}
function cvStatus(){
  const el = $("#cvStatus"); if(!el) return;
  const c = cvState(), cov = (S.p && S.p.covers) || {};
  const n = Object.keys(cov).length, dirty = Object.keys(c.dirty).some(k => c.dirty[k]);
  el.innerHTML = dirty ? `<span style="color:var(--warn)">unsaved changes</span>` : n ? `<span style="color:var(--ok)">${n} saved</span>` : "";
  const ss = $("#cvSaveState"); if(ss){ const s = cov[CV.kind], d = c.dirty[CV.kind];
    ss.innerHTML = d ? `<span style="color:var(--warn)">● unsaved</span>` : s ? `<span style="color:var(--ok)">● saved</span>` : `<span style="color:var(--faint)">○ not saved</span>` }
}
function openStudio(kind){
  CV.kind = kind || CV.kind; CV.sel = null; CV.open = true;
  $("#cvStudio").classList.remove("hidden"); document.body.style.overflow = "hidden";
  cvDesign(); cvHistInit(); cvMTab("props"); cvStudioRender();
  setTimeout(() => { cvFit(); cvDraw(true) }, 30);
}
function closeStudio(){
  CV.open = false; CV.guides = null; $("#cvStudio").classList.add("hidden"); document.body.style.overflow = "";
  renderCover();
}
function cvStudioRender(){ cvKindSeg(); cvPalette(); cvLayers(); cvProps(); cvStatus(); cvFit(); cvDraw() }
function cvFit(){
  const a = $("#cvArea"), c = $("#cvCanvas"); if(!a || !c) return;
  const [W, H] = CSIZE[CV.kind], r = a.getBoundingClientRect();
  const padX = cvNarrow() ? 20 : 56, padY = cvNarrow() ? 44 : 100;
  CV.k = Math.max(0.05, Math.min((r.width - padX) / W, (r.height - padY) / H, 1));
  c.style.width = (W * CV.k) + "px"; c.style.height = (H * CV.k) + "px";
  $("#cvZoom").textContent = Math.round(CV.k * 100) + "%";
}
window.addEventListener("resize", () => { if(CV.open){ cvFit(); cvDraw() } });
function cvKindSeg(){
  const items = [["yt","YouTube 16:9"],["vertical","Shorts / Reels 9:16"]];
  $("#cvKind").innerHTML = items.map(([v,l]) => `<button type="button" class="${CV.kind===v?"on":""}" data-v="${v}">${l}</button>`).join("");
  $$("#cvKind button").forEach(b => b.onclick = () => { CV.kind = b.dataset.v; CV.sel = null; cvDesign(); cvHistInit(); cvStudioRender() });
}
/* ---- bekor qilish / qaytarish */
function cvHist(){ return CV.hist[CV.kind] || (CV.hist[CV.kind] = {stack:[], i:-1}) }
function cvHistInit(){ const h = cvHist(); if(!h.stack.length){ h.stack = [JSON.stringify(cvDesign())]; h.i = 0 } cvHistBtns() }
let cvHistT = null;
function cvSnapHist(){
  if(CV.restoring) return;
  clearTimeout(cvHistT);
  cvHistT = setTimeout(() => { const h = cvHist(), cur = JSON.stringify(cvDesign());
    if(h.stack[h.i] === cur) return;
    h.stack = h.stack.slice(0, h.i + 1); h.stack.push(cur); if(h.stack.length > 80) h.stack.shift(); h.i = h.stack.length - 1; cvHistBtns() }, 250);
}
function cvUndo(dir){
  const h = cvHist(), j = h.i + dir; if(j < 0 || j >= h.stack.length) return;
  h.i = j; CV.restoring = true;
  cvState().designs[CV.kind] = JSON.parse(h.stack[j]);
  if(!cvDesign().layers.some(l => l.id === CV.sel)) CV.sel = null;
  cvState().dirty[CV.kind] = true; touch(); cvLayers(); cvProps(); cvStatus(); cvDraw(true);
  CV.restoring = false; cvHistBtns();
}
function cvHistBtns(){ const h = cvHist(); if($("#cvUndo")){ $("#cvUndo").disabled = h.i <= 0; $("#cvRedo").disabled = h.i >= h.stack.length - 1 } }
function cvChanged(){ cvState().dirty[CV.kind] = true; cvMarkTouched(); touch(); cvStatus(); cvDraw(CV.sel === null); cvSnapHist() }
/* ---- shablonlar */
// built-in templates + the cover of every ready design for this format
function cvTplList(){
  const want = CV.kind === "yt" ? "long" : "short";
  const ds = (window.DESIGNS || []).filter(d => d.cover && d.cover[CV.kind] && (d.custom || d.kind === want));
  return CV_TPL.concat(ds.map(d => ["d:" + d.id, "★ " + d.name]));
}
function cvPalette(){
  $("#cvTpl").innerHTML = cvTplList().map(([k,l]) => `<div class="pal" data-tpl="${k}" title="Apply template"><div class="pv" style="background:#000;aspect-ratio:${CV.kind==="yt"?"16/9":"9/16"};height:auto"><canvas data-tplc="${k}" style="width:100%;height:100%"></canvas></div><div class="t">${esc(l)}</div></div>`).join("");
  $$("#cvTpl [data-tpl]").forEach(p => p.onclick = () => {
    const d = cvDesign(), keepBg = d.bg, n = cvTemplate(p.dataset.tpl, CV.kind);
    Object.assign(n.bg, {src: keepBg.src, fid: keepBg.fid, t: keepBg.t, zoom: keepBg.zoom, px: keepBg.px, py: keepBg.py});
    cvState().designs[CV.kind] = n; CV.sel = null; cvChanged(); cvLayers(); cvProps(); if(cvNarrow()) cvMTab("props") });
  cvPaletteDraw();
}
function cvPaletteDraw(){
  if(!CV.open) return;
  const [W, H] = CSIZE[CV.kind], d = cvDesign();
  $$("#cvTpl canvas").forEach(cn => {
    const n = cvTemplate(cn.dataset.tplc, CV.kind);
    Object.assign(n.bg, {src: d.bg.src, fid: d.bg.fid, t: d.bg.t, zoom: d.bg.zoom, px: d.bg.px, py: d.bg.py});
    const s = CV.kind === "yt" ? 0.16 : 0.09;
    cn.width = W*s; cn.height = H*s;
    const ctx = cn.getContext("2d"); ctx.save(); ctx.scale(s, s); drawCover(ctx, n, W, H, {export:true}); ctx.restore() });
}
/* ---- qatlamlar */
function cvLayerLabel(l){ return l.type === "text" ? "T  " + ((l.text || "").replace(/\*/g,"").replace(/\n/g," ").slice(0, 26) || "Text") : l.type === "image" ? "🖼  Image" :
  l.type === "icon" ? "★  " + (OVC().icon_labels[l.icon] || l.icon) : "■  " + ({rect:"Rectangle", circle:"Circle", arrow:"Arrow", line:"Line"}[l.shape]) }
function cvLayers(){
  const d = cvDesign();
  $("#cvLayers").innerHTML = [...d.layers].reverse().map(l => `<div class="el ${CV.sel===l.id?"on":""} ${l.hidden?"off":""}" data-id="${l.id}"><span class="nm">${esc(cvLayerLabel(l))}</span>
      <button class="tb" data-a="hide" title="Show / hide">${l.hidden?"○":"●"}</button><button class="tb" data-a="up" title="Bring forward">↑</button><button class="tb" data-a="down" title="Send backward">↓</button>
      <button class="tb" data-a="dup" title="Duplicate (Ctrl+D)">⧉</button><button class="tb d" data-a="del" title="Delete">✕</button></div>`).join("") +
    `<div class="el ${CV.sel===null?"on":""}" data-bg="1"><span class="sw" style="background:linear-gradient(135deg,${d.bg.color},${d.bg.color2})"></span><span class="nm"><b>Background</b> · ${d.bg.src === "clip" ? "video frame" : d.bg.src === "image" ? "image" : "color"}</span></div>`;
  $("#cvLayers [data-bg]").onclick = () => { CV.sel = null; cvLayers(); cvProps(); cvDraw(); if(cvNarrow()) cvMTab("props") };
  $$("#cvLayers [data-id]").forEach(row => row.onclick = ev => {
    const id = row.dataset.id, L = d.layers, i = L.findIndex(x => x.id === id), b = ev.target.closest("[data-a]"), a = b ? b.dataset.a : null;
    if(a === "del"){ L.splice(i,1); if(CV.sel === id) CV.sel = null }
    else if(a === "dup") cvDuplicate(id);
    else if(a === "hide") L[i].hidden = !L[i].hidden;
    else if(a === "up" && i < L.length-1) [L[i], L[i+1]] = [L[i+1], L[i]];
    else if(a === "down" && i > 0) [L[i], L[i-1]] = [L[i-1], L[i]];
    else { CV.sel = id; if(cvNarrow()) cvMTab("props") }
    if(a) cvChanged(); cvLayers(); cvProps(); cvDraw() });
}
function cvDuplicate(id){ const L = cvDesign().layers, i = L.findIndex(x => x.id === id); if(i < 0) return;
  const n = clone(L[i]); n.id = uid(); n.x = Math.min(0.97, n.x + 0.025); n.y = Math.min(0.97, n.y + 0.025); L.splice(i+1, 0, n); CV.sel = n.id; cvChanged(); cvLayers(); cvProps() }
function cvAdd(type){
  const d = cvDesign(), v = CV.kind === "vertical";
  let l;
  if(type === "text") l = T({text: cvTitle(), x:0.5, y:0.5, w: v ? 0.88 : 0.7, size: v ? 100 : 90});
  else if(type === "small") l = T({text:"Extra text", x:0.5, y:0.7, w:0.8, size: v ? 54 : 44, font:"Poppins Bold", upper:false, outline:0, shadow:0.05, accent_last:false});
  else if(type === "icon") l = I({x:0.5, y:0.5});
  else if(type === "shape") l = SH({});
  if(l){ d.layers.push(l); CV.sel = l.id; cvChanged(); cvLayers(); cvProps(); if(cvNarrow()) cvMTab("props") }
}
async function cvUploadImage(asLayer){
  const inp = document.createElement("input"); inp.type = "file"; inp.accept = "image/*";
  inp.onchange = async () => { const f = inp.files[0]; if(!f) return;
    await ensureProject();
    try{ const e = await uploadOne("images", f); S.p.files.images = S.p.files.images || []; S.p.files.images.push(e);
      const d = cvDesign();
      if(asLayer){ const l = {id:uid(), type:"image", fid:e.id, x:0.5, y:0.5, scale: CV.kind === "yt" ? 0.35 : 0.6, rot:0, opacity:1, shadow:0.4, border:0, border_color:"#FFFFFF", round:0, flip:false, hidden:false};
        d.layers.push(l); CV.sel = l.id; if(cvNarrow()) cvMTab("props") }
      else { d.bg.src = "image"; d.bg.fid = e.id; d.bg.zoom = 1; d.bg.px = d.bg.py = 0; CV.sel = null }
      cvChanged(); cvLayers(); cvProps();
    }catch(err){ alert(err.message) } };
  inp.click();
}
/* ---- xususiyatlar paneli */
function cvBox(id){ return CV.boxes.find(b => b.id === id) }
function cvAlign(where){
  const l = cvDesign().layers.find(x => x.id === CV.sel), b = cvBox(CV.sel); if(!l || !b) return;
  const [W, H] = CSIZE[CV.kind], m = 0.04;
  if(where === "l") l.x = (W*m + b.w/2) / W; if(where === "c") l.x = 0.5; if(where === "r") l.x = (W*(1-m) - b.w/2) / W;
  if(where === "t") l.y = (H*m + b.h/2) / H; if(where === "m") l.y = 0.5; if(where === "b") l.y = (H*(1-m) - b.h/2) / H;
  cvChanged(); cvProps();
}
function cvProps(){
  const d = cvDesign(), box = $("#cvProps"), [W, H] = CSIZE[CV.kind];
  const l = d.layers.find(x => x.id === CV.sel);
  const obj = l || d.bg;
  const fmtv = (k, v) => ["size","ls","border","stroke"].includes(k) ? v + "px" : ["rot","angle"].includes(k) ? v + "°" : k === "blur" ? v + "px" : k === "t" ? (+v).toFixed(2) + "s" :
    ["zoom","px","py","lh","pad"].includes(k) || (k === "outline" && l && l.type === "icon") || (k === "shadow" && l && l.type === "icon") ? (+v).toFixed(2) : Math.round(v*100) + "%";
  const rng = (k, min, max, step, label) => `<div class="fld"><label>${label} <b data-cv="${k}">${fmtv(k, obj[k])}</b></label><input type="range" data-k="${k}" min="${min}" max="${max}" step="${step}" value="${obj[k]}"></div>`;
  const col = (k, label) => `<div class="fld"><div class="lbl">${label}</div><div class="crow"><input type="color" data-k="${k}" value="${obj[k] || "#ffffff"}"><span class="hex">${esc((obj[k]||"").toUpperCase())}</span></div></div>`;
  const chk = (k, label) => `<label class="chk"><input type="checkbox" data-k="${k}" ${obj[k]?"checked":""}><span>${label}</span></label>`;
  const sel = (k, table) => `<select data-k="${k}">${Object.entries(table).map(([v,t]) => `<option value="${v}" ${String(obj[k])===v?"selected":""}>${esc(t)}</option>`).join("")}</select>`;
  const sec = (title, body, open = true) => `<details class="psec" ${open ? "open" : ""}><summary>${title}</summary><div class="pbody">${body}</div></details>`;
  let h = "";
  if(!l){
    const clips = (S.p && S.p.files.clips) || [], imgs = (S.p && S.p.files.images) || [];
    const dur = d.bg.fid && S.meta[d.bg.fid] ? S.meta[d.bg.fid].dur : 8;
    h = `<div class="ptitle">Background</div>` + sec("Source", `<div class="seg" id="cvBgSrc" style="width:100%">${[["clip","Video frame"],["image","Image"],["color","Color"]].map(([v,t]) => `<button type="button" class="${d.bg.src===v?"on":""}" data-v="${v}" style="flex:1">${t}</button>`).join("")}</div>
      ${d.bg.src === "clip" ? `<div class="fld" style="margin-top:10px"><label>Clip</label><select id="cvClip">${clips.map((c,i) => `<option value="${c.id}" ${c.id===d.bg.fid?"selected":""}>${LBL[i]} — ${esc(c.name)}</option>`).join("")}</select></div>
        <div class="fld"><label>Frame time <b data-cv="t">${(+d.bg.t).toFixed(2)}s</b></label><input type="range" data-k="t" min="0" max="${Math.max(0.1, dur - 0.05).toFixed(2)}" step="0.04" value="${d.bg.t}"></div>` : ""}
      ${d.bg.src === "image" ? `<div class="imgs" style="margin-top:10px"><button class="btn sm primary" id="cvBgUp" type="button">+ Upload image</button>
        ${imgs.map(im => `<img src="media/${S.p.id}/${im.id}" data-img="${im.id}" title="${esc(im.name)}" class="${im.id===d.bg.fid?"on":""}">`).join("")}</div>` : ""}
      ${d.bg.src === "color" ? `<div class="grid g2" style="margin-top:10px">${col("color","Color 1")}${col("color2","Color 2")}</div>${rng("angle",0,360,5,"Gradient angle")}` : ""}`);
    if(d.bg.src !== "color") h += sec("Framing", `${rng("zoom",1,3,0.01,"Zoom")}<div class="grid g2">${rng("px",-1,1,0.01,"Horizontal")}${rng("py",-1,1,0.01,"Vertical")}</div>`)
      + sec("Color correction", `<div class="grid g2">${rng("bright",0.3,1.6,0.01,"Brightness")}${rng("contrast",0.5,1.8,0.01,"Contrast")}${rng("sat",0,2,0.01,"Saturation")}${rng("blur",0,40,0.5,"Blur")}</div>`);
    h += sec("Effects", `<div class="grid g2"><div class="fld"><label>Dark gradient</label>${sel("overlay", {none:"None", left:"From left", right:"From right", bottom:"From bottom", top:"From top", full:"Whole frame"})}</div>${col("overlay_color","Gradient color")}</div>
      <div class="grid g2">${rng("overlay_a",0,1,0.01,"Gradient strength")}${rng("vignette",0,0.9,0.01,"Vignette")}</div>
      <div class="grid g2">${col("tint","Tint (color filter)")}${rng("tint_a",0,0.8,0.01,"Tint strength")}</div>`);
  } else {
    const b = cvBox(l.id) || {w:0, h:0};
    const num = (k, label, v, step) => `<div class="fld"><label>${label}</label><input type="number" data-num="${k}" value="${v}" step="${step||1}"></div>`;
    h = `<div class="ptitle">${esc(cvLayerLabel(l))}</div><div class="row2" style="margin:-4px 0 10px"><button class="btn sm" type="button" data-lact="dup">⧉ Duplicate</button><button class="btn sm danger" type="button" data-lact="del">✕ Delete</button></div>` +
      sec("Position", `<div class="grid g3">${num("x","X (px)", Math.round(l.x*W))}${num("y","Y (px)", Math.round(l.y*H))}${num("rot","Rotation °", l.rot||0)}</div>
        ${l.type === "shape" ? `<div class="grid g2">${num("w","Width (px)", Math.round(l.w*W))}${num("h","Height (px)", Math.round(l.h*H))}</div>` : `<div class="hint" style="margin:-4px 0 8px">Size: ${Math.round(b.w)} × ${Math.round(b.h)} px · coordinates are the center</div>`}
        <div class="lbl">Align to canvas</div>
        <div class="aligns">${[["l","⇤","Left"],["c","↔","Center horizontally"],["r","⇥","Right"],["t","⤒","Top"],["m","↕","Center vertically"],["b","⤓","Bottom"]].map(([k,t,ti]) => `<button class="tb" type="button" data-al="${k}" title="${ti}">${t}</button>`).join("")}
          <button class="tb" type="button" data-al="cm" title="Exact center">◎ Center</button></div>`);
    if(l.type === "text"){
      h += sec("Text", `<div class="fld"><label>Text — <b>*word*</b> in accent color, Enter — new line</label><textarea data-k="text" rows="3">${esc(l.text)}</textarea></div>
          <div class="fld"><label>Font</label><select data-k="font" style="font-family:${fontFamily(l.font)}">${fontOptions(l.font)}</select></div>
          ${rng("size",16,420,1,"Size")}<div class="grid g2"><div class="fld"><label>Alignment</label>${sel("align", {left:"Left", center:"Center", right:"Right"})}</div>${rng("w",0.2,1,0.01,"Max width")}</div>
          <div class="row2">${chk("upper","UPPERCASE")}${chk("accent_last","Last word in accent color")}</div>
          <div class="grid g2">${rng("ls",-5,30,0.5,"Letter spacing")}${rng("lh",0.8,1.6,0.01,"Line height")}</div>`)
        + sec("Colors", `<div class="grid g2">${col("color","Text color")}${col("accent","Accent color")}</div>`)
        + sec("Outline, shadow, neon", `<div class="grid g2">${col("outline_color","Outline color")}${rng("outline",0,0.2,0.005,"Outline")}</div>
          <div class="grid g2">${col("shadow_color","Shadow color")}${rng("shadow",0,0.2,0.005,"Shadow")}</div>
          <div class="grid g2">${col("glow_color","Glow color")}${rng("glow",0,1.5,0.05,"Glow (neon)")}</div>`)
        + sec("Background box", `${chk("bg","Box behind text")}<div class="grid g2">${col("bg_color","Box color")}${rng("bg_alpha",0,1,0.05,"Opacity")}</div>
          <div class="grid g2">${rng("radius",0,1,0.02,"Corner radius")}${rng("pad",0,1,0.02,"Padding")}</div>`, !!l.bg)
        + sec("Opacity", rng("opacity",0.1,1,0.05,"Opacity"), false);
    } else if(l.type === "image"){
      h += sec("Image", `<div class="grid g2">${rng("scale",0.05,1.5,0.01,"Size")}${rng("opacity",0.1,1,0.05,"Opacity")}</div>
          ${rng("round",0,1,0.02,"Corners (100% = circle)")}<div class="grid g2">${rng("shadow",0,1,0.05,"Shadow")}${rng("border",0,30,1,"Border")}</div>
          <div class="grid g2">${col("border_color","Border color")}<div class="fld"><div class="lbl">&nbsp;</div>${chk("flip","Mirror")}</div></div>
          <div class="hint">A transparent PNG (a person or an object) makes the cover much more lively.</div>`);
    } else if(l.type === "shape"){
      h += sec("Shape", `<div class="grid g2"><div class="fld"><label>Type</label>${sel("shape", {rect:"Rectangle", circle:"Circle", arrow:"Arrow", line:"Line"})}</div>${col("fill","Color")}</div>
          <div class="grid g2">${rng("alpha",0,1,0.05,"Fill opacity")}${rng("radius",0,1,0.02,"Corner radius")}</div>
          <div class="grid g2">${rng("stroke",0,30,1,"Stroke")}${col("stroke_color","Stroke color")}</div>${rng("opacity",0.1,1,0.05,"Opacity")}`);
    } else if(l.type === "icon"){
      h += sec("Icon", `<div class="icons">${Object.keys(OVC().icons).filter(k => k !== "hand").map(k => `<button type="button" data-icon="${k}" class="${l.icon===k?"on":""}" title="${esc(OVC().icon_labels[k]||k)}">${svgIcon(k, "currentColor", 22)}</button>`).join("")}</div>
          ${rng("size",20,700,1,"Size")}<div class="grid g2">${col("color","Color")}${col("outline_color","Outline color")}</div>
          <div class="grid g2">${rng("outline",0,6,0.25,"Outline")}${rng("shadow",0,3,0.1,"Shadow")}</div>${rng("opacity",0.1,1,0.05,"Opacity")}`);
    }
  }
  box.innerHTML = h;
  $$("#cvProps [data-k]").forEach(inp => { const k = inp.dataset.k;
    const h2 = () => { obj[k] = inp.type === "checkbox" ? inp.checked : inp.type === "range" ? +inp.value : inp.value;
      const lab = $(`#cvProps [data-cv="${k}"]`); if(lab) lab.textContent = fmtv(k, obj[k]);
      const hx = inp.parentElement.querySelector(".hex"); if(hx) hx.textContent = String(inp.value).toUpperCase();
      cvChanged(); if(k === "text") cvLayers() };
    inp.oninput = h2; inp.onchange = () => { h2(); if(["font","shape"].includes(k)) cvProps() } });
  $$("#cvProps [data-num]").forEach(inp => inp.onchange = inp.oninput = () => { const k = inp.dataset.num, v = +inp.value; if(isNaN(v)) return;
    if(k === "x") l.x = v / W; else if(k === "y") l.y = v / H; else if(k === "rot") l.rot = v; else if(k === "w") l.w = Math.max(1, v) / W; else if(k === "h") l.h = Math.max(1, v) / H;
    cvChanged() });
  $$("#cvProps [data-lact]").forEach(b => b.onclick = () => { if(b.dataset.lact === "dup") return cvDuplicate(l.id);
    d.layers = d.layers.filter(z => z.id !== l.id); CV.sel = null; cvChanged(); cvLayers(); cvProps() });
  $$("#cvProps [data-al]").forEach(b => b.onclick = () => { if(b.dataset.al === "cm"){ l.x = 0.5; l.y = 0.5; cvChanged(); cvProps() } else cvAlign(b.dataset.al) });
  $$("#cvProps [data-icon]").forEach(b => b.onclick = () => { l.icon = b.dataset.icon; cvChanged(); cvLayers(); cvProps() });
  if($("#cvBgSrc")) $$("#cvBgSrc button").forEach(b => b.onclick = () => { d.bg.src = b.dataset.v;
    if(d.bg.src === "clip" && !d.bg.fid && S.p && S.p.files.clips[0]) d.bg.fid = S.p.files.clips[0].id;
    if(d.bg.src === "clip" && S.p && !S.p.files.clips.some(c => c.id === d.bg.fid) && S.p.files.clips[0]) d.bg.fid = S.p.files.clips[0].id;
    if(d.bg.src === "image" && !(S.p && (S.p.files.images||[]).some(i => i.id === d.bg.fid))) d.bg.fid = (S.p && (S.p.files.images||[])[0] || {}).id || null;
    cvChanged(); cvProps(); cvLayers() });
  const cl = $("#cvClip"); if(cl) cl.onchange = () => { d.bg.fid = cl.value; d.bg.t = Math.min(d.bg.t, ((S.meta[cl.value]||{}).dur || 8) - 0.1); cvChanged(); cvProps() };
  const up = $("#cvBgUp"); if(up) up.onclick = () => cvUploadImage(false);
  $$("#cvProps [data-img]").forEach(im => im.onclick = () => { d.bg.fid = im.dataset.img; cvChanged(); cvProps() });
}
function cvPropsXY(){   // sudrab yurganda X / Y maydonlarini jonli yangilash
  const l = cvDesign().layers.find(x => x.id === CV.sel); if(!l) return;
  const [W, H] = CSIZE[CV.kind];
  const ix = $('#cvProps [data-num="x"]'), iy = $('#cvProps [data-num="y"]');
  if(ix) ix.value = Math.round(l.x*W); if(iy) iy.value = Math.round(l.y*H);
}
/* ---- kanvasda sichqoncha: surish, kattalashtirish, yo'naltiruvchi chiziqlar */
function cvSnapMove(l, nx, ny, alt){
  const [W, H] = CSIZE[CV.kind], b = cvBox(l.id);
  CV.guides = null;
  if(alt || !b) return [nx, ny];
  const thr = SNAP_PX / CV.k, m = 0.04;
  const tx = [{v:0}, {v:W/2, c:1}, {v:W}, {v:W*m}, {v:W*(1-m)}], ty = [{v:0}, {v:H/2, c:1}, {v:H}, {v:H*m}, {v:H*(1-m)}];
  for(const o of CV.boxes){ if(o.id === l.id) continue;
    tx.push({v:o.cx, c:1}, {v:o.cx - o.w/2}, {v:o.cx + o.w/2}); ty.push({v:o.cy, c:1}, {v:o.cy - o.h/2}, {v:o.cy + o.h/2}) }
  const best = (pos, half, targets) => { let r = null;
    for(const off of [0, -half, half]) for(const t of targets){ const dd = t.v - (pos + off);
      if(Math.abs(dd) < thr && (!r || Math.abs(dd) < Math.abs(r.d))) r = {d: dd, line: t.v} }
    return r };
  const sx = best(nx, b.w/2, tx), sy = best(ny, b.h/2, ty);
  if(sx) nx += sx.d; if(sy) ny += sy.d;
  CV.guides = {x: sx ? sx.line : null, y: sy ? sy.line : null};
  return [nx, ny];
}
function cvDrawGuides(ctx, W, H, k){
  const g = CV.guides; if(!g) return;
  ctx.save(); ctx.strokeStyle = "#FF2BD6"; ctx.lineWidth = 2/k; ctx.setLineDash([]);
  ctx.shadowColor = "rgba(0,0,0,.6)"; ctx.shadowBlur = 3/k;
  if(g.x !== null){ ctx.beginPath(); ctx.moveTo(g.x, 0); ctx.lineTo(g.x, H); ctx.stroke() }
  if(g.y !== null){ ctx.beginPath(); ctx.moveTo(0, g.y); ctx.lineTo(W, g.y); ctx.stroke() }
  ctx.restore();
}
function cvBindCanvas(){
  const c = $("#cvCanvas");
  const pt = ev => { const r = c.getBoundingClientRect(); return [(ev.clientX - r.left) * c.width / r.width, (ev.clientY - r.top) * c.height / r.height] };
  const local = (bx, x, y) => { const a = -bx.rot*Math.PI/180, dx = x - bx.cx, dy = y - bx.cy; return [dx*Math.cos(a) - dy*Math.sin(a), dx*Math.sin(a) + dy*Math.cos(a)] };
  const onHandle = (b, x, y) => { const k = 1 / CV.k, [lx, ly] = local(b, x, y); const tol = (CV_TOUCH ? 26 : 14)*k; return Math.abs(lx - b.w/2 - 6*k) < tol && Math.abs(ly - b.h/2 - 6*k) < tol };
  c.onpointerdown = ev => {
    const [x, y] = pt(ev), d = cvDesign(), k = 1 / CV.k;
    const sb = cvBox(CV.sel);
    if(sb && onHandle(sb, x, y)){ const l = d.layers.find(z => z.id === CV.sel);
      CV.drag = {mode:"scale", l, d0: Math.hypot(x - sb.cx, y - sb.cy), snap: clone(l)}; c.setPointerCapture(ev.pointerId); return }
    const hit = [...CV.boxes].reverse().find(b => { const [lx, ly] = local(b, x, y); const pad = (CV_TOUCH ? 12 : 4)*k; return Math.abs(lx) <= b.w/2 + pad && Math.abs(ly) <= b.h/2 + pad });
    if(hit){ const l = d.layers.find(z => z.id === hit.id); CV.sel = hit.id;
      CV.drag = {mode:"move", l, x0:x, y0:y, cx:hit.cx, cy:hit.cy}; c.setPointerCapture(ev.pointerId); cvLayers(); cvProps() }
    else if(CV.sel !== null){ CV.sel = null; cvLayers(); cvProps() }
    cvDraw();
  };
  c.onpointermove = ev => {
    const [x, y] = pt(ev), [W, H] = CSIZE[CV.kind];
    $("#cvCoord").textContent = `x ${Math.round(x)} · y ${Math.round(y)}`;
    if(!CV.drag){ const sb = cvBox(CV.sel);
      c.style.cursor = sb && onHandle(sb, x, y) ? "nwse-resize" : CV.boxes.some(b => { const [lx, ly] = local(b, x, y); return Math.abs(lx) <= b.w/2 && Math.abs(ly) <= b.h/2 }) ? "move" : "default";
      return }
    const D = CV.drag, l = D.l;
    if(D.mode === "move"){
      const [nx, ny] = cvSnapMove(l, D.cx + (x - D.x0), D.cy + (y - D.y0), ev.altKey);
      l.x = nx / W; l.y = ny / H; cvPropsXY();
      $("#cvCoord").textContent = `X ${Math.round(nx)} · Y ${Math.round(ny)}` + (CV.guides && (CV.guides.x !== null || CV.guides.y !== null) ? "  · snapped (Alt — disable)" : "");
    } else { const f = Math.max(0.1, Math.hypot(x - l.x*W, y - l.y*H) / Math.max(1, D.d0)), s = D.snap;
      if(l.type === "text") l.size = Math.round(Math.max(12, s.size*f));
      else if(l.type === "icon") l.size = Math.round(Math.max(16, s.size*f));
      else if(l.type === "image") l.scale = Math.max(0.03, s.scale*f);
      else if(l.type === "shape"){ l.w = Math.max(0.01, s.w*f); l.h = Math.max(0.005, s.h*f) } }
    cvDraw();
  };
  c.onpointerup = c.onpointercancel = () => { if(CV.drag){ CV.drag = null; CV.guides = null; cvChanged(); cvProps() } };
  c.onpointerleave = () => { if(!CV.drag) $("#cvCoord").textContent = "" };
  c.ondblclick = () => { const t = $("#cvProps textarea[data-k=text]"); if(t){ t.focus(); t.select() } };
  window.addEventListener("keydown", ev => {
    if(!CV.open) return;
    const tag = document.activeElement && document.activeElement.tagName;
    const typing = ["INPUT","TEXTAREA","SELECT"].includes(tag);
    if((ev.ctrlKey || ev.metaKey) && !typing){
      if(ev.key.toLowerCase() === "z"){ ev.preventDefault(); cvUndo(ev.shiftKey ? 1 : -1); return }
      if(ev.key.toLowerCase() === "y"){ ev.preventDefault(); cvUndo(1); return }
      if(ev.key.toLowerCase() === "d" && CV.sel){ ev.preventDefault(); cvDuplicate(CV.sel); return }
      if(ev.key.toLowerCase() === "s"){ ev.preventDefault(); $("#cvSave").click(); return }
    }
    if(typing) return;
    if(ev.key === "Escape"){ if(CV.sel){ CV.sel = null; cvLayers(); cvProps(); cvDraw() } else closeStudio(); return }
    const d = cvDesign(), l = d.layers.find(z => z.id === CV.sel); if(!l) return;
    const [W, H] = CSIZE[CV.kind], st = ev.shiftKey ? 10 : 1;
    const mv = {ArrowLeft:[-st,0], ArrowRight:[st,0], ArrowUp:[0,-st], ArrowDown:[0,st]}[ev.key];
    if(mv){ l.x += mv[0]/W; l.y += mv[1]/H; ev.preventDefault(); cvChanged(); cvPropsXY() }
    if(ev.key === "Delete" || ev.key === "Backspace"){ d.layers = d.layers.filter(z => z.id !== l.id); CV.sel = null; ev.preventDefault(); cvChanged(); cvLayers(); cvProps() }
  });
}
function cvMarkTouched(){ const c = cvState(); c.touched = c.touched || {}; c.touched[CV.kind] = true }

/* ------------------------------------------------------------ saqlash / eksport */
async function cvRender(kind, mime, q){
  const d = cvDesign(kind), [W, H] = CSIZE[kind];
  await cvAssetsReady(d);
  await new Promise(r => setTimeout(r, 60));
  const c = document.createElement("canvas"); c.width = W; c.height = H;
  drawCover(c.getContext("2d"), d, W, H, {export:true});
  return new Promise(r => c.toBlob(r, mime || "image/jpeg", q || 0.92));
}
async function cvSave(kind, quiet){
  kind = kind || CV.kind;
  await ensureProject();
  let blob = await cvRender(kind, "image/jpeg", 0.92);
  if(blob.size > 1.9e6) blob = await cvRender(kind, "image/jpeg", 0.8);      // YouTube: ≤ 2 MB
  const r = await fetch(`api/cover?id=${S.p.id}&kind=${kind}`, {method:"POST", body:blob});
  const j = await r.json(); if(!r.ok) throw new Error(j.error || "not saved");
  S.p.covers = S.p.covers || {}; S.p.covers[kind] = j.cover;
  cvState().dirty[kind] = false; touch(); cvStatus();
  if(!quiet) toast((kind === "yt" ? "YouTube" : "Vertical") + " cover saved ✓");
}
/* render oldidan: muharrirda ochilgan, lekin saqlanmagan dizaynlar saqlanadi */
async function cvBeforeRender(){
  const c = cvState(); if(c.use === false) return;
  for(const kind of Object.keys(c.designs)){
    const saved = S.p && S.p.covers && S.p.covers[kind];
    if(c.dirty[kind] || (!saved && c.touched && c.touched[kind])) await cvSave(kind, true);
  }
}
async function cvDownload(){
  const blob = await cvRender(CV.kind, "image/png");
  const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = `cover_${CV.kind}.png`; a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 3000);
}
function initCover(){
  cvBindCanvas();
  $$("#cvMTabs button").forEach(b => b.onclick = () => cvMTab(b.dataset.mt));
  $("#cvAddText").onclick = () => cvAdd("text");
  $("#cvAddSmall").onclick = () => cvAdd("small");
  $("#cvAddImg").onclick = () => { cvMarkTouched(); cvUploadImage(true) };
  $("#cvAddShape").onclick = () => cvAdd("shape");
  $("#cvAddIcon").onclick = () => cvAdd("icon");
  $("#cvUndo").onclick = () => cvUndo(-1); $("#cvRedo").onclick = () => cvUndo(1);
  $("#cvClose").onclick = closeStudio;
  $("#cvSave").onclick = async () => { cvMarkTouched(); try{ await cvSave(CV.kind); renderCover() } catch(e){ alert(e.message) } };
  $("#cvDl").onclick = cvDownload;
  $("#cvReset").onclick = async () => { if(!confirm("The cover design and saved image for this format will be deleted — the automatic cover will be used.")) return;
    delete cvState().designs[CV.kind]; delete cvState().dirty[CV.kind];
    if(S.p && S.p.covers && S.p.covers[CV.kind]){ await api("api/cover/delete", {id:S.p.id, kind:CV.kind}); delete S.p.covers[CV.kind] }
    CV.hist[CV.kind] = null; CV.sel = null; touch(); cvDesign(); cvHistInit(); cvStudioRender(); renderCover() };
  $("#cvUse").onchange = () => { cvState().use = $("#cvUse").checked; touch() };
  $("#cvIntro").onchange = () => { cvState().intro = +$("#cvIntro").value; touch() };
}

/* ------------------------------------------------------------ yakuniy ko'rinish: muqova + video */
function renderFinal(r, box){
  const m = r.manifest; if(!m || !box) return;
  const f = x => `file/${S.p.id}/${r.n}/${encodeURIComponent(x)}?v=${encodeURIComponent(m.cover_updated || m.created || "")}`;
  const thY = (m.thumbnails||[]).find(t => t.width > t.height), thV = (m.thumbnails||[]).find(t => t.height > t.width);
  const wide = m.outputs.find(o => o.width > o.height), tall = m.outputs.find(o => o.height > o.width);
  const title = (S.st.yt.title || m.title || "Video title").trim();
  const chan = S.cfg.youtube && S.cfg.youtube.auth && S.cfg.youtube.auth.channel || "Your channel";
  let h = `<div class="final">`;
  if(wide){
    h += `<div class="fcol"><div class="fl">YouTube — home / search</div>
      <div class="ytcard"><div class="ytth">${thY ? `<img src="${f(thY.file)}">` : `<div class="noth">no cover</div>`}<span class="dur">${mmss(wide.duration)}</span></div>
        <div class="ytmeta"><span class="av">${esc(chan[0] || "K")}</span><div><b>${esc(title)}</b><small>${esc(chan)}<br>0 views · just now</small></div></div></div>
      <div class="fl" style="margin-top:14px">YouTube — player (cover → video)</div>
      <video src="${f(wide.file)}" ${thY ? `poster="${f(thY.file)}"` : ""} controls preload="none" class="fvid"></video></div>`;
  }
  if(tall){
    h += `<div class="fcol"><div class="fl">Shorts / Reels / TikTok — on a phone</div>
      <div class="phone"><video src="${f(tall.file)}" ${thV ? `poster="${f(thV.file)}"` : ""} controls preload="none" playsinline></video>
        <div class="pui"><div class="pt">${esc(title)}</div><div class="pr">${["like","comment","share"].map(k => svgIcon(k, "#fff", 26)).join("")}</div></div></div>
      ${thV ? `<div class="fl" style="margin-top:10px">Profile grid</div><div class="grid3">${[0,1,2].map(i => `<div style="aspect-ratio:9/16;background:#222 ${i===0 ? `url('${f(thV.file)}') center/cover` : ""};border-radius:6px"></div>`).join("")}</div>` : ""}</div>`;
  }
  h += `</div><div class="row2" style="margin-top:12px"><button class="btn sm" data-apply="${r.n}">Apply the current cover to this variant</button>
    <span class="hint" style="margin:0">Change the cover in section 8 and press this — no need to re-render the video</span></div>`;
  box.innerHTML = h;
  box.querySelector("[data-apply]").onclick = async () => {
    try{ await cvBeforeRender(); const j = await api("api/run/cover", {id:S.p.id, run:r.n}); r.manifest = j.manifest; toast("Cover applied to the variant ✓"); renderResults() }
    catch(e){ alert(e.message) } };
}
