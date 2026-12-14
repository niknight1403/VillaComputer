# CartPulse Gate APK — static integration assessment

Inspected artifact: 261212d29ffb19260a-debug.apk
SHA-256: 3870ee90fa2e53ab0577cbf14fd0d38a5881dd690e5c3304a96ddcc3efab45f7

Evidence from binary manifest, APK metadata, DEX class/method identifiers and strings:
- Package com.cartpulse.gate, label CartPulse Gate, version 1.0 / code 1, min SDK 26, target 35, AGP 8.7.3. Git metadata 7080d7b61b742c32f4877183317f4236b10bb6f3.
- Native Kotlin/Compose architecture: CartPulseViewModel, CartPulseRepository, ApiClient, DataStore, Compose screens. Material3 1.3.1, Navigation Compose 2.8.5, DataStore 1.1.1.
- Internet and network-state permissions plus generated signature-level receiver permission.
- AutopilotEngine methods include defaultWhitelistRules, buildCandidateProposals, computeCondensedMetrics, confirmProposal, undoEntry, buildShareReport and buildDemoInitialState. AutopilotProposal includes before/after, reason, safety note and whitelisted flag; activity entries include rule, trigger, timestamp and undone flag. The UI contains preview dialog, whitelist rules, proposals and activity log. These are structural evidence, not proof of correct runtime behavior.
- Retail-specific POS checkout, gate simulation, inspections and ROI. The APK includes DemoData, simulateGatePassage and simulateRandomBarcodeScan. The embedded host is cartpulse-gate-api.tooyn.io; API paths include auth, health, catalog, gate-events, inspections, transactions, autopilot and ROI. No live call or hardware operation was performed.
- No source repository was supplied, no on-device test, backend access, cryptographic signature validation or full code decompilation was performed.

## Decisions for VillaComputer

1. Reimplement a whitelist of resource optimization rules, measured metrics, review-only proposals and explicit evidence. First implemented slice is the opt-in optimization_audit job. It uses actual OS measurements, existing job transport and persisted results. It has no side effects on system settings and no LLM usage.
2. Future: versioned proposal snapshots, explicit administrator approval, compare-and-set application of reversible parameters, undo history, and a mobile approval/report view. These are not implemented by this patch.
3. Do not copy DemoData, simulated gate/scanner behavior, retail API/credentials, retail ROI, APK binaries or authentication storage. Existing VillaComputer Keystore should remain the authority for device session secrets.
4. Keep gateway live inference, production hosting and signed release gates blocked until actually verified.

No source code from the APK was copied. The assessment is static and the proposed thresholds are deliberately conservative heuristics, not an assertion of measured long-term optimization.
