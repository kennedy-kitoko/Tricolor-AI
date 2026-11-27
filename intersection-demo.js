(() => {
  const svg = document.querySelector('.intersection-map');
  const section = document.querySelector('.intersection-demo');
  if (!svg || !section) return;

  const directions = ['N', 'S', 'E', 'W'];
  const exits = Object.fromEntries(directions.map(direction => [direction, 0]));
  const classes = Object.fromEntries(directions.map(direction => [direction, { car: 0, bus: 0, moto: 0 }]));

  function updateEntryCounts() {
    const counts = { N: 0, S: 0, E: 0, W: 0 };
    for (const vehicle of svg.querySelectorAll('.tracked-vehicle[data-entry]')) {
      const point = svg.createSVGPoint();
      const matrix = vehicle.getCTM();
      if (!matrix) continue;
      const position = point.matrixTransform(matrix);
      const entry = vehicle.dataset.entry;
      const inZone = entry === 'N' ? position.x >= 405 && position.x < 500 && position.y >= 0 && position.y < 210
        : entry === 'S' ? position.x >= 500 && position.x <= 595 && position.y > 440 && position.y <= 650
        : entry === 'W' ? position.x >= 25 && position.x < 370 && position.y >= 232 && position.y < 325
        : entry === 'E' ? position.x > 630 && position.x <= 975 && position.y >= 325 && position.y <= 418
        : false;
      if (inZone) counts[entry] += 1;
    }
    for (const direction of directions) {
      const output = section.querySelector(`[data-entry-count="${direction}"]`);
      if (output) output.textContent = String(counts[direction]);
      const card = section.querySelector(`[data-zone="${direction}"]`);
      if (card) card.classList.toggle('is-active', counts[direction] > 0);
    }
  }

  for (const vehicle of svg.querySelectorAll('.tracked-vehicle[data-exit]')) {
    vehicle.addEventListener('animationiteration', () => {
      const exit = vehicle.dataset.exit;
      const category = vehicle.dataset.class;
      if (!Object.hasOwn(exits, exit) || !Object.hasOwn(classes[exit], category)) return;
      exits[exit] += 1;
      classes[exit][category] += 1;
      const mapCount = svg.querySelector(`[data-count="${exit}"]`);
      const dashboardCount = section.querySelector(`[data-exit-count="${exit}"]`);
      const classSummary = section.querySelector(`[data-exit-classes="${exit}"]`);
      if (mapCount) mapCount.textContent = String(exits[exit]);
      if (dashboardCount) dashboardCount.textContent = String(exits[exit]);
      if (classSummary) classSummary.textContent = `car ${classes[exit].car} · bus ${classes[exit].bus} · moto ${classes[exit].moto}`;
    });
  }

  updateEntryCounts();
  if (!window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
    window.setInterval(updateEntryCounts, 300);
  }
})();
