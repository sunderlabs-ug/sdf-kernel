const svgNS = 'http://www.w3.org/2000/svg';

function draw(plot, tag, attributes, label) {
  const node = document.createElementNS(svgNS, tag);
  for (const [name, value] of Object.entries(attributes)) node.setAttribute(name, value);
  if (label) node.textContent = label;
  plot.append(node);
}

export function createSweepView(find, apply) {
  const panel = find('sweep-panel');
  const plot = find('sweep-plot');
  const floor = find('stiffness-floor');
  const button = find('apply-design');
  const recommendation = find('recommendation');
  let sweep;
  let candidate;

  function update() {
    const { source, designs, front } = sweep;
    const minimum = Number(floor.value);
    const saved = design => 100 * (1 - design.mass / source.mass);
    const retained = design => 100 * design.stiffness / source.stiffness;
    candidate = front.find(design => retained(design) + 1e-10 >= minimum);

    find('floor-value').textContent = `${minimum.toFixed(2)}%`;
    find('sweep-count').textContent = `${designs.length} designs · ${front.length} on the trade-off frontier`;
    recommendation.textContent = candidate
      ? `${candidate.diameter.toFixed(1)} mm bore at X = ${candidate.station} mm · ${saved(candidate).toFixed(2)}% lighter · ${retained(candidate).toFixed(2)}% stiffness retained`
      : 'No tested design meets this threshold.';
    button.disabled = !candidate;

    const xMax = Math.max(0.25, Math.ceil(Math.max(...designs.map(saved)) * 4) / 4);
    const yMin = Math.min(99.25, Math.floor(Math.min(...designs.map(retained)) * 4) / 4);
    const x = design => 57 + 384 * saved(design) / xMax;
    const y = percent => 117 - 99 * (percent - yMin) / (100 - yMin);
    plot.replaceChildren();
    for (let i = 0; i <= 4; i++) {
      const percent = yMin + i * (100 - yMin) / 4;
      draw(plot, 'line', { x1: 57, x2: 441, y1: y(percent), y2: y(percent), class: 'plot-grid' });
      draw(plot, 'text', { x: 49, y: y(percent) + 4, 'text-anchor': 'end' }, `${percent.toFixed(2)}%`);
      draw(plot, 'text', { x: 57 + i * 96, y: 135, 'text-anchor': 'middle' }, `${(i * xMax / 4).toFixed(2)}%`);
    }
    draw(plot, 'text', { x: 249, y: 154, 'text-anchor': 'middle' }, 'Mass saved');
    draw(plot, 'line', { x1: 57, x2: 441, y1: y(minimum), y2: y(minimum), class: 'plot-floor' });
    draw(plot, 'polyline', {
      points: front.map(design => `${x(design)},${y(retained(design))}`).join(' '), class: 'plot-front',
    });
    for (const design of designs) {
      draw(plot, 'circle', {
        cx: x(design), cy: y(retained(design)), r: design === candidate ? 5 : 2.5,
        class: design === candidate ? 'plot-pick' : front.includes(design) ? 'plot-optimal' : 'plot-sample',
      });
    }
  }

  floor.addEventListener('input', update);
  button.addEventListener('click', () => apply(candidate));

  return {
    show(result) {
      sweep = result;
      update();
      panel.hidden = false;
      if (matchMedia('(max-width: 760px)').matches) panel.scrollIntoView({ block: 'start' });
    },
  };
}
