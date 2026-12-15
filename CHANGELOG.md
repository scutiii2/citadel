# Changelog

## Unreleased

- Portcullis keeps its private-extension encryption key next to its database. Existing installations must copy their original key into the data directory before upgrading; see [deployment](docs/deployment.md).
- Stronghold connects to the stack's Bard, Scribe and Lens through shared token files. No address or token is typed; saved addresses still replace the built-in ones.
