import { generateJwt } from '@coinbase/cdp-sdk/auth';
import { HTTPFacilitatorClient } from '@x402/core/http';
import { bazaarResourceServerExtension, declareDiscoveryExtension } from '@x402/extensions/bazaar';
import { z } from 'zod';
import { inputSchema } from './geometry.js';

const host = 'api.cdp.coinbase.com';
const path = '/platform/v2/x402';

export function cdpFacilitator(apiKeyId, apiKeySecret) {
  return new HTTPFacilitatorClient({
    url: `https://${host}${path}`,
    createAuthHeaders: async () => Object.fromEntries(await Promise.all(
      ['supported', 'verify', 'settle'].map(async operation => {
        const token = await generateJwt({
          apiKeyId, apiKeySecret, requestHost: host, requestPath: path + '/' + operation,
          requestMethod: operation === 'supported' ? 'GET' : 'POST',
        });
        return [operation, { Authorization: 'Bearer ' + token }];
      }),
    )),
  });
}

export function registerBazaar(resource) {
  resource.registerExtension(bazaarResourceServerExtension);
  const { $schema, ...schema } = z.toJSONSchema(inputSchema);
  return declareDiscoveryExtension({
    method: 'POST', bodyType: 'json',
    input: { diameterMm: 7.5, stationMm: 44 },
    inputSchema: schema,
    output: {
      schema: {
        type: 'object',
        required: ['id', 'stlURL', 'reportURL', 'fea'],
        properties: {
          id: { type: 'string', format: 'uuid' },
          stlURL: { type: 'string', format: 'uri' },
          reportURL: { type: 'string', format: 'uri' },
          fea: {
            type: 'object',
            required: ['stlSha256', 'meshes'],
            properties: {
              stlSha256: { type: 'string', pattern: '^[a-f0-9]{64}$' },
              meshes: { type: 'object', required: ['coarse', 'fine'] },
            },
          },
        },
      },
    },
  });
}
