# Namespace: pack

Manage prompt packs and sealed WORM capsules.

## Lifecycle summary

1. `template-create` — scaffold a pack
2. Edit prompts under the new directory
3. `hash` — compute the geometry hash
4. `verify` — confirm stored hash matches current state
5. `publish` or `publish-all` — seal + archive
6. `vault list` / `vault view` — inspect archive contents
7. `run execute` or `execution sandbox` — execute sealed content

## Commands

See [reference.md](../reference.md#namespace-pack) for all flags and signatures.

## Common pitfalls

- `pack hash ./dir` requires a directory, not a file.
- `pack verify <version>` compares against the stored manifest; use `--manifest-hash` to provide an expected hash.
- `pack publish` seals the payload to the specified `<output_tubz>` path; if that path is under `prompt_vault`, use `vault list` to confirm it landed correctly.

## Related

- [data-formats/tubz.md](../data-formats/tubz.md)
- [workflows/pack-lifecycle.md](../workflows/pack-lifecycle.md)
