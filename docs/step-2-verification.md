# Step 2 verification

Verified locally on 2026-09-23 using Java 21.0.10 and Maven 3.9.12.
The live verification helper used Python 3.12.10 and no third-party Python packages.

## Automated tests and packaging

All four independent Maven builds completed successfully.

| Service | Tests | Failures | Errors | Skipped |
| --- | ---: | ---: | ---: | ---: |
| User | 4 | 0 | 0 | 0 |
| Inventory | 4 | 0 | 0 | 0 |
| Payment | 7 | 0 | 0 | 0 |
| Order | 9 | 0 | 0 | 0 |
| Total | 24 | 0 | 0 | 0 |

Coverage includes user creation/lookup/validation, generated and preserved correlation
headers, stock reservation/release/exhaustion, concurrent stock mutations,
payment success/forced failure, deterministic rates and delay configuration,
and HTTP order success/failure/timeout/compensation behavior.

Order tests use MockRestServiceServer with the actual RestClient, including its
correlation interceptor. Mocked timeouts do not sleep. Fractional quantities are
explicitly rejected by Inventory and Order regression assertions.

## Real HTTP verification

Command from repository root after building:

```powershell
python simulated-services/scripts/verify_step2.py
```

**33 checks passed**, using the documented default ports 8082-8085:

- All four packaged applications started and reported health UP.
- User creation, list, lookup, validation and missing-user responses worked.
- Seeded inventory was exhausted and restored; duplicate release did not inflate stock.
- Unknown products were rejected.
- Payments were created and retrieved.
- Fractional order quantities were rejected before stock changed.
- A successful order reserved stock and created a successful payment.
- Insufficient stock rejected an order without charging.
- Forced payment failure rejected the order and restored its inventory.
- Configured 250 ms payment latency was observable.
- A 0.25 failure rate produced three successes followed by one failure.
- A 2000 ms payment delay exceeded Order's 500 ms verification read timeout:
  Order returned 504 / REVIEW_REQUIRED and restored stock.
- Payment later completed; JSON logs recorded the late result rather than hiding
  the uncertain outcome.
- Logs for the same successful order matched its correlation ID across Order,
  Inventory and Payment; User logs also included the request correlation ID.
- Structured log fields included timestamp, level, service, operation, message,
  relevant entity IDs and duration.
- The script stopped all Java processes it started.

The helper's 33 check count includes startup checks after each Payment restart.
Additional HTTP assertions inside those checks also verify status codes and
correlation response headers.

Final run logs were retained outside the repository at:
`C:\Users\User\AppData\Local\Temp\ai-investigator-step2-_y4tyhz1`.

Generated jars, Surefire reports and build logs are ignored by Git. No commit was
created. No Step 3 work was performed.

## Reproduce

Build each service with `mvn.cmd -B -ntp -f simulated-services/<name>-service/pom.xml package`
for user, inventory, payment and order, then run the helper. It refuses occupied
ports and supports `--base-port 9082` for an alternative port block.

See the [simulator guide](../simulated-services/README.md) for manual runs,
request bodies and configuration. This verifies a local in-memory simulator;
it does not establish production payment guarantees, durability or automatic
recovery from uncertain distributed outcomes.
