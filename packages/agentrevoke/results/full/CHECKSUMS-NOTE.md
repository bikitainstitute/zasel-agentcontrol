# Note on CHECKSUMS.sha256

`CHECKSUMS.sha256` is the frozen record made when the study finished. It is not edited. A copy is also in the [`v0.1-study-data` release](https://github.com/bikitainstitute/zasel-agentziso/releases/tag/v0.1-study-data).

On 21 December 2026 (commit b66c7e7), the scenario and fixture files moved into the package, so that `pip install` includes them:

| Old path | New path |
|---|---|
| `scenarios/*.yaml` | `src/agentrevoke/scenarios/*.yaml` |
| `fixtures/*.yaml` | `src/agentrevoke/fixtures/*.yaml` |

Their contents did not change. To check every fingerprinted file, run this from `packages/agentrevoke`:

```bash
sed -E 's#  (scenarios|fixtures)/#  src/agentrevoke/\1/#' results/full/CHECKSUMS.sha256 | sha256sum -c -
```

`full.sqlite` comes from the release. Put it at `results/full/full.sqlite` first.
