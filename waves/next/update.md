# Update, 2026-12-28

10 of 105 projects are live on Harness, but none is used yet. The next 10 are ready for your approval.

On Harness: 10. Live: 10. Used: 0.

## What changed

- 10 projects are on Harness. The last run of each one passed.
- All 10 are live and unused. Every run so far was started by this rollout. None of the 10 pipelines has a trigger, so a push does not start a run.
- All 10 failed on their first run and passed on their second. The fix was to use an older version of the Python setup action.
- The next wave has 10 projects. The converter damaged 7 of them, and those pipelines are now repaired. The other 3 only needed older setup actions.
- The 10 new pipelines passed a comparison with your GitHub workflows. They have not run on Harness yet.
- 90 projects are waiting, including these 10. Another 5 use secrets and are held out.

## At risk

- The live projects do not protect your code yet. A bad push will not start a Harness run. No pipeline has a trigger. The passing runs were all started by the rollout. (run a7deJLu4QhWUSD8aSEgxYQ, 2ridIEZnRGGSWLOVffkPvw and 8 more)
- Projects that use newer GitHub actions will fail on Harness until they are changed. The first run of all 10 projects stopped at setup-python@v5. That action needs node20. The Harness step on this account accepts node16 and older. Some later projects use actions that may have no older version that works. (run 5_KJ6mrGQz2qZkurD3wZTg, vPZihNM-RAOXTp75f8Q9aQ and 8 more)

## Who acts next

- You (before the wave runs): Approve or change the next wave of 10 projects.
- You (before the wave after this one): Pick one live project to get a push trigger first. That is how it becomes used.
- You (before the wave after this one): Ask Harness Support to turn on CI_GHA_USE_NEKTOS_V2. This lets newer actions run.
- Rollout (after you approve): Run the approved wave and report each result. Watch closed-loop-clinic first, because its database setup is new.

## Next wave, waiting for approval

Seven of these were damaged by the converter, and they cover lost file conditions, folders, version matrices, always-run summaries and a Postgres service. Three are clean and only needed older setup actions. No test or check step is left out, but closed-loop-clinic drops the npm download cache, summaries print to the step log, and in complaint-signal-detector, margin-bridge-tieout and device-experience-layer the second job now waits for the first to pass. All ten pipelines passed the checker but none has run on Harness yet, and closed-loop-clinic is the most likely to fail because its database setup is new.

- alert-lookback-agent
- auth-letter-desk
- clinic-voice-agent
- closed-loop-clinic
- coding-agent-guard
- complaint-signal-detector
- device-experience-layer
- margin-bridge-tieout
- notice-simulator
- vendor-onboarding-kit
