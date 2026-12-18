# Free Route Hunter — integration provenance

**Source:** <https://github.com/niknight1403/Free-Route-hunter>
**Pinned commit:** `af5d03c85422e6d32672c616846b0de8cd361155` (2026-12-15)
**Upstream version at that commit:** catalog `2026-12-15`, policy `STRICT_FREE_ONLY`

## What was integrated

Only the published HTTP contract, implemented independently in
`worker/free_routes.py`. **No source code was copied from the repository.**

- `GET /v1/capabilities`, authenticated with `Authorization: Bearer` and
  `X-Route-Hunter-Free-Only: 1`
- the manifest schema the gateway itself validates against
  (`schema_version` 1, `policy` `STRICT_FREE_ONLY`, `live_verified` false,
  `model_discovery_endpoint` `/v1/models`, `inference_endpoint`
  `/v1/chat/completions`, and the route row shape)
- the revision rule: sha256 over the canonical JSON of the payload without the
  `revision` field
- the transport rules: HTTPS except loopback HTTP, no userinfo/query/fragment,
  no redirects, 1 MiB response cap

## What was deliberately not integrated

- `route_hunter_runner.py` and the provider adapters: VillaComputer keeps its own
  worker; running two routers would duplicate routing decisions.
- `quota_store.py`, `circuit_store.py`, `state_db.py`: their persistence belongs
  to that service. Duplicating them here would create two sources of truth.
- LiteLLM compose profiles and the MCP/tool endpoints: not needed for the
  capability audit, and the gateway already owns them.

## Licence

The upstream repository carries no `LICENSE` file, so no licence is granted
there beyond the owner's own rights. That is precisely why no code was copied:
VillaComputer only calls the HTTP API, which needs no licence.

## How to point VillaComputer at it

Set on the **worker** process (never in a job payload, which is stored in the
database):

```sh
FREE_ROUTE_HUNTER_BASE_URL=https://<gateway-host>
FREE_ROUTE_HUNTER_API_KEY=<bearer>
```

Then queue a job of kind `free_route_audit`. Without the variable the job
completes with `status: NOT_CONFIGURED` — the honest answer, not a fake route.
