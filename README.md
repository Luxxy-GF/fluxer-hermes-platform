# Fluxer Hermes Platform Plugin

This is a Hermes-style platform plugin for Fluxer. It mirrors the layout of
`plugins/platforms/discord` in `NousResearch/hermes-agent` and vendors the
current `fluxer.py` source under `vendor/fluxer`, so the plugin does not depend
on `fluxer.py` being uploaded to PyPI or installed globally.

## Install

Copy this folder into a Hermes checkout:

```text
hermes-agent/plugins/platforms/fluxer
```

Set at least:

```sh
FLUXER_BOT_TOKEN=...
```

Optional environment variables:

- `FLUXER_ALLOWED_USERS`: comma-separated user IDs.
- `FLUXER_ALLOW_ALL_USERS`: set to `true` for open development bots.
- `FLUXER_HOME_CHANNEL`: default channel ID for notifications.
- `FLUXER_API_URL`: alternate API URL for a self-hosted Fluxer instance.

If Hermes does not yet define `Platform.FLUXER`, the adapter falls back to the
plain platform id `"fluxer"`. A host-side enum/config patch may still be needed
depending on the Hermes version you install it into.
