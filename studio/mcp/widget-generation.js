export function mountGeneration(app) {
  const form = document.querySelector('#generate');
  const submit = form.querySelector('button');
  const status = document.querySelector('#generation-status');
  let result;

  function show(generated) {
    result = generated;
    const { input, screening } = generated;
    document.querySelector('#generation-summary').textContent =
      `${input.diameterMm} mm bore at X = ${input.stationMm} mm. ${screening.massSavedG.toFixed(3)} g saved · ${screening.stiffnessRetainedPct.toFixed(2)}% stiffness retained in the linear beam screen.`;
    document.querySelector('#generation-result').hidden = false;
  }

  form.addEventListener('submit', async event => {
    event.preventDefault();
    submit.disabled = true;
    status.textContent = 'Generating geometry and screening report…';
    try {
      const response = await app.callServerTool({
        name: 'generate_solo12_bore',
        arguments: {
          diameterMm: form.elements.diameter.valueAsNumber,
          stationMm: Number(form.elements.station.value),
        },
      });
      const generated = response.structuredContent?.generation;
      if (response.isError || !generated) {
        throw new Error(response.content?.[0]?.text ?? 'Generation failed.');
      }
      show(generated);
      status.textContent = '';
    } catch (error) {
      status.textContent = error.message;
    } finally {
      submit.disabled = false;
    }
  });

  for (const [button, key] of [['open-generated', 'studioURL'], ['download-generated', 'stlURL']]) {
    document.querySelector('#' + button).addEventListener('click', async () => {
      const url = result[key];
      try {
        const response = await app.openLink({ url });
        if (response.isError) throw new Error('The host could not open the link.');
      } catch (error) {
        status.textContent = error.message + ' Open ' + url;
      }
    });
  }

  return { show, enable() { submit.disabled = false; } };
}
