(() => {
  const $ = (id) => document.getElementById(id);
  const phases = [
    { code: "ETWT", label: "Est–ouest · tout droit", routes: ["route-etwt", "route-etwt-back"] },
    { code: "NTST", label: "Nord–sud · tout droit", routes: ["route-ntst", "route-ntst-back"] },
    { code: "ELWL", label: "Est–ouest · tourne-à-gauche", routes: ["route-elwl", "route-elwl-back"] },
    { code: "NLSL", label: "Nord–sud · tourne-à-gauche", routes: ["route-nlsl", "route-nlsl-back"] },
  ];
  let settings = { ETWT: 20, NTST: 20, ELWL: 10, NLSL: 10, yellow: 5, red: 2 };
  let phaseIndex = 0;
  const delay = (seconds) => new Promise((resolve) => setTimeout(resolve, seconds * 1000));

  async function loadSettings() {
    try {
      const response = await fetch("/api/state", { cache: "no-store" });
      if (!response.ok) return;
      const { adaptive = {} } = await response.json();
      for (const phase of phases) settings[phase.code] = Number(adaptive.phase_green_times?.[phase.code] ?? settings[phase.code]);
      settings.yellow = Number(adaptive.yellow_time ?? settings.yellow);
      settings.red = Number(adaptive.all_red_time ?? settings.red);
      for (const phase of phases) {
        const input = $(`phase-${phase.code.toLowerCase()}`);
        if (input && !input.dataset.dirty) input.value = settings[phase.code];
      }
      if ($("phase-yellow") && document.activeElement !== $("phase-yellow")) $("phase-yellow").value = settings.yellow;
      if ($("phase-all-red") && document.activeElement !== $("phase-all-red")) $("phase-all-red").value = settings.red;
    } catch { /* The demo remains usable while the API is unavailable. */ }
  }

  function showSignal(color, phase, seconds) {
    $("phase-code").textContent = phase?.code ?? "TRANSITION";
    $("phase-description").textContent = phase?.label ?? (color === "yellow" ? "Transition jaune" : "Tout rouge · sécurité");
    $("phase-state").lastChild.textContent = color === "green" ? ` Vert · ${seconds}s` : color === "yellow" ? " Jaune" : " Tout rouge";
    for (const lamp of ["red", "yellow", "green"]) $(`signal-${lamp}`).classList.toggle("active", lamp === color);
    const activeRoutes = new Set(phase?.routes || []);
    document.querySelectorAll(".phase-route").forEach((route) => route.classList.toggle("active", color === "green" && activeRoutes.has(route.id)));
    if (color !== "green") $("phase-cars")?.replaceChildren();
  }

  function animateCars(phase, duration) {
    const group = $("phase-cars");
    if (!group) return;
    group.replaceChildren();
    const svgNS = "http://www.w3.org/2000/svg";
    for (let index = 0; index < 5; index++) {
      const car = document.createElementNS(svgNS, "rect");
      car.setAttribute("width", "19"); car.setAttribute("height", "10"); car.setAttribute("rx", "3"); car.setAttribute("fill", "#f7fff8"); car.setAttribute("stroke", "#09100c"); car.setAttribute("stroke-width", "2");
      const motion = document.createElementNS(svgNS, "animateMotion");
      motion.setAttribute("dur", `${Math.max(duration, 2)}s`); motion.setAttribute("begin", `${-(index * duration / 5)}s`); motion.setAttribute("repeatCount", "indefinite"); motion.setAttribute("rotate", "auto");
      const path = document.createElementNS(svgNS, "mpath"); path.setAttributeNS("http://www.w3.org/1999/xlink", "href", `#${phase.routes[index % phase.routes.length]}`); motion.append(path); car.append(motion); group.append(car);
    }
  }

  async function runCycle() {
    while (true) {
      await loadSettings();
      const phase = phases[phaseIndex];
      const green = Math.max(1, Number(settings[phase.code]) || 1);
      showSignal("green", phase, green); animateCars(phase, green); await delay(green);
      if (settings.yellow > 0) { showSignal("yellow", phase); await delay(settings.yellow); }
      if (settings.red > 0) { showSignal("red", null); await delay(settings.red); }
      phaseIndex = (phaseIndex + 1) % phases.length;
    }
  }

  document.querySelectorAll(".phase-time-grid input").forEach((input) => input.addEventListener("input", () => { input.dataset.dirty = "true"; }));
  $("save-phase-settings")?.addEventListener("click", async () => {
    const values = Object.fromEntries(phases.map((phase) => [phase.code, Number($(`phase-${phase.code.toLowerCase()}`).value)]));
    const yellow = Number($("phase-yellow").value), allRed = Number($("phase-all-red").value);
    if (Object.values(values).some((value) => !Number.isFinite(value) || value < 1 || value > 300) || !Number.isFinite(yellow) || yellow < 0 || yellow > 30 || !Number.isFinite(allRed) || allRed < 0 || allRed > 30) {
      $("phase-settings-status").textContent = "Vert : 1 à 300 s · jaune et tout rouge : 0 à 30 s."; return;
    }
    try {
      const response = await fetch("/api/control", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ action: "save_config", payload: { phase_green_times: values, yellow_time: yellow, all_red_time: allRed } }) });
      const body = await response.json(); if (!response.ok) throw new Error(body.detail || "Enregistrement impossible.");
      settings = { ...settings, ...values, yellow, red: allRed };
      $("phase-settings-status").textContent = "Durées enregistrées.";
      document.querySelectorAll(".phase-time-grid input").forEach((input) => delete input.dataset.dirty);
    } catch (error) { $("phase-settings-status").textContent = error.message; }
  });

  runCycle();
})();
