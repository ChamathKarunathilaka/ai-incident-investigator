# Dead-letter inspection and replay

Fix the failure cause before replaying. The CLI selects one exact DLT
topic/partition/offset, preserves message bytes and event ID, and never commits
consumer-group offsets. Inspection is the default and prints metadata without
exposing the payload. Replays add source coordinates and a bounded replay count.

Build the backend with `mvn package`, then run from `backend` (Java 21):

```powershell
java '-Dloader.main=com.aiincidentinvestigator.tools.DeadLetterReplay' -cp target/backend-0.1.0-SNAPSHOT.jar org.springframework.boot.loader.launch.PropertiesLauncher --bootstrap localhost:9092 --source incident-events.detector-dlt --partition 0 --offset 7
```

Append `--execute` to publish the selected record back to `incident-events`;
`--target` can select another explicitly prepared non-DLT topic. Use
`incident-events.observer-dlt` for observer failures. The source coordinate is
the DLT record's coordinate, not its original source-topic offset.

The CLI uses the repository's existing Kafka client dependency and is intended
for the local PLAINTEXT broker. It refuses DLT destinations and limits replay
chains to three attempts. A failed broker acknowledgment exits with an error.
Repeated manual commands may still publish duplicates; stable event IDs let the
durable inbox deduplicate accepted business events. Payload timestamps are not
rewritten, so old events will remain outside the live detection window. Replay
does not repair invalid JSON or guarantee the original event order.

Interview example: after repairing a database outage, replay a failed payment
event. If it was saved before the consumer crashed, its event ID already exists
and intake treats it as a duplicate. If it was never saved, intake accepts it
provided it remains in the detection window. Practice: why must replay retain
the original event ID rather than generate a new one?
