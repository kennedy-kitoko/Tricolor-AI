(() => {
  const key = "traffic-supervision-country";
  const names = new Intl.DisplayNames(["fr"], {type: "region"});
  const get = () => localStorage.getItem(key) || "";
  function roomLink(anchor, country) {
    if (!anchor) return;
    const url = new URL(anchor.href);
    if (country) url.searchParams.set("country", country);
    else url.searchParams.delete("country");
    anchor.href = url.pathname + url.search + url.hash;
  }
  function useLinkCountry() {
    const country = new URLSearchParams(location.search).get("country");
    if (country && /^[A-Z]{2}$/.test(country)) localStorage.setItem(key, country);
  }
  function populate(select, codes) {
    for (const code of new Set(codes)) {
      if (!code || !/^[A-Z]{2}$/.test(code)) continue;
      if (![...select.options].some(option => option.value === code)) {
        select.add(new Option(names.of(code), code));
      }
    }
  }
  function bind(select, onChange) {
    populate(select, [get()]);
    select.value = get();
    select.addEventListener("change", () => {
      localStorage.setItem(key, select.value);
      onChange();
    });
    window.addEventListener("storage", event => {
      if (event.key !== key) return;
      populate(select, [get()]);
      select.value = get();
      onChange();
    });
  }
  const label = code => code === "unknown" ? "Pays non renseigné" : code ? names.of(code) : "Tous les pays";
  function watch(status, onChange) {
    function update() {
      status.textContent = label(get());
      onChange?.();
    }
    status.textContent = label(get());
    window.addEventListener("storage", event => { if (event.key === key) update(); });
  }
  window.trafficCountry = {bind, get, populate, label, watch, roomLink, useLinkCountry};
})();
