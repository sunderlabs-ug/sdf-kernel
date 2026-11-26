import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { x402Client } from '@x402/core/client';
import {
  decodePaymentRequiredHeader, decodePaymentResponseHeader, encodePaymentSignatureHeader,
} from '@x402/core/http';
import { createEd25519Signer } from '@x402/stellar';
import { ExactStellarScheme } from '@x402/stellar/exact/client';
import { ExactEvmScheme } from '@x402/evm/exact/client';
import { getAddress } from 'viem';
import { privateKeyToAccount } from 'viem/accounts';
import { baseSepoliaUSDC, stellarTestnet, stagingBaseAmount } from './payment-networks.js';
import { checkBaseBalance, verifyBasePayment } from './verify-base-payment.js';

const [mode, stagingOrigin, ...extraArgs] = process.argv.slice(2);
if ((mode && mode !== '--base-sepolia') || extraArgs.length) {
  throw new Error('Use --base-sepolia with an optional HTTPS staging origin, or omit it for local Stellar.');
}
const useBase = mode === '--base-sepolia';
const staging = stagingOrigin ? new URL(stagingOrigin) : undefined;
if (staging && (staging.protocol !== 'https:' || staging.href !== staging.origin + '/')) {
  throw new Error('Supply the HTTPS staging origin without a path or credentials.');
}
const { amount: localAmount, asset: ASSET, network: NETWORK } = useBase ? baseSepoliaUSDC : stellarTestnet;
const chainLabel = useBase ? 'Base Sepolia' : 'Stellar Testnet';

const AMOUNT = staging ? stagingBaseAmount : localAmount;
const endpoint = (staging?.origin ?? 'http://127.0.0.1:3001') + '/api/generations';
const secret = useBase ? process.env.STUDIO_BASE_TEST_PAYER_KEY : process.env.STUDIO_TEST_PAYER_SECRET;
const payee = useBase ? process.env.STUDIO_BASE_TEST_PAYEE : process.env.STUDIO_TEST_PAYEE;
if (!secret || !payee) throw new Error('Set the dedicated testnet payer secret and recipient address.');
const account = useBase ? privateKeyToAccount(secret) : undefined;
const input = { diameterMm: 7.5, stationMm: 44 };
const post = (body, signature) => fetch(endpoint, {
  method: 'POST', headers: {
    'Content-Type': 'application/json',
    ...(signature && { 'PAYMENT-SIGNATURE': signature }),
  },
  body: JSON.stringify(body),
  signal: AbortSignal.timeout(310000),
});

const unpaid = await post(input);
assert.equal(unpaid.status, 402);
const quote = decodePaymentRequiredHeader(unpaid.headers.get('payment-required'));
assert.equal(quote.resource.url, endpoint);
const [offer, ...others] = quote.accepts.filter(option => option.network === NETWORK);
assert.ok(offer && !others.length);
assert.deepEqual([offer.network, offer.asset, offer.amount, offer.scheme], [NETWORK, ASSET, AMOUNT, 'exact']);
assert.equal(offer.payTo, useBase ? getAddress(payee) : payee);
if (useBase) {
  for (const [key, value] of Object.entries(baseSepoliaUSDC.extra)) assert.equal(offer.extra[key], value);
  assert.notEqual(account.address, offer.payTo);
  await checkBaseBalance(account.address, AMOUNT);
}
console.log(`402 quoted ${staging ? '1.00' : '0.01'} test ${useBase ? 'USDC' : 'XLM'} on ${chainLabel}.`);

const scheme = useBase
  ? new ExactEvmScheme(account)
  : new ExactStellarScheme(createEd25519Signer(secret, NETWORK));
const client = x402Client.fromConfig({
  schemes: [{ network: NETWORK, client: scheme }],
  spendControls: { allowedAssets: [{ network: NETWORK, asset: ASSET, maxAmountPerPayment: AMOUNT }] },
});
const signature = encodePaymentSignatureHeader(await client.createPaymentPayload(quote));
const paid = await post(input, signature);
if (paid.status !== 201) {
  const header = paid.headers.get('payment-response');
  const receipt = header ? decodePaymentResponseHeader(header) : undefined;
  throw new Error(`Paid request returned HTTP ${paid.status}: ${JSON.stringify(receipt)} ${await paid.text()}`);
}
const receipt = decodePaymentResponseHeader(paid.headers.get('payment-response'));
assert.equal(receipt.success, true);
assert.equal(receipt.network, NETWORK);
assert.match(receipt.transaction, useBase ? /^0x[a-f0-9]{64}$/ : /^[a-f0-9]{64}$/);
const report = await paid.json();
assert.deepEqual(report.input, input);
console.log(JSON.stringify({ receipt, report }, null, 2));

const [result, stl, replay, changed] = await Promise.all([
  fetch(report.reportURL), fetch(report.stlURL), post(input, signature),
  post({ ...input, diameterMm: 8 }, signature),
]);
assert.equal(result.status, 200);
assert.deepEqual(await result.json(), report);
assert.equal(stl.status, 200);
const bytes = Buffer.from(await stl.arrayBuffer());
assert.equal(bytes.readUInt32LE(80), report.triangleCount);
assert.equal(bytes.length, 84 + report.triangleCount * 50);
assert.equal(report.fea.stlSha256, createHash('sha256').update(bytes).digest('hex'));
assert.deepEqual(Object.keys(report.fea.meshes), ['coarse', 'fine']);
for (const mesh of Object.values(report.fea.meshes)) {
  assert.ok(mesh.result.hexahedra > 0);
  assert.ok(mesh.result.residual < 1e-5);
  assert.ok(mesh.result.reaction_balance_error < 1e-5);
  assert.ok(mesh.result.reciprocity_error < 1e-6);
}
assert.equal(replay.status, 200);
assert.equal((await replay.json()).id, report.id);
assert.equal(decodePaymentResponseHeader(replay.headers.get('payment-response')).transaction, receipt.transaction);
assert.equal(changed.status, 409);

if (useBase) {
  await verifyBasePayment(receipt.transaction, account.address, payee, AMOUNT);
} else {
  await verifyStellarPayment(receipt);
}
console.log(`Confirmed on ${chainLabel}. The signed retry returned the same job and transaction.`);

async function verifyStellarPayment(receipt) {
  const transaction = await fetch('https://horizon-testnet.stellar.org/transactions/' + receipt.transaction);
  assert.equal(transaction.status, 200);
  assert.equal((await transaction.json()).successful, true);
  const effects = await fetch('https://horizon-testnet.stellar.org/transactions/' + receipt.transaction + '/effects');
  assert.equal(effects.status, 200);
  const { _embedded: { records } } = await effects.json();
  assert.ok(records.some(effect => effect.type === 'account_credited' && effect.account === payee &&
    effect.asset_type === 'native' && effect.amount === '0.0100000'));
}
