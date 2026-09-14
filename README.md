# iGPSPORT Intervals Relay

A self-hosted Docker relay for iGPSPORT and Intervals.icu users. It imports
original FIT activities into Intervals.icu, can export upcoming planned
workouts to iGPSPORT, and can optionally transfer verified cycling rider
settings from Intervals.icu to iGPSPORT.

This is an independent project. It is not affiliated with iGPSPORT or
Intervals.icu.

## Quick start

1. Copy `.env.example` to a local credential file that is not committed.
2. Set your iGPSPORT account credentials and Intervals.icu API key.
3. Start the service with Docker Compose, passing that local credential file:

   ```bash
   docker compose --env-file <local-env-file> up -d --build
   ```

4. Follow the container logs for status-only sync summaries:

   ```bash
   docker compose --env-file <local-env-file> logs -f relay
   ```

The default mode imports activities. Planned-workout export and rider-settings
sync are opt-in; review `.env.example` before enabling either.

## Data and credentials

Credentials, FIT files, and relay state stay on the machine running Docker.
They must never be committed, pasted into issues, or attached to pull
requests. Disable FIT retention if you do not need local debugging copies.

## Contributing

Issues and pull requests are welcome. Read `AGENTS.md` for contributor and
automation safety rules. Please provide synthetic examples only.

## License

MIT. See `LICENSE` and `THIRD_PARTY_NOTICES.md`.
