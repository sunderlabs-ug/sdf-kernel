import { McpServer } from '@modelcontextprotocol/server';
import { registerAppResource, registerAppTool, RESOURCE_MIME_TYPE } from '@modelcontextprotocol/ext-apps/server';
import { z } from 'zod';
import { review, variants } from './study.js';
import { inputSchema } from '../generation/geometry.js';
import { describeJob, prepareJob } from '../generation/jobs.js';

export const RESOURCE_URI = 'ui://sunderlabs/solo12-review-v1.html';
const readOnly = { readOnlyHint: true, destructiveHint: false, idempotentHint: true, openWorldHint: false };

export function createMcpServer(study, html, studioURL, directory) {
  const server = new McpServer(
    { name: 'Sunderlabs Part Studio', version: '0.1.0' },
    { instructions: 'Review saved Solo12 geometry and simulation results. The studio link opens the selected design. 3D FEA results use simulated gait loads and are screening evidence.' },
  );

  registerAppResource(server, 'Solo12 review', RESOURCE_URI, { mimeType: RESOURCE_MIME_TYPE }, async () => ({
    contents: [{ uri: RESOURCE_URI, mimeType: RESOURCE_MIME_TYPE, text: html }],
  }));

  const result = variant => {
    const record = review(study, variant, studioURL);
    const selected = record.designs.find(design => design.id === variant);
    return {
      structuredContent: record,
      content: [{
        type: 'text',
        text: `Solo12 review ${record.revision}. ${selected.label}: ${selected.massSavedG.toFixed(3)} g saved. ${selected.coarseRetainedPct.toFixed(2)}% lateral stiffness retained at 0.75 mm and ${selected.fineRetainedPct.toFixed(2)}% at 0.50 mm. Screening from simulated gait loads. Studio: ${selected.studioURL}`,
      }],
    };
  };

  registerAppTool(server, 'open_solo12_study', {
    title: 'Review Solo12 study',
    description: 'Open the saved mass, bending stiffness, and gait-load trade-offs for the Solo12 lower leg.',
    inputSchema: z.object({ variant: z.enum(variants).default('topology-trimmed') }),
    annotations: readOnly,
    _meta: { ui: { resourceUri: RESOURCE_URI, visibility: ['model'] } },
  }, async ({ variant }) => result(variant));

  registerAppTool(server, 'select_solo12_design', {
    title: 'Select Solo12 design',
    description: 'Read the saved measurements and studio link for a different design in this review.',
    inputSchema: z.object({ variant: z.enum(variants) }),
    annotations: readOnly,
    _meta: { ui: { resourceUri: RESOURCE_URI, visibility: ['app'] } },
  }, async ({ variant }) => result(variant));

  registerAppTool(server, 'generate_solo12_bore', {
    title: 'Generate Solo12 bore',
    description: 'Create a new Solo12 lower-leg STL and linear PA12 beam screening report. Diameter is 0.5–10 mm in 0.5 mm steps. Station is the CAD X coordinate.',
    inputSchema,
    annotations: { readOnlyHint: false, destructiveHint: false, idempotentHint: false, openWorldHint: false },
    _meta: { ui: { resourceUri: RESOURCE_URI, visibility: ['app', 'model'] } },
  }, async input => {
    const job = await prepareJob(input, { directory });
    await job.publish();
    const result = describeJob(job.report, studioURL);
    return {
      structuredContent: { generation: result },
      content: [{
        type: 'text',
        text: `Generated a ${input.diameterMm} mm bore at X = ${input.stationMm} mm. Linear beam screening estimates ${result.screening.massSavedG.toFixed(3)} g saved and ${result.screening.stiffnessRetainedPct.toFixed(2)}% stiffness retained. STL: ${result.stlURL} · Part Studio: ${result.studioURL}`,
      }],
    };
  });

  return server;
}
