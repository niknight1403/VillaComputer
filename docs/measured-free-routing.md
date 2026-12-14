# Measured free-route adaptation

The Experiential gateway records actual completion attempts in its existing process, including observed success/failure and full-request elapsed time. Each successful job result includes performance.request_duration_ms and performance.gateway_attempts. The health report exposes only aggregate local route metrics. No new provider probe, credentials, content logs, paid request or model selection side effect is introduced by collecting these measurements.

Opt in with VC_EXPLABS_ADAPTIVE_FREE=1. The default retains configured routing order. Adaptive selection is restricted to automatic selection among already eligible free-only models and never changes explicit model requests, paid credit routing, price checks, tool support filters, cooldowns or the two-attempt cap. It ranks reliability before median successful completion latency, only when every eligible candidate has at least three observations of the same streaming/tool-use class. There is no forced exploration. Each window is bounded to 16 attempts and resets on process restart.

Limitations: request timings include full completion, not first-token latency. Workload sizes can differ; this is a heuristic and not a controlled benchmark. Process-local measurements do not prove a global speedup or cross-worker persistence. Live inference remains unverified until real credentials and acceptance runs are available. Unit tests use fixtures to check policy, not evidence of provider availability.

Disable the opt-in flag and restart the worker to restore configured routing order.
