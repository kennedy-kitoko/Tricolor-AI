(() => {
  const params = new URLSearchParams(location.search);
  const session = params.get("session");
  if (session) {
    const frame = document.getElementById("history-frame");
    const url = new URL(frame.src);
    url.searchParams.set("session", session);
    frame.src = url.href;
  }
  const notice = document.getElementById("country-camera-required");
  const style = document.createElement("style");
  style.textContent = ".country-needs-camera .view.active{display:none}";
  document.head.append(style);
  function sync() {
    const view = location.hash.slice(1) || "live";
    const scoped = ["live", "zones", "metrics", "alerts", "settings", "recordings", "library"];
    const blocked = Boolean(trafficCountry.get() && !params.has("analysis") && scoped.includes(view));
    document.body.classList.toggle("country-needs-camera", blocked);
    notice.hidden = !blocked;
  }
  trafficCountry.watch(document.getElementById("workspace-country"), () => {
    if (params.has("analysis")) location.assign("/room");
    else sync();
  });
  window.addEventListener("traffic-view-change", sync);
  window.addEventListener("hashchange", sync);
  sync();
})();
