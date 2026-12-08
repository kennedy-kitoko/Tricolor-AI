"use strict";
window.renderMovementGuide = (() => {
  const svg = document.querySelector("#movement-guide");
  const path = svg.querySelector("path");
  const arrows = svg.querySelector("g");
  const draw = document.querySelector("#movement-draw");
  const save = document.querySelector("#movement-save");
  const reset = document.querySelector("#movement-reset");
  const status = document.querySelector("#movement-instructions");
  let key, endpoints, draft, saved, signature, route, publish, drag;
  const ns = "http://www.w3.org/2000/svg";
  function paint() {
    const next = JSON.stringify([svg.getAttribute("viewBox"), endpoints, draft ?? saved]);
    svg.toggleAttribute("hidden", !endpoints);
    if (next === signature) return;
    signature = next;
    arrows.replaceChildren();
    if (!endpoints) { path.removeAttribute("d"); return; }
    const points = [endpoints[0], ...(draft ?? saved ?? []), endpoints[1]];
    path.setAttribute("d", points.map(([x,y], i) => (i ? "L" : "M") + x + "," + y).join(" "));
    const length = path.getTotalLength();
    const step = Math.max(svg.viewBox.baseVal.width / 36, length / 45);
    for (let offset = step * .6; offset < length; offset += step) {
      const p = path.getPointAtLength(offset), q = path.getPointAtLength(Math.min(length, offset + 2));
      const angle = Math.atan2(q.y-p.y, q.x-p.x)*180/Math.PI;
      const arrow = document.createElementNS(ns, "path");
      arrow.setAttribute("d", "M-7,-5 L7,0 L-7,5 Z");
      arrow.setAttribute("transform", "translate("+p.x+" "+p.y+") rotate("+angle+") scale("+svg.viewBox.baseVal.width/850+")");
      arrows.append(arrow);
    }
    const handles = points.length===2 ? [points[0], points[0].map((value,i)=>(value+points[1][i])/2), points[1]] : points;
    for (const [x,y] of handles) {
      const point = document.createElementNS(ns, "circle");
      point.setAttribute("cx", x); point.setAttribute("cy", y);
      point.setAttribute("r", svg.viewBox.baseVal.width / 145);
      arrows.append(point);
    }
  }
  function editing(points) {
    draft = points;
    svg.classList.toggle("editing", !!draft);
    save.hidden = status.hidden = !draft;
    paint();
  }
  draw.onclick = () => editing([...(saved || [])]);
  reset.onclick = () => {
    try { localStorage.removeItem(key); } catch {}
    saved = null; publish?.(route, []); editing(null);
  };
  function savePath() {
    saved = draft.slice();
    publish?.(route, saved);
    try { localStorage.setItem(key, JSON.stringify(saved)); } catch {}
  }
  save.onclick = () => { if (draft) { savePath(); editing(null); } };
  function pointer(event, clamp = false) {
    const matrix = svg.getScreenCTM();
    if (!matrix) return null;
    const {x,y} = new DOMPoint(event.clientX,event.clientY).matrixTransform(matrix.inverse());
    const {width,height} = svg.viewBox.baseVal;
    if (!clamp && (x<0 || y<0 || x>width || y>height)) return null;
    return [Math.round(Math.max(0,Math.min(width,x))), Math.round(Math.max(0,Math.min(height,y)))];
  }
  svg.addEventListener("dblclick", event => { if (draft) { event.preventDefault(); save.click(); } });
  svg.addEventListener("pointerdown", event => {
    if (event.button !== 0 || event.detail > 1 || !endpoints) return;
    const point = pointer(event);
    if (!point) return;
    const existing = draft ?? saved ?? [];
    const tolerance = 12 / Math.max(.001, Math.hypot(svg.getScreenCTM().a,svg.getScreenCTM().b));
    let index = existing.findIndex(p => Math.hypot(p[0]-point[0],p[1]-point[1]) < tolerance);
    const next = [...existing];
    if (index < 0) {
      if (next.length >= 80) return;
      const all = [endpoints[0],...next,endpoints[1]];
      let nearest = tolerance, insertion = -1;
      for (let i = 0; i < all.length-1; i++) {
        const [x,y] = all[i], dx=all[i+1][0]-x, dy=all[i+1][1]-y;
        const t=Math.max(0,Math.min(1,((point[0]-x)*dx+(point[1]-y)*dy)/(dx*dx+dy*dy || 1)));
        const d=Math.hypot(point[0]-x-t*dx,point[1]-y-t*dy);
        if(d<nearest){nearest=d;insertion=i;}
      }
      if (insertion < 0 && !draft) return;
      index = insertion < 0 ? next.length : insertion;
      next.splice(index,0,point);
    }
    event.preventDefault();
    editing(next);
    drag={id:event.pointerId,index};
    svg.setPointerCapture(event.pointerId);
  });
  svg.addEventListener("pointermove",event=>{
    if(!draft || drag?.id!==event.pointerId)return;
    const point=pointer(event,true);
    if(point){draft[drag.index]=point;paint();}
  });
  svg.addEventListener("pointerup", event => {
    if (drag?.id !== event.pointerId) return;
    drag = null;
    if (draft && JSON.stringify(draft) !== JSON.stringify(saved ?? [])) savePath();
  });
  for (const type of ["pointercancel","lostpointercapture"]) {
    svg.addEventListener(type, event => {
      if (drag?.id !== event.pointerId) return;
      drag = null;
      editing(null);
    });
  }
  document.addEventListener("keydown", event => {
    if (event.key === "Escape" && draft) editing(null);
  });
  return (data, send) => {
    publish = send;
    route = data.video_layer?.route || "";
    const [from,to] = route.split(" → ");
    const size = data.frame_size;
    const lines = data.video_layer_geometry || {};
    const a = lines[from], b = lines[to];
    const valid = !!(data.source && size?.[0] > 0 && size?.[1] > 0 && a?.length === 2 && b?.length === 2);
    const nextKey = valid ? "traffic-movement:" + JSON.stringify([data.camera_id, data.source, data.profile_name, route, size, a, b]) : null;
    if (key !== nextKey) {
      drag = null;
      key = nextKey; saved = null;
      try { if(key) saved = JSON.parse(localStorage.getItem(key)); } catch {}
      if (!Array.isArray(saved) || !saved.every(p => Array.isArray(p) && p.length === 2 && p.every(Number.isFinite))) saved = null;
      if (valid) publish?.(route, saved || []);
      editing(null);
    }
    const midpoint = line => line[0].map((value,i) => (value+line[1][i])/2);
    endpoints = valid ? [midpoint(a),midpoint(b)] : null;
    draw.disabled = reset.disabled = !valid;
    if (valid) svg.setAttribute("viewBox", "0 0 "+size.join(" "));
    paint();
  };
})();
