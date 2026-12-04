# Stage-Tree Attestations — standing release-stage worktrees (2026-12-04)

**What this is.** A READ-ONLY attestation capture of the standing release-stage worktrees on
this host, taken so that build-provenance facts which live **only inside a stage tree** are not
destroyed when the tree is eventually closed.

**The class is CONTENT-DEFINED, not name-defined.** A tree is a member of the class iff it
carries a DETACHED HEAD sitting exactly on a release tag AND both build-provenance sidecars
(`dist/ensemble-prod.build-provenance.json` and
`frontend/dist/frontend/browser/index.html.build-provenance.json`). The basename glob
`ensemble-src-wt-stage-*` is only a NAME filter and neither covers nor equals the class:
rows 1–12 below are the 12 glob-named SUBSET of the class; the glob MISSES three genuine class
members (rows 13–15, `ensemble-src-wt-sfw-stage` / `ensemble-src-wt-sfw-stage2` /
`ensemble-src-wt-sfw-gate`, added in the round-2 and round-3 addenda below); and it also matches
one NON-member (`ensemble-src-wt-stage-v0.32.16`,
observed 2026-12-04T12:07Z: born 2026-12-04T12:05:51Z, on branch `release/v0.32.16`, HEAD
`8406f49474` not exactly at a tag, no sidecars — an in-flight build, outside the class and
outside this capture).

- **Capture timestamp (UTC):** 2026-12-04T08:44Z → 2026-12-04T08:50Z (2026-12-04).
- **Capture re-verified at:** 2026-12-04T08:51:29Z (tree count + porcelain re-read).
- **Scope of the measurement:** read-only git (`GIT_OPTIONAL_LOCKS=0`), file reads, `sha256sum`, `du -sh`, `stat`.
- **THIS IS A CAPTURE ONLY.** Nothing was deleted, archived, landed, committed, pushed, cleaned,
  pruned, repaired or locked. No branch or worktree was created. No stage tree was modified.
- **Canonical checkout `/home/nea/ensemble-src` was used for READ-ONLY inspection only.**
- **Capture executed from:** `/home/nea/ensemble-src-wt-worktree-close-after-merge` (branch `feature/stage-tree-lifecycle`, HEAD `01d271f818514aa768013a8b38d3802780418b50` == `origin/latest`).
- **Round-2 addendum (2026-12-04T12:44Z, ENSEMBLE-49-B review):** the class was re-enumerated
  CONTENT-DEFINED (detached at a release tag AND carrying both sidecars) instead of by the
  basename glob; the two glob-external members were measured READ-ONLY (`GIT_OPTIONAL_LOCKS=0`,
  `du -sh`, `du -s --block-size=1` one tree per invocation) and appended as rows 13–14; every
  count was restated over 14 trees AT THAT TIME (superseded by round 3: 15 trees / rows 13–15).
  Executed from the same worktree (branch `feature/stage-tree-lifecycle`), still a CAPTURE ONLY.
- **Round-3 addendum (2026-12-04T13:19Z, ENSEMBLE-49-B follow-up):** a THIRD glob-external class
  member, `ensemble-src-wt-sfw-gate` (v0.32.3), was measured READ-ONLY (`GIT_OPTIONAL_LOCKS=0`,
  `du -sh`, `du -s --block-size=1` one tree per invocation) and appended as row 15; every count
  and total was restated over 15 trees (24,188,198,912 bytes = 22.52 GiB). Executed from the
  same worktree (branch `feature/stage-tree-lifecycle`), still a CAPTURE ONLY.

## Why this capture exists

The build-provenance sidecars live ONLY inside each stage tree — the FE sidecar is deliberately
excluded from the release payload. `manifest.source_commit`, `manifest.binary_sha256` and the FE
manifest sha survive in `releases/<v>/`; but `git_dirty`, `build_at`, `build_tool` and
`rollback_safe`'s SOURCE exist NOWHERE ELSE. The same loss was already recorded once for
v0.25.2 (`.agents/tester/PACKS.md:2970`). Removing a stage tree without capturing these destroys
them permanently. Every field below is therefore captured here BEFORE any close/remove decision.

## Stage-tree attestation table (15 rows: 12 glob-named + 3 glob-external class members)

`BE sidecar` = `<tree>/dist/ensemble-prod.build-provenance.json` (the pyinstaller artifact).
`FE sidecar` = `<tree>/frontend/dist/frontend/browser/index.html.build-provenance.json`.
The `sha256(file)` column is the hash of the sidecar FILE ITSELF; `artifact_sha256` is the field
INSIDE the sidecar. Both are recorded so the attestation is reproducible byte-for-byte.
The FE `artifact_sha256` is the sha256 OF `<tree>/frontend/dist/frontend/browser/index.html`
itself — the sidecar's `artifact_path` names exactly that file; verified by independent re-hash
for rows 13–15.

| # | Stage tree | HEAD sha | Exact tag at HEAD | BE sidecar | BE sha256(file) | BE artifact_sha256 | git_dirty | BE build_at | BE build_tool | FE sidecar | FE sha256(file) | FE artifact_sha256 | FE build_at / build_tool | `git status --porcelain` | Size | Dir birth (UTC) |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | `ensemble-src-wt-stage-ari-empyrea-v0328` | `14d07f8e9676e8d796a988c9b647d4bd72689291` | `v0.32.8` | present | `db29890784bbc00bb5ceb9b86df8467314cf21d62bc2160f2a39e7a332ce5a73` | `4e036d446d9bb13617a7faf3738225ea0b3cb7844478a4cbf3552a385624336f` | false | 2026-12-02T15:07:03Z | pyinstaller:ensemble.spec | present | `03483bb6cffc204e5926e14d785c8773a740dfbff52ef78ec7a84a7319d8b03e` | `77586ecd498a22cad57a9f824602e4856fe0fc2ffddfec80595913461a845fa7` | 2026-12-02T15:03:20Z / npm run build:frontend | (clean) | `1.6G` | 2026-12-02 15:00:11.561746191 +0000 |
| 2 | `ensemble-src-wt-stage-v0.32.0` | `c731696f21af1dee46367b86d9293f7c89bcc780` | `v0.32.0` | present | `c982988a0a134327b4e000a4a20eb6567c1287c9db787600fa2e725716bd76e9` | `19b145472241fe87a7266a1e6c6db2f3bab20b6df34fdf59ce03b16097847f2c` | false | 2026-11-30T20:09:59Z | pyinstaller:ensemble.spec | present | `599c4e00c02ee849b836baba2ebfd7018bab6796b9c6821b5ffd7fc9f08e6a6c` | `59b7cc2b0ecee7c4ff3ff41377b0e6450a0635869a2139175512996a30851d7a` | 2026-11-30T20:06:43Z / npm run build:frontend | (clean) | `1.6G` | 2026-11-30 20:05:04.044821257 +0000 |
| 3 | `ensemble-src-wt-stage-v0.32.11` | `ce13f29bbe2681574ad3540cfb0e6a35a8655716` | `v0.32.11` | present | `b9740928e64523920027d747b97bde6b6b68b8a9198b671e6a489337fd96b10b` | `e0a28a926331e3a9dcd7bbfa639be1f4aae6f1c8998f993c287131a221523484` | false | 2026-12-03T05:24:53Z | pyinstaller:ensemble.spec | present | `de6e80d6a42968e19a1d2417f0a45c72947e449d0d15ac498cc0c947b2cf9942` | `77586ecd498a22cad57a9f824602e4856fe0fc2ffddfec80595913461a845fa7` | 2026-12-03T05:22:04Z / npm run build:frontend | (clean) | `1.6G` | 2026-12-03 05:20:17.964432558 +0000 |
| 4 | `ensemble-src-wt-stage-v0.32.12` | `859a28382ce6679481207e7279740125e447f73a` | `v0.32.12` | present | `5037ca5dea3ddc8b3087a49232d2695813acd3ececa97a2c35e76a146e16f8fa` | `ac59d0047272aedf591fdc88252bcd9d4ac31f78c07662f9dd638874e8a40364` | false | 2026-12-03T07:35:31Z | pyinstaller:ensemble.spec | present | `14fee2e5c47cb357c19f96104ece91a357878a9f28d3fcb6ede3b760b61c64d9` | `77586ecd498a22cad57a9f824602e4856fe0fc2ffddfec80595913461a845fa7` | 2026-12-03T07:32:59Z / npm run build:frontend | (clean) | `1.6G` | 2026-12-03 07:31:19.534658611 +0000 |
| 5 | `ensemble-src-wt-stage-v0.32.13` | `07c766789ee61403e4ed2b84ee56c0cff953f216` | `v0.32.13` | present | `c63be73f519153f23dc827a880387a6e5439a3bdb31e86d99a33df3d6846a3f2` | `e1a61de68cad6477742e67451757476f34ff0cbd2103439cf82a71fc0f012763` | false | 2026-12-03T08:31:52Z | pyinstaller:ensemble.spec | present | `1794d3c755d113aa3d0273026741f8591314dca31ae8a2c5c9d295b6def64d88` | `77586ecd498a22cad57a9f824602e4856fe0fc2ffddfec80595913461a845fa7` | 2026-12-03T08:29:20Z / npm run build:frontend | (clean) | `1.6G` | 2026-12-03 08:27:52.278899249 +0000 |
| 6 | `ensemble-src-wt-stage-v0.32.15` | `0f63e145d8d363754cc1e78285a0839917130a23` | `v0.32.15` | present | `5eadc0fa4bf52ba0abc49b9faa3f90ff38effb4b02ac9366711d269bbdbd5b7a` | `61159b99df09d3515357ae45001ede0f32259d13df7dadd6c9693803a936b06f` | false | 2026-12-03T18:37:08Z | pyinstaller:ensemble.spec | present | `bdf753c10df19f8025787f132910e5689d62a31514d028bffbd5b87fb5d619b2` | `77586ecd498a22cad57a9f824602e4856fe0fc2ffddfec80595913461a845fa7` | 2026-12-03T18:33:24Z / npm run build:frontend | (clean) | `1.6G` | 2026-12-03 18:32:06.583558198 +0000 |
| 7 | `ensemble-src-wt-stage-v03137` | `f30d0d917e4cec57ec5476b88f260ca0ea8761aa` | `v0.31.37` | present | `a304ccab0c03741895aa752ce3adf7951c7e1816941724ce209f77fcd8726f79` | `a42185ff38e359aa09b5c00dacf9817c3f02b221f1439cfd551e41049910943c` | false | 2026-11-23T00:47:55Z | pyinstaller:ensemble.spec | present | `9c444ce9fbe84305163882c1650c0de43782ed86e88c38c1e47bdc367678b592` | `8f13546470d5437481d984295c726dc46b86b05bde14df3a3c2d0defa8d8645d` | 2026-11-23T00:57:21Z / npm run build:frontend | ?? .agents/tester/RESULTS/sonic-two-defect-lanes-20261122-results.md | `1.5G` | 2026-11-23 00:43:06.221392253 +0000 |
| 8 | `ensemble-src-wt-stage-v0325` | `9077373194e86cce17437106dd913601bb71bde8` | `v0.32.5` | present | `0877c9bfa06964ac4570beeb3476e7b557e4a96af29180eeb4e21f3249c9906d` | `e450176f626688ac12a3ec7f2e8ac6368ecb112969cfb5b5849497dbecfd19ad` | false | 2026-12-02T06:18:24Z | pyinstaller:ensemble.spec | present | `a3aa1bb6b343aa1e49dcb148f9db68b3358320621bf374e76f68fb22cd77fac5` | `59b7cc2b0ecee7c4ff3ff41377b0e6450a0635869a2139175512996a30851d7a` | 2026-12-02T06:15:10Z / npm run build:frontend | (clean) | `1.6G` | 2026-12-02 06:13:22.451462420 +0000 |
| 9 | `ensemble-src-wt-stage-v0326` | `d6f00f7364de5bf422635502fc5cba7ebdb28af7` | `v0.32.6` | present | `d5d8b53fe6d7a4c0a1ac270e947c732aabffac60304ea2e2eca1557a3897b0a5` | `57f92d79d634aad6c38969f2f298f82c2cfa8d96bbf7c123df699e15413bb144` | false | 2026-12-02T10:09:52Z | pyinstaller:ensemble.spec | present | `df583f56e96f3b3506201721c70513ae0954c11399f1eefd3ec786d138198be8` | `59b7cc2b0ecee7c4ff3ff41377b0e6450a0635869a2139175512996a30851d7a` | 2026-12-02T10:07:18Z / npm run build:frontend | (clean) | `1.6G` | 2026-12-02 10:04:58.369102125 +0000 |
| 10 | `ensemble-src-wt-stage-v0327` | `592a406bf26e187b308e3608fc8bbeba85cd9117` | `v0.32.7` | present | `c274a501a79a0424f120222c1011f63c2f6622fe9dd6b38e806b571d5da2240d` | `b303656814d93f873337e7eed3b170fe3a0d259de8d09bedc2610fdc364f4c6e` | false | 2026-12-02T14:39:11Z | pyinstaller:ensemble.spec | present | `ed0ef7adf982d0a0a3dd21c453ec8202bac1d96114a2752218adeae9d775287d` | `59b7cc2b0ecee7c4ff3ff41377b0e6450a0635869a2139175512996a30851d7a` | 2026-12-02T14:36:37Z / npm run build:frontend | (clean) | `1.6G` | 2026-12-02 14:34:12.947989989 +0000 |
| 11 | `ensemble-src-wt-stage-v0342-rider` | `ea5325a60ed3c7c04b32a3eeeaa5dea83565bf26` | `v0.31.42` | present | `54db73bc0d527a12a2e057c333c8c1e8abe9a1df3c31226b69b41da5c429d341` | `f3219749240cbe156694dd22d92bd09f1b5cd9c9b255f98b75d6b74607336eb4` | false | 2026-11-23T09:13:34Z | pyinstaller:ensemble.spec | present | `9e5d51665910b1e5d4fd34933a01cba95c53156be655ee99156ad4583180c007` | `8f13546470d5437481d984295c726dc46b86b05bde14df3a3c2d0defa8d8645d` | 2026-11-23T09:10:54Z / npm run build:frontend | M .agents/shared/planning/agentic-bridge-repin/decisions.md | `1.5G` | 2026-11-23 09:09:26.289218838 +0000 |
| 12 | `ensemble-src-wt-stage-v3214` | `ab8ab3f199e06152c4a7fd0e39be3d0196090f11` | `v0.32.14` | present | `688f6ef4a28adf1cb27ca1ca74e694c9de0ac4b2505f2bccf4375591e9c202eb` | `08a334bc1c81e2a6a2f3320575f580bcf0e942f20e817068d994a3ce5d4fcf0f` | false | 2026-12-03T09:57:42Z | pyinstaller:ensemble.spec | present | `a1faadd68de130ef37a1cbf397f4de6be0a973fc61fc09532f37bac6c6fb50e5` | `77586ecd498a22cad57a9f824602e4856fe0fc2ffddfec80595913461a845fa7` | 2026-12-03T09:55:01Z / npm run build:frontend | (clean) | `1.6G` | 2026-12-03 09:53:25.985431336 +0000 |
| 13 | `ensemble-src-wt-sfw-stage` | `b8189cd790e91aa69022a4557effb4ac23c583b9` | `v0.32.2` | present | `90dbd0b0aaa881bcd0473a7374626c4497d693bf46b9cd2434a8efdec1fc5341` | `58b9ba89d515fe8e88ea2ce20bd2dc1405f1b55dfd0256200a88f0349458878a` | false | 2026-12-01T19:51:37Z | pyinstaller:ensemble.spec | present | `1460c4063dbfaf3217732ad95878f430f10e4ade09ef22498b4b31e5dd72b71f` | `59b7cc2b0ecee7c4ff3ff41377b0e6450a0635869a2139175512996a30851d7a` | 2026-12-01T19:45:57Z / npm run build:frontend | (clean) | `1.6G` | 2026-12-01 19:26:37.445055897 +0000 |
| 14 | `ensemble-src-wt-sfw-stage2` | `6b79cc9008947acd3bae85838c81ed70082e6241` | `v0.32.4` | present | `2f411fb9590d0dbcd6a1d6f01b9ded638a9a4d998eded09372d7aac836951ec9` | `56395cdbc1c774ad87e6adc58f948f9741ef629e35c48dc2247f11450d2ff18b` | false | 2026-12-02T05:42:12Z | pyinstaller:ensemble.spec | present | `5807bb0b253c1e1ef4db91df7800b0bc2158438fd1ae42f3589511c07db40a09` | `59b7cc2b0ecee7c4ff3ff41377b0e6450a0635869a2139175512996a30851d7a` | 2026-12-02T05:37:23Z / npm run build:frontend | (clean) | `1.6G` | 2026-12-02 05:35:21.234309822 +0000 |
| 15 | `ensemble-src-wt-sfw-gate` | `7f165db8e3b6c2900b6477970cdfe9b5f86bbe44` | `v0.32.3` | present | `dc4b618652e428876aeabf2a8c1b1e417fd7e67ca082702cf9cb411b2455f237` | `5a9577b87eff7b1c7386b0e79105761a146d674ddc92a339939160bfce730d8c` | false | 2026-12-01T21:39:53Z | pyinstaller:ensemble.spec | present | `9984ba74c90152723239c7b6a78f939b9b48c5e2c0799de23f5b1e3be410c595` | `59b7cc2b0ecee7c4ff3ff41377b0e6450a0635869a2139175512996a30851d7a` | 2026-12-01T21:34:00Z / npm run build:frontend | (clean) | `1.6G` | 2026-12-01 21:11:12.910272193 +0000 |

### Sidecar presence summary

| Condition | Count | Trees |
|---|---|---|
| BE sidecar present | 15 | ensemble-src-wt-stage-ari-empyrea-v0328, ensemble-src-wt-stage-v0.32.0, ensemble-src-wt-stage-v0.32.11, ensemble-src-wt-stage-v0.32.12, ensemble-src-wt-stage-v0.32.13, ensemble-src-wt-stage-v0.32.15, ensemble-src-wt-stage-v03137, ensemble-src-wt-stage-v0325, ensemble-src-wt-stage-v0326, ensemble-src-wt-stage-v0327, ensemble-src-wt-stage-v0342-rider, ensemble-src-wt-stage-v3214, ensemble-src-wt-sfw-stage, ensemble-src-wt-sfw-stage2, ensemble-src-wt-sfw-gate |
| BE sidecar **missing** | 0 | - |
| FE sidecar present | 15 | ensemble-src-wt-stage-ari-empyrea-v0328, ensemble-src-wt-stage-v0.32.0, ensemble-src-wt-stage-v0.32.11, ensemble-src-wt-stage-v0.32.12, ensemble-src-wt-stage-v0.32.13, ensemble-src-wt-stage-v0.32.15, ensemble-src-wt-stage-v03137, ensemble-src-wt-stage-v0325, ensemble-src-wt-stage-v0326, ensemble-src-wt-stage-v0327, ensemble-src-wt-stage-v0342-rider, ensemble-src-wt-stage-v3214, ensemble-src-wt-sfw-stage, ensemble-src-wt-sfw-stage2, ensemble-src-wt-sfw-gate |
| FE sidecar **missing** | 0 | - |
| Tree with a dirty porcelain | 2 | ensemble-src-wt-stage-v03137, ensemble-src-wt-stage-v0342-rider |

**A missing sidecar would be a different condition from a mismatching one.** All 15 trees carry
BOTH sidecars, so no tree is in the missing-sidecar condition. The only differing condition present
is attribution (below), which is a *manifest-availability* condition, not a sidecar condition.

## Attribution — BY SHA, NEVER BY PATH

A stage tree's NAME can lie about its content. Ground truth from 2026-10-21: the v0.26.3 sidecars
were found inside a stale-named `wt-stage-v0262`; attribution was by `artifact_sha256 ==`
`manifest.binary_sha256`, not by path. The same rule is applied here.

### The surviving release-manifest corpus

`/home/nea/ensemble-src/releases/` does **not** exist. The manifests live in the LIVE INSTALL:
`/home/nea/agents-ensemble/releases/<v>/manifest.json`. Only **four** release dirs survive, and only these four carry a
top-level `binary_sha256`:

| Surviving release dir | `binary_sha256` | `source_commit` | `staged_at` |
|---|---|---|---|
| `v0.31.44` | `de00251278bf9e4c9d26429b1b090ab278ce09ccb48dc9e41006f6187ac04218` | `7243143d08b623786129c4d03ce019d5a3ca2763` | 2026-11-23T16:54:50Z |
| `v0.31.67` | `5ecd2df4d346d9db3c4362228519853874f298c5320e8426b9dacf3ba486b1c9` | `434b03795febfd1288cd6361fb00083871254761` | 2026-11-29T06:27:42Z |
| `v0.32.10` | `73afabac5811027627eb0c9d0dadeff378c0bae619dd15927964aa4d8e409d20` | `6aaa2bb89bb0fb2fa707609d04065385dc2e6e1b` | 2026-12-02T18:00:10Z |
| `v0.32.15` | `61159b99df09d3515357ae45001ede0f32259d13df7dadd6c9693803a936b06f` | `0f63e145d8d363754cc1e78285a0839917130a23` | 2026-12-03T18:39:17Z |

Trim evidence that older release dirs were removed: `state.json.pre-trim.20261118T080323Z.bak`,
`state.json.pre-reset.20261119T071036Z.bak`, `state.json.pre-repair.20261201T035050Z.bak` all sit
beside the live `state.json`; only the four version dirs above remain.

### Per-tree attribution result (three-way, not collapsed)

The distinction below is load-bearing for the Close Gate: **"cannot verify" is not "differs".**
A tree whose release manifest was trimmed is neither attributable NOR provably mismatched.

| Stage tree | BE `artifact_sha256` | Surviving manifest with that `binary_sha256` | Verdict |
|---|---|---|---|
| `ensemble-src-wt-stage-ari-empyrea-v0328` | `4e036d446d9bb13617a7faf3738225ea0b3cb7844478a4cbf3552a385624336f` | none | **UNVERIFIABLE — the release manifest no longer exists** (CANNOT VERIFY; *not* a proven mismatch) |
| `ensemble-src-wt-stage-v0.32.0` | `19b145472241fe87a7266a1e6c6db2f3bab20b6df34fdf59ce03b16097847f2c` | none | **UNVERIFIABLE — the release manifest no longer exists** (CANNOT VERIFY; *not* a proven mismatch) |
| `ensemble-src-wt-stage-v0.32.11` | `e0a28a926331e3a9dcd7bbfa639be1f4aae6f1c8998f993c287131a221523484` | none | **UNVERIFIABLE — the release manifest no longer exists** (CANNOT VERIFY; *not* a proven mismatch) |
| `ensemble-src-wt-stage-v0.32.12` | `ac59d0047272aedf591fdc88252bcd9d4ac31f78c07662f9dd638874e8a40364` | none | **UNVERIFIABLE — the release manifest no longer exists** (CANNOT VERIFY; *not* a proven mismatch) |
| `ensemble-src-wt-stage-v0.32.13` | `e1a61de68cad6477742e67451757476f34ff0cbd2103439cf82a71fc0f012763` | none | **UNVERIFIABLE — the release manifest no longer exists** (CANNOT VERIFY; *not* a proven mismatch) |
| `ensemble-src-wt-stage-v0.32.15` | `61159b99df09d3515357ae45001ede0f32259d13df7dadd6c9693803a936b06f` | **v0.32.15** | **ATTRIBUTED — name and sha AGREE** (corroborated: manifest `source_commit` == sidecar `git_head`) |
| `ensemble-src-wt-stage-v03137` | `a42185ff38e359aa09b5c00dacf9817c3f02b221f1439cfd551e41049910943c` | none | **UNVERIFIABLE — the release manifest no longer exists** (CANNOT VERIFY; *not* a proven mismatch) |
| `ensemble-src-wt-stage-v0325` | `e450176f626688ac12a3ec7f2e8ac6368ecb112969cfb5b5849497dbecfd19ad` | none | **UNVERIFIABLE — the release manifest no longer exists** (CANNOT VERIFY; *not* a proven mismatch) |
| `ensemble-src-wt-stage-v0326` | `57f92d79d634aad6c38969f2f298f82c2cfa8d96bbf7c123df699e15413bb144` | none | **UNVERIFIABLE — the release manifest no longer exists** (CANNOT VERIFY; *not* a proven mismatch) |
| `ensemble-src-wt-stage-v0327` | `b303656814d93f873337e7eed3b170fe3a0d259de8d09bedc2610fdc364f4c6e` | none | **UNVERIFIABLE — the release manifest no longer exists** (CANNOT VERIFY; *not* a proven mismatch) |
| `ensemble-src-wt-stage-v0342-rider` | `f3219749240cbe156694dd22d92bd09f1b5cd9c9b255f98b75d6b74607336eb4` | none | **UNVERIFIABLE — the release manifest no longer exists** (CANNOT VERIFY; *not* a proven mismatch) |
| `ensemble-src-wt-stage-v3214` | `08a334bc1c81e2a6a2f3320575f580bcf0e942f20e817068d994a3ce5d4fcf0f` | none | **UNVERIFIABLE — the release manifest no longer exists** (CANNOT VERIFY; *not* a proven mismatch) |
| `ensemble-src-wt-sfw-stage` | `58b9ba89d515fe8e88ea2ce20bd2dc1405f1b55dfd0256200a88f0349458878a` | none | **UNVERIFIABLE — the release manifest no longer exists** (CANNOT VERIFY; *not* a proven mismatch) |
| `ensemble-src-wt-sfw-stage2` | `56395cdbc1c774ad87e6adc58f948f9741ef629e35c48dc2247f11450d2ff18b` | none | **UNVERIFIABLE — the release manifest no longer exists** (CANNOT VERIFY; *not* a proven mismatch) |
| `ensemble-src-wt-sfw-gate` | `5a9577b87eff7b1c7386b0e79105761a146d674ddc92a339939160bfce730d8c` | none | **UNVERIFIABLE — the release manifest no longer exists** (CANNOT VERIFY; *not* a proven mismatch) |

- **ATTRIBUTED (manifest found, sha matches):** 1 of 15 — `ensemble-src-wt-stage-v0.32.15`.
- **UNVERIFIABLE (manifest trimmed away; comparison impossible; NOT a proven mismatch):** 14 of 15.
- **PROVABLY MISMATCHED (attributable but sha differs):** **0 of 15** — no tree in this corpus
  can be shown to be a mismatching build, because for 14 of them the comparison cannot be made at all.
- **NAME-vs-SHA DISAGREEMENT: none.** The one attributable tree's name agrees with its sha
  (`stage-v0.32.15` → `v0.32.15`, and `current` → `v0.32.15`).

### Independent corroboration for the 14 unverifiable trees (candidate, not proof)

Because 14 trees have no surviving release manifest, their *name claim* cannot be checked against
a release manifest. A second, independent ground truth exists and was measured: every stage tree is
a DETACHED HEAD sitting exactly on a release **git tag**. All 15 tag readings AGREE with the tree
name (the names compress the version: `v03137`→`v0.31.37`, `v0325`→`v0.32.5`, `v3214`→`v0.32.14`,
`v0342-rider`→`v0.31.42`, `v0328`→`v0.32.8`; rows 13–15 carry the version verbatim):

| Stage tree | Name implies | Exact tag at HEAD | Name vs tag |
|---|---|---|---|
| `ensemble-src-wt-stage-ari-empyrea-v0328` | v0.32.8 (lane descriptor `ari-empyrea`) + v0.32.8 | `v0.32.8` | AGREE |
| `ensemble-src-wt-stage-v0.32.0` | v0.32.0 | `v0.32.0` | AGREE |
| `ensemble-src-wt-stage-v0.32.11` | v0.32.11 | `v0.32.11` | AGREE |
| `ensemble-src-wt-stage-v0.32.12` | v0.32.12 | `v0.32.12` | AGREE |
| `ensemble-src-wt-stage-v0.32.13` | v0.32.13 | `v0.32.13` | AGREE |
| `ensemble-src-wt-stage-v0.32.15` | v0.32.15 | `v0.32.15` | AGREE |
| `ensemble-src-wt-stage-v03137` | v03137 | `v0.31.37` | AGREE |
| `ensemble-src-wt-stage-v0325` | v0325 | `v0.32.5` | AGREE |
| `ensemble-src-wt-stage-v0326` | v0326 | `v0.32.6` | AGREE |
| `ensemble-src-wt-stage-v0327` | v0327 | `v0.32.7` | AGREE |
| `ensemble-src-wt-stage-v0342-rider` | v0.31.42 (rider) | `v0.31.42` | AGREE |
| `ensemble-src-wt-stage-v3214` | v3214 | `v0.32.14` | AGREE |
| `ensemble-src-wt-sfw-stage` | v0.32.2 | `v0.32.2` | AGREE |
| `ensemble-src-wt-sfw-stage2` | v0.32.4 | `v0.32.4` | AGREE |
| `ensemble-src-wt-sfw-gate` | v0.32.3 | `v0.32.3` | AGREE |

**Caveat, stated plainly:** a tag at HEAD identifies the COMMIT the tree was cut from. It does
**not** prove the binary inside the tree equals the released binary of that version — that proof
needs the release manifest, which is gone for 14 of the 15 trees. So the tag reading is a
*candidate* attribution, sufficient to say "no name-vs-sha disagreement was found", and NOT
sufficient to satisfy a gate rule that demands `artifact_sha256 == manifest.binary_sha256`.

### FE artifact sha is NOT a discriminator — do not use it for attribution

Measured: the FE `artifact_sha256` value repeats across DIFFERENT versions and across DIFFERENT
trees, so FE matching is ambiguous and must not be used as an attribution key:

| FE `artifact_sha256` | Appears in trees | Matches released FE index.html of |
|---|---|---|
| `77586ecd498a22cad57a9f824602e4856fe0fc2ffddfec80595913461a845fa7` | ensemble-src-wt-stage-ari-empyrea-v0328, ensemble-src-wt-stage-v0.32.11, ensemble-src-wt-stage-v0.32.12, ensemble-src-wt-stage-v0.32.13, ensemble-src-wt-stage-v0.32.15, ensemble-src-wt-stage-v3214 | v0.32.10, v0.32.15 |
| `59b7cc2b0ecee7c4ff3ff41377b0e6450a0635869a2139175512996a30851d7a` | ensemble-src-wt-stage-v0.32.0, ensemble-src-wt-stage-v0325, ensemble-src-wt-stage-v0326, ensemble-src-wt-stage-v0327, ensemble-src-wt-sfw-stage, ensemble-src-wt-sfw-stage2, ensemble-src-wt-sfw-gate | v0.31.67 (verifiable match only — rows 13–15's own release manifests are evicted, so their released-FE match is not checkable) |
| `8f13546470d5437481d984295c726dc46b86b05bde14df3a3c2d0defa8d8645d` | ensemble-src-wt-stage-v03137, ensemble-src-wt-stage-v0342-rider | v0.31.44 |

The BE (pyinstaller) `artifact_sha256` is the unique per-build key; the FE `index.html` hash is
byte-identical across releases whose frontend source did not change (e.g. `77586ecd…` is the
released FE index.html of BOTH `v0.32.10` and `v0.32.15`).

## The three glob-external class members (retention-evicted) — rows 13–15

`ensemble-src-wt-sfw-stage` (v0.32.2), `ensemble-src-wt-sfw-stage2` (v0.32.4) and
`ensemble-src-wt-sfw-gate` (v0.32.3) are genuine release-stage trees that the round-1 basename
glob missed. Measured READ-ONLY — every measurement below was taken with `GIT_OPTIONAL_LOCKS=0`
(rows 13–14 between session start 2026-12-04T11:59Z and the first write; row 15 in the round-3
pass at 13:19Z):

- All three are DETACHED exactly at their release tag and CLEAN (`git status --porcelain` empty).
- All three carry BOTH build-provenance sidecars; all four construction-proof legs (i)–(iv) hold
  (see the §3b table below).
- All three are **retention-evicted**: their release dirs (`v0.32.2`, `v0.32.4`, `v0.32.3`) do NOT
  survive in `/home/nea/agents-ensemble/releases/` (only v0.31.44, v0.31.67, v0.32.10, v0.32.15
  remain), so `manifest=evicted` for all three and the ladder verdict is
  `tag+sidecar-self-consistent` (all four legs hold, manifest-match impossible).
- **Load-bearing consequence:** because the release payload was retention-evicted, the pyinstaller
  binary (`dist/ensemble-prod`) and BOTH sidecars of v0.32.2 exist ONLY inside
  `ensemble-src-wt-sfw-stage`, the same holds for v0.32.4 only inside
  `ensemble-src-wt-sfw-stage2`, and for v0.32.3 only inside `ensemble-src-wt-sfw-gate`. Closing
  any of the three trees with `--force` (or any payload-discarding removal) DESTROYS the only
  surviving copy of that release's payload plus the `git_dirty`, `build_at`, `build_tool`
  provenance facts. Capture-before-close applies to these three trees with the highest urgency —
  for the other 11 unverifiable trees at least the class of loss is the same, but here even the
  manifest-side copies are gone.
- All three PREDATE the round-1 capture (birth 2026-12-01T19:26:37Z, 2026-12-02T05:35:21Z and
  2026-12-01T21:11:12Z vs capture 2026-12-04T08:44Z) — they were standing and measurable at
  round-1 time; the glob, not their absence, is why they were missed.

## Measured footprint (per-tree standalone `du`)

Method: `du -s --block-size=1 <tree>` run as ONE invocation PER TREE (15 invocations in the
round-3 re-measure), summed individually — never a single multi-argument `du`, which inode-dedups
shared pages across arguments and understates the sum; display sizes are plain standalone
`du -sh <tree>`. Total re-measured over all 15 trees 2026-12-04T13:0x–13:19Z; the rows-1–12
figures were measured 2026-12-04 after the round-1 capture (08:51Z) and reproduced identically in
the round-3 re-measure:

| Stage tree | bytes (`du -s --block-size=1`) | standalone (`du -sh`) |
|---|---|---|
| `ensemble-src-wt-stage-ari-empyrea-v0328` | 1,613,426,688 | 1.6G |
| `ensemble-src-wt-stage-v0.32.0` | 1,612,025,856 | 1.6G |
| `ensemble-src-wt-stage-v0.32.11` | 1,614,409,728 | 1.6G |
| `ensemble-src-wt-stage-v0.32.12` | 1,614,458,880 | 1.6G |
| `ensemble-src-wt-stage-v0.32.13` | 1,614,467,072 | 1.6G |
| `ensemble-src-wt-stage-v0.32.15` | 1,631,965,184 | 1.6G |
| `ensemble-src-wt-stage-v03137` | 1,578,201,088 | 1.5G |
| `ensemble-src-wt-stage-v0325` | 1,612,451,840 | 1.6G |
| `ensemble-src-wt-stage-v0326` | 1,613,025,280 | 1.6G |
| `ensemble-src-wt-stage-v0327` | 1,624,137,728 | 1.6G |
| `ensemble-src-wt-stage-v0342-rider` | 1,592,905,728 | 1.5G |
| `ensemble-src-wt-stage-v3214` | 1,614,524,416 | 1.6G |
| `ensemble-src-wt-sfw-stage` | 1,612,099,584 | 1.6G |
| `ensemble-src-wt-sfw-stage2` | 1,612,423,168 | 1.6G |
| `ensemble-src-wt-sfw-gate` | 1,627,676,672 | 1.6G |
| **Total (15 trees)** | **24,188,198,912** | **22.52 GiB** |

Total precision note: 24,188,198,912 bytes = 22.5269 GiB exact; the "22.52 GiB" headline is the
figure agreed across lanes (dispatch + runbook, truncating); standard 2-dp rounding would print
22.53. The byte total is the primary, exact figure.

## The unlanded-content note (two dirty trees)

**Both trees below hold UNLANDED content that must be LANDED or ARCHIVED before any removal.**
`--force` (or any removal that discards untracked/modified files) would DESTROY it:

### 1. `ensemble-src-wt-stage-v03137` — untracked tester results

Porcelain line (verbatim):

```
?? .agents/tester/RESULTS/sonic-two-defect-lanes-20261122-results.md
```

Proof the file exists in NO commit (all read-only):

```
$ git -C <tree> status --porcelain -- <path>
?? .agents/tester/RESULTS/sonic-two-defect-lanes-20261122-results.md
$ git -C <tree> ls-files --error-unmatch -- <path>
error: pathspec '.agents/tester/RESULTS/sonic-two-defect-lanes-20261122-results.md' did not match any file(s) known to git
$ git -C <tree> log --all --oneline -- <path>
(no output  ->  exists in NO commit)
$ git -C <tree> cat-file -e 'HEAD:<path>'
fatal: path '...sonic-two-defect-lanes-20261122-results.md' exists on disk, but not in 'HEAD'
```

On-disk artifact: 5658 bytes, `sha256 = 9c85a278a0011df41f1fdc8a3d76fd5cb5f9d7d3744f4fafc8ac8d19c1df0193`,
mtime 2026-11-23 01:25 UTC. First line reads:

> `# SONIC VERIFICATION — two-defect-lanes-20261122 (Leg A sentinel boot-warm + Leg B L-11 retirement)`
> `Verdict: **TEST: PASS**. Merged tree 'f30d0d917' (tag v0.31.37, base v0.31.36 '5f0eafa83') …`

The file even self-identifies the tree's tag as `v0.31.37` — independent corroboration of the
tag-at-HEAD reading for this tree.

### 2. `ensemble-src-wt-stage-v0342-rider` — modified `decisions.md` carrying a §6 block

Porcelain line (verbatim):

```
 M .agents/shared/planning/agentic-bridge-repin/decisions.md
```

`git diff --stat`: `1 file changed, 24 insertions(+), 4 deletions(-)`. The diff ADDS the §6 block
(plus a supersede note pointing at it). Proof the §6 block is ABSENT from HEAD:

```
$ grep -nE '^## ' <worktree copy>
7:## 1. Context (Ari's live diagnosis, 2026-11-23)
27:## 2. Decision ledger
39:## 3. Independent probe of the premise (2026-11-23T15:03Z, this lane)
69:## 4. Blast radius verified
81:## 5. Verification (base vs head — net-new delta)
103:## 6. Post-incident resolution (2026-11-23)     <-- ONLY in the tree

$ git -C <tree> show 'HEAD:<path>' | grep -nE '^## '
7:## 1. Context (Ari's live diagnosis, 2026-11-23)
25:## 2. Decision ledger
37:## 3. Independent probe of the premise (2026-11-23T15:03Z, this lane)
67:## 4. Blast radius verified
79:## 5. Verification (base vs head — net-new delta)
   (NO §6 — the HEAD copy stops at §5)

$ git -C <tree> show 'HEAD:<path>' | grep -n '^## 6'
(no output, exit 1  ->  §6 ABSENT from HEAD)
```

Whole-file hashes (the two copies differ):

| Copy | sha256 |
|---|---|
| worktree copy | `e8c11d10a9d59686e4bb9964b373a68372f8f602339af203d861b456e781222e` |
| `HEAD` copy | `fcfd7548a6f3e11c7e548db8bc46e7532a74d40116d26a9cd2e3598e2821adca` |

**Precision note (do not over-claim):** the literal token `§6` DOES appear in the HEAD copy — in
the D5 row, where it references *"commission §6"* (a different document's section). What is
absent from HEAD is the document's own `## 6. Post-incident resolution (2026-11-23)` section,
which exists only in the tree. The content of that block is load-bearing: it records the
`.env` revert, the Emperor rulings that the alias vocabulary is FIXED and that model swaps are
not an incident-response lever, and that "**v0.31.40 (agentic-bridge) stays staged-unpromoted and
MUST NOT be promoted**" — the shipped correction was the "**v0.31.42 revert rider (D3 executed)**",
now `current` in the live install. That statement independently corroborates this tree's tag
attribution to `v0.31.42`.

## 3b. S2 attribution ladder — construction-proof measurements (read-only, 2026-12-04 round 2)

Read-only application of the ladder written into
`docs/runbooks/stage-tree-lifecycle.md` §S2 (round 2 of ENSEMBLE-49-B). For every
standing stage tree the four construction-proof conditions were actually
checked, not inferred. All 15 trees pass (i)–(iv); only the `v0.32.15` tree
also satisfies S2a (its release manifest survives), so it is `manifest-match`;
the other 14 are `tag+sidecar-self-consistent` with an evicted manifest.
Rows 13–15 (`ensemble-src-wt-sfw-stage`, `ensemble-src-wt-sfw-stage2`,
`ensemble-src-wt-sfw-gate`) were added in the round-2/round-3 review addenda
after the class was re-enumerated CONTENT-DEFINED: the basename glob
`ensemble-src-wt-stage-*` misses them, and their release payloads are
retention-evicted (see the dedicated section above).
`Size` is standalone `du -sh` (one tree per invocation).

| # | Stage tree | tag | tag_commit (short) | head_matches_tag | (i) HEAD==tag^{commit} | (ii) sidecar git_head==tag_commit | (iii) sidecar git_dirty==false | (iv) sidecar artifact_sha256==sha256(dist/ensemble-prod) | attribution | Size (standalone) |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 | `ensemble-src-wt-stage-ari-empyrea-v0328` | `v0.32.8` | `14d07f8e9676` | Y | Y | Y | Y | Y | `tag+sidecar-self-consistent` | `1.6G` |
| 2 | `ensemble-src-wt-stage-v0.32.0` | `v0.32.0` | `c731696f21af` | Y | Y | Y | Y | Y | `tag+sidecar-self-consistent` | `1.6G` |
| 3 | `ensemble-src-wt-stage-v0.32.11` | `v0.32.11` | `ce13f29bbe26` | Y | Y | Y | Y | Y | `tag+sidecar-self-consistent` | `1.6G` |
| 4 | `ensemble-src-wt-stage-v0.32.12` | `v0.32.12` | `859a28382ce6` | Y | Y | Y | Y | Y | `tag+sidecar-self-consistent` | `1.6G` |
| 5 | `ensemble-src-wt-stage-v0.32.13` | `v0.32.13` | `07c766789ee6` | Y | Y | Y | Y | Y | `tag+sidecar-self-consistent` | `1.6G` |
| 6 | `ensemble-src-wt-stage-v0.32.15` | `v0.32.15` | `0f63e145d8d3` | Y | Y | Y | Y | Y | `manifest-match` | `1.6G` |
| 7 | `ensemble-src-wt-stage-v03137` | `v0.31.37` | `f30d0d917e4c` | Y | Y | Y | Y | Y | `tag+sidecar-self-consistent` | `1.5G` |
| 8 | `ensemble-src-wt-stage-v0325` | `v0.32.5` | `9077373194e8` | Y | Y | Y | Y | Y | `tag+sidecar-self-consistent` | `1.6G` |
| 9 | `ensemble-src-wt-stage-v0326` | `v0.32.6` | `d6f00f7364de` | Y | Y | Y | Y | Y | `tag+sidecar-self-consistent` | `1.6G` |
| 10 | `ensemble-src-wt-stage-v0327` | `v0.32.7` | `592a406bf26e` | Y | Y | Y | Y | Y | `tag+sidecar-self-consistent` | `1.6G` |
| 11 | `ensemble-src-wt-stage-v0342-rider` | `v0.31.42` | `ea5325a60ed3` | Y | Y | Y | Y | Y | `tag+sidecar-self-consistent` | `1.5G` |
| 12 | `ensemble-src-wt-stage-v3214` | `v0.32.14` | `ab8ab3f199e0` | Y | Y | Y | Y | Y | `tag+sidecar-self-consistent` | `1.6G` |
| 13 | `ensemble-src-wt-sfw-stage` | `v0.32.2` | `b8189cd790e9` | Y | Y | Y | Y | Y | `tag+sidecar-self-consistent` | `1.6G` |
| 14 | `ensemble-src-wt-sfw-stage2` | `v0.32.4` | `6b79cc900894` | Y | Y | Y | Y | Y | `tag+sidecar-self-consistent` | `1.6G` |
| 15 | `ensemble-src-wt-sfw-gate` | `v0.32.3` | `7f165db8e3b6` | Y | Y | Y | Y | Y | `tag+sidecar-self-consistent` | `1.6G` |

Attribution counts over 15 trees: `manifest-match` = 1, `tag+sidecar-self-consistent` = 14,
`unverifiable` = 0. No tree failed any of (i)–(iv); no tree is `unverifiable`.

The FE sidecar sha is recorded in the receipt per tree (see the existing table
above) and is NOT used to decide attribution — three distinct FE values span the
15 trees and one value (`77586ecd…`) spans two versions.

## 4. Recovery path (root-only)

`/home/nea/.install-snapshots/` is `0700 root:root` (98 dirs, unreadable as `nea`)
and MAY hold the evicted manifests; a root-side read is the only way to upgrade a
`tag+sidecar-self-consistent` attribution to a `manifest-match`. DO NOT attempt
the read.

## Closing

**This document is a CAPTURE ONLY.** It records state; it changes none. No stage tree was
deleted, archived, landed, modified, cleaned, pruned, repaired or locked; no branch or worktree
was created; nothing was committed, pushed or staged. The two dirty trees listed above still hold
their unlanded content exactly as captured — it must be LANDED or ARCHIVED before any removal.

---
Attestation generated 2026-12-04T08:51:29Z · read-only capture · round 1: 12/12 glob-named trees enumerated and measured · round-2 addendum 2026-12-04T12:44Z: class re-enumerated content-defined, 14/14 stage trees enumerated and measured · round-3 addendum 2026-12-04T13:19Z: third glob-external member (sfw-gate) added, 15/15 stage trees enumerated and measured · 0 stage trees mutated
