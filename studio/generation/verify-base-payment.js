import assert from 'node:assert/strict';
import { createPublicClient, http, isAddressEqual, parseAbi, parseEventLogs } from 'viem';
import { baseSepolia } from 'viem/chains';
import { baseSepoliaUSDC } from './payment-networks.js';

const rpc = createPublicClient({ chain: baseSepolia, transport: http() });
const abi = parseAbi([
  'function balanceOf(address) view returns (uint256)',
  'event Transfer(address indexed from, address indexed to, uint256 value)',
]);

export async function checkBaseBalance(payer, amount = baseSepoliaUSDC.amount) {
  const balance = await rpc.readContract({
    address: baseSepoliaUSDC.asset, abi, functionName: 'balanceOf', args: [payer],
  });
  assert.ok(balance >= BigInt(amount), 'Fund the payer with Base Sepolia test USDC.');
}

export async function verifyBasePayment(transaction, payer, payee, amount = baseSepoliaUSDC.amount) {
  const receipt = await rpc.waitForTransactionReceipt({ hash: transaction, timeout: 30000 });
  assert.equal(receipt.status, 'success');
  const logs = receipt.logs.filter(log => isAddressEqual(log.address, baseSepoliaUSDC.asset));
  const transfers = parseEventLogs({ abi, eventName: 'Transfer', logs });
  assert.ok(transfers.some(({ args }) => isAddressEqual(args.from, payer) &&
    isAddressEqual(args.to, payee) && args.value === BigInt(amount)));
}
