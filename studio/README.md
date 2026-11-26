# Part Studio

An interactive bore study on the Open Dynamic Robot Initiative's lower leg v3.
The browser renders with WebGPU. A Manifold WebAssembly worker subtracts the
bore from the published STL and measures the resulting solid volume.

```sh
npm ci
npm run dev
npm run verify
npm run build
```

Use a WebGPU-enabled browser. The slider edits a 0–10 mm bore at one of three
CAD stations. The material volume comes from the triangles of the edited
solid. The timing in the inspector measures the worker's geometry update,
including mesh extraction.

**Run design sweep** evaluates the unedited leg and 60 bore variants. The
stiffness floor selects the lightest qualifying design. **Apply design**
opens it in the viewport. [Structural model and verification](STRUCTURE.md) ·
[Competitor and methods scan](LANDSCAPE.md)

The [source mesh](https://github.com/open-dynamic-robot-initiative/open_robot_actuator_hardware/blob/66af1522b4fba0ec4a1d7790e66f5e4652208d30/mechanics/leg_3dof_v1/stl_files/lower_leg_v3.STL)
is bundled byte-for-byte under the accompanying
[BSD 3-Clause license](public/parts/LICENSE). SHA-256:
`77497f069b91defc8263cd62821680a6b129a70488f95c6c60a4930c615d8630`.

## Native Metal study

Run `npm run live` on a Mac to open the live curved-rib study. The browser
uses the native Metal engine's exact STL for both the viewport and download.
[Startup, structural check, and benchmarks](../metal/LIVE.md)

## MCP App prototype

Run `npm run mcp` from this directory. The server listens on
`http://127.0.0.1:3001/mcp` and serves Part Studio at
`http://127.0.0.1:3001/`. Point an
[MCP Apps reference host](https://github.com/modelcontextprotocol/ext-apps/blob/main/docs/testing-mcp-apps.md)
at the MCP endpoint. Call `open_solo12_study` with `{}` to open the
review. Select a design to read its results and use **Open in Part Studio**
to inspect its geometry. The source and round-bore designs open in the
editor. The three topology designs open their saved STL files.

The review uses the local `out/gait-fea/topology-comparison.json` and
topology STL files from the
[gait FEA](../study/README.md) and [topology study](../study/TOPOLOGY.md).
Generate missing artifacts with the study environment active by running
`sh study/run.sh` then `sh study/run_topology.sh`, `sh study/run_advanced_topology.sh`,
`sh study/run_volumetric_topology.sh`, `sh study/run_cavity_search.sh`, and `sh study/run_cavity_boundary.sh`
from the repository root. Restart the MCP server when the study changes. The measurements
come from a linear analysis with simulated loads and support screening.

`npm run verify:mcp` checks tool registration, the embedded resource,
design selection, and delivery of a saved STL over the local server.

### Live generation

In the MCP review, choose a diameter and CAD X station, then click
**Generate STL**. An agent can call `generate_solo12_bore` with
`{"diameterMm":7.5,"stationMm":44}`. The job runs the same Manifold bore
operation and PA12 beam screen as the editor. The report includes the
screening fixture, mass, stiffness, and the STL and Studio links. This
screen uses a static bending fixture. The saved gait review uses 3D FEA.

The server publishes successful jobs under `out/generations/<id>/`.
Use `GET /api/generations/<id>` for the report and
`GET /api/generations/<id>/part.stl` for the exact geometry.

### One x402 testnet job

Use Node.js 24 with the Studio running on loopback. Create two dedicated
Stellar Testnet accounts and fund them with
[Friendbot](https://github.com/stellar/friendbot#api-usage). Give the
server the recipient's public address:

```sh
STUDIO_TEST_PAYEE=G... npm run mcp
```

In a separate shell, set `STUDIO_TEST_PAYEE` to the same address and
`STUDIO_TEST_PAYER_SECRET` to the dedicated test wallet's secret.
Run `node generation/pay-testnet.js` once. The script pins the
network, asset, recipient, and price before signing. It submits one
0.01 test XLM payment to `POST /api/generations`, downloads the artifacts,
and verifies the transfer on Stellar Testnet. The same signed request
returns the original result. Reusing it with different geometry returns
HTTP 409.

This is a loopback testnet endpoint. A job whose settlement stopped before
publication remains in `out/generations/.pending-<id>` for inspection.
Check its on-chain settlement before attempting another payment.

For Base Sepolia, fund a dedicated payer with USDC from the
[Circle testnet faucet](https://faucet.circle.com/). Start the server with
`STUDIO_BASE_TEST_PAYEE=0x...` set to the recipient's public address.
Set `STUDIO_BASE_TEST_PAYEE` and `STUDIO_BASE_TEST_PAYER_KEY` in the
client shell, then run `node generation/pay-testnet.js --base-sepolia`
once. The script checks the quote and the payer's balance before signing.
It then checks the 0.01 USDC transfer in the Base Sepolia receipt.
The facilitator submits the gas-paid transaction. Set both recipient
addresses on the server to advertise both payment options.

Paid jobs run 3D linear elastic FEA directly on the generated STL at
0.75 mm and 0.50 mm voxel resolutions. Both meshes use the same fixed
simulated trot as the saved source study. The job report includes mesh
volume error, solver checks, stiffness relative to the source, and
stress and deflection under selected gait loads. It records the SHA-256
of the exact STL. The report provides screening evidence for the stated
loads and linear material model. The free MCP generation continues to
run the beam screen.

The paid path needs `.venv-gait` at the repository root with the packages
in `study/requirements.txt`, plus the source geometry, simulated gait,
and baseline results from `study/run.sh`. The server verifies authorization
before the solve and settles only once both meshes complete. The test
client allows roughly five minutes for the paid response.

### Public testnet staging image

Build the Linux image from the repository root with
`docker build --platform linux/amd64 -t solo12-fea-staging .`. The image
includes the fixed gait and source FEA baselines. Its staging service
advertises one **1.00 test USDC** Base Sepolia job with Bazaar metadata.

For Cloud Run, set `STUDIO_TEST_ORIGIN` to the service's HTTPS origin,
`STUDIO_BASE_TEST_PAYEE` to the public recipient, and
`STUDIO_TEST_BUCKET` to a dedicated, private Google Cloud Storage bucket.
Grant the runtime service account object access scoped to that bucket.
Use a request timeout above five minutes, 2 CPUs and 4 GiB or more as an
initial sizing assumption, and one maximum instance during staging.
The API holds the request open while it solves. The staged STL and report
become retrievable after the receipt is published. If settlement is
uncertain, reconcile the stored claim against the chain before re-running.

For CDP Bazaar indexing, supply `CDP_API_KEY_ID` and
`CDP_API_KEY_SECRET` from Secret Manager. The
[CDP guide](https://docs.cdp.coinbase.com/x402/seller/get-discovered)
describes the discovery validation and paid call. With the staging service
running and the test payer configured, run
`node generation/pay-testnet.js --base-sepolia https://YOUR-STAGING-ORIGIN`.
