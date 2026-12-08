"use strict";
(() => {
  const panel = document.querySelector("#hardware-metrics");
  const labels = {
    fr: ["Matériel du serveur","Système","Processeurs logiques","Charge CPU sur 1, 5 et 15 min","RAM utilisée","Swap utilisé","Vidéos et modèles","Profils de zones","Exports","Indisponible","libres","GPU","Pilote","VRAM"],
    en: ["Server hardware","System","Logical CPUs","CPU load over 1, 5 and 15 min","RAM used","Swap used","Videos and models","Zone profiles","Exports","Unavailable","free","GPU","Driver","VRAM"],
    pt: ["Hardware do servidor","Sistema","Processadores lógicos","Carga da CPU em 1, 5 e 15 min","RAM usada","Swap usado","Vídeos e modelos","Perfis de zonas","Exportações","Indisponível","livres","GPU","Controlador","VRAM"],
  };
  function render(data) {
    const language = document.querySelector("[data-interface-language]")?.value || "fr";
    const [title, system, cpus, load, ram, swap, files, zones, exports, unavailable, free, gpu, driver, vram] = labels[language] || labels.fr;
    document.querySelector("#hardware-title").textContent = title;
    document.querySelector("#hardware-window").setAttribute("aria-label",
      {fr:"Période du monitoring", en:"Monitoring period", pt:"Período da monitorização"}[language] || "Monitoring period");
    const number = new Intl.NumberFormat(language, {maximumFractionDigits: 1});
    const size = bytes => number.format(bytes / 1073741824) + " GiB";
    const rows = [];
    if (data) {
      const memory = data.memory;
      rows.push([system, data.system + " · " + data.architecture], [cpus, data.logical_cpus ?? unavailable],
        [load, data.load?.map(x => number.format(x)).join(" / ") ?? unavailable],
        [ram, memory ? size(memory.total - memory.available) + " / " + size(memory.total) : unavailable],
        [swap, memory ? size(memory.swap_total - memory.swap_free) + " / " + size(memory.swap_total) : unavailable]);
      for (const [key, label] of [["data",files],["zones",zones],["exports",exports]]) {
        const disk = data.storage[key];
        rows.push([label, disk ? size(disk.free) + " " + free + " / " + size(disk.total) : unavailable]);
      }
      if (!data.gpus?.length) rows.push([gpu, unavailable]);
      for (const card of data.gpus || []) {
        rows.push([gpu, card.name + " · " + driver + " " + card.driver],
          [vram, card.memory_used_mib + " / " + card.memory_total_mib + " MiB"],
          ["GPU · % / °C / W", [card.utilization,card.temperature_c,card.power_w].map(
            x => x && Number.isFinite(Number(x)) ? number.format(Number(x)) : "—").join(" / ")]);
      }
    } else rows.push([title, unavailable]);
    panel.replaceChildren(...rows.flatMap(([name, value]) => {
      const dt = document.createElement("dt"), dd = document.createElement("dd");
      dt.textContent = name; dd.textContent = value;
      return [dt, dd];
    }));
  }
  const charts = document.querySelector("#hardware-charts");
  const period = document.querySelector("#hardware-window");
  let chartKey = "";
  function renderCharts(samples) {
    const lang = document.querySelector("[data-interface-language]")?.value || "fr";
    const key = [period.value, lang, samples.at(-1)?.timestamp].join(":");
    if (key === chartKey) return;
    const chart = new Image();
    chart.alt = document.querySelector("#hardware-title").textContent;
    chart.style.cssText = "display:block;width:100%;grid-column:1/-1";
    chart.onload = () => { if (key === chartKey) charts.replaceChildren(chart); };
    chart.onerror = () => { if (key === chartKey) chartKey = ""; };
    chartKey = key;
    chart.src = "/api/hardware/chart.svg?" + new URLSearchParams({
      seconds: period.value, lang, sample: samples.at(-1)?.timestamp || 0,
    });
  }
  period.addEventListener("change", () => refresh());
  let pending = false;
  async function refresh() {
    if (location.hash !== "#monitoring" || document.hidden || pending) return;
    pending = true;
    try {
      const windowValue = period.value;
      const response = await fetch("/api/hardware/history?seconds="+encodeURIComponent(windowValue), {cache:"no-store"});
      if (!response.ok) throw new Error(response.status);
      const samples = await response.json();
      render(samples.at(-1));
      renderCharts(samples);
    } catch { render(null); charts.replaceChildren(); chartKey = ""; }
    finally { pending = false; }
  }
  window.addEventListener("traffic-view-change", refresh);
  document.addEventListener("change", event => {
    if (event.target.matches("[data-interface-language]")) setTimeout(refresh, 0);
  });
  setInterval(refresh, 5000);
  refresh();
})();
