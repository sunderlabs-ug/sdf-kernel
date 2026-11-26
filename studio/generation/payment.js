import { createHash } from 'node:crypto';
import { StrKey } from '@stellar/stellar-sdk';
import { isAddress, zeroAddress } from 'viem';
import { ExactEvmScheme } from '@x402/evm/exact/server';
import { x402ResourceServer } from '@x402/core/server';
import {
  HTTPFacilitatorClient, decodePaymentSignatureHeader, encodePaymentResponseHeader,
  x402HTTPResourceServer,
} from '@x402/core/http';
import { ExactStellarScheme } from '@x402/stellar/exact/server';
import { describeJob, prepareJob, readJob } from './jobs.js';
import { paymentTimeoutSeconds } from './fea.js';

import { baseSepoliaUSDC, stellarTestnet } from './payment-networks.js';
export const paidPath = '/api/generations';

function paymentJobId(header) {
  if (!header) return;
  try {
    const { accepted, payload } = decodePaymentSignatureHeader(header);
    const hash = createHash('sha256');
    if (accepted.network === stellarTestnet.network && typeof payload.transaction === 'string') {
      // Preserve existing Stellar job IDs.
      hash.update(Buffer.from(payload.transaction, 'base64'));
    } else if (accepted.network === baseSepoliaUSDC.network &&
        /^0x[0-9a-f]{130}$/i.test(payload.signature) &&
        /^0x[0-9a-f]{64}$/i.test(payload.authorization?.nonce)) {
      hash.update(baseSepoliaUSDC.network).update(payload.signature.toLowerCase())
        .update(payload.authorization.nonce.toLowerCase());
    } else {
      return;
    }
    const digest = hash.digest('hex');
    return [digest.slice(0, 8), digest.slice(8, 12), '4' + digest.slice(13, 16), 'a' + digest.slice(17, 20), digest.slice(20, 32)].join('-');
  } catch {
    return;
  }
}

export function createPaymentHandler({ payTo, basePayTo, baseAmount, facilitator: configuredFacilitator, discovery, store }, directory) {
  if (payTo && !StrKey.isValidEd25519PublicKey(payTo)) {
    throw new Error('STUDIO_TEST_PAYEE must be a Stellar public key.');
  }
  if (basePayTo && (!isAddress(basePayTo) || basePayTo === zeroAddress)) {
    throw new Error('STUDIO_BASE_TEST_PAYEE must be a nonzero Base address.');
  }
  const facilitator = configuredFacilitator ?? new HTTPFacilitatorClient({ url: 'https://x402.org/facilitator' });
  const resource = new x402ResourceServer(facilitator);
  const accepts = [];
  const offer = ({ network, asset, amount, extra }, recipient) => ({
    scheme: 'exact', network, payTo: recipient,
    price: { asset, amount, extra },
    maxTimeoutSeconds: paymentTimeoutSeconds,
  });
  if (payTo) {
    resource.register(stellarTestnet.network, new ExactStellarScheme());
    accepts.push(offer(stellarTestnet, payTo));
  }
  if (basePayTo) {
    resource.register(baseSepoliaUSDC.network, new ExactEvmScheme());
    accepts.push(offer({ ...baseSepoliaUSDC, amount: baseAmount ?? baseSepoliaUSDC.amount }, basePayTo));
  }
  const http = new x402HTTPResourceServer(resource, {
    ['POST ' + paidPath]: {
      accepts,
      ...(discovery && { extensions: discovery(resource) }),
      description: 'Generate one Solo12 bore STL and 3D FEA report for fixed simulated gait loads',
      mimeType: 'application/json',
    },
  });
  let initialization;
  const inFlight = new Map();
  let solverBusy = false;
  const read = (id, name) => store ? store.read(id, name) : readJob(id, name, directory);

  async function run(id, context, input) {
    if (id) {
      try {
        const [report, payment] = await Promise.all([
          read(id, 'report.json'), read(id, 'payment.json'),
        ]);
        return { report: JSON.parse(report), payment: JSON.parse(payment), replay: true };
      } catch (error) {
        if (error.code !== 'ENOENT') throw error;
      }
    }

    try {
      await (initialization ??= http.initialize());
    } catch (error) {
      initialization = undefined;
      console.error('x402 facilitator initialization failed:', error.message);
      return { response: { status: 503, body: { error: 'The testnet payment facilitator is unavailable.' } } };
    }
    const verified = await http.processHTTPRequest(context);
    if (verified.type === 'payment-error') return { response: verified.response };
    if (verified.type !== 'payment-verified' || !id) throw new Error('Expected a verified testnet payment.');
    if (solverBusy) {
      return { response: { status: 503, body: { error: 'The FEA solver is busy. Retry while the authorization is valid.' } } };
    }
    let job;
    solverBusy = true;
    try {
      job = await prepareJob(input, { directory, id, withFea: true, store });
    } catch (error) {
      if (error.code === 'EEXIST') {
        return { response: { status: 409, body: { error: 'This payment has a pending settlement. Check the facilitator before retrying.' } } };
      }
      console.error('Paid generation failed before settlement:', error.stderr || error.message);
      return { response: { status: 500, body: { error: 'Geometry or FEA failed. The payment was not settled.' } } };
    } finally {
      solverBusy = false;
    }

    const settlement = await http.processSettlement(
      verified.paymentPayload, verified.paymentRequirements, verified.declaredExtensions, { request: context },
    );
    if (!settlement.success) return { response: settlement.response };
    const payment = {
      success: true, network: settlement.network, transaction: settlement.transaction,
      payer: settlement.payer, amount: settlement.amount ?? verified.paymentRequirements.amount,
    };
    await job.publish(payment);
    return { report: job.report, payment };
  }

  return async (req, url, input) => {
    const header = req.headers['payment-signature'];
    const context = {
      method: req.method, path: url.pathname, paymentHeader: header,
      adapter: {
        getMethod: () => req.method, getPath: () => url.pathname, getUrl: () => url.href,
        getHeader: name => req.headers[name.toLowerCase()],
        getAcceptHeader: () => req.headers.accept ?? '',
        getUserAgent: () => req.headers['user-agent'] ?? '',
        getBody: () => input,
      },
    };
    const id = paymentJobId(header);
    const pending = id ? inFlight.get(id) : undefined;
    const operation = pending ?? run(id, context, input);
    if (id && !pending) inFlight.set(id, operation);
    try {
      const result = await operation;
      if (result.response) return result.response;
      if (result.report.input.diameterMm !== input.diameterMm || result.report.input.stationMm !== input.stationMm) {
        return { status: 409, body: { error: 'This payment was used for different geometry inputs.' } };
      }
      return {
        status: pending || result.replay ? 200 : 201,
        headers: { 'PAYMENT-RESPONSE': encodePaymentResponseHeader(result.payment) },
        body: describeJob(result.report, url.origin),
      };
    } finally {
      if (id && !pending) inFlight.delete(id);
    }
  };
}
