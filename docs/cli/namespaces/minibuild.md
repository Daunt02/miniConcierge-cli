# Namespace: minibuild

Continuous build engine for sealed TUBz execution matrices.

## Commands

| Command | Purpose |
|---|---|
| `minibuild run <source_dir> <version>` | Compile a directory into a versioned `.tubz`. |
| `minibuild view-tubz <tubz_path>` | Introspect the geometric structure of an artifact. |
| `minibuild status [version]` | Check sealed capsule signatures and steps. |
| `minibuild compile-docs` | Compile repository documentation into capsules. |
| `minibuild engine-start` | Start the Continuous Build Engine. |

## Examples

```bash
python -m cli.main minibuild run ./my_pack 1.0.0
python -m cli.main minibuild view-tubz my_pack_v1.0.0.tubz
python -m cli.main minibuild status 1.0.0
python -m cli.main minibuild engine-start --daemon
```

## Related

- [reference.md](../reference.md#namespace-minibuild)
- [data-formats/tubz.md](../data-formats/tubz.md)
- [workflows/pack-lifecycle.md](../workflows/pack-lifecycle.md)
