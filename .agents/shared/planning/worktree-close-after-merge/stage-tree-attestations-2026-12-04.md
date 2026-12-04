# Stage-Tree Attestations — standing release-stage worktrees (2026-12-04)

**What this is.** A READ-ONLY attestation capture of the standing release-stage worktrees on
this host, taken so that build-provenance facts which live **only inside a stage tree** are not
destroyed when the tree is eventually closed.

**The class is CONTENT-DEFINED, not name-defined.** A tree is a member of the class iff it
carries a DETACHED HEAD sitting exactly on a release tag AND both build-provenance sidecars
(`dist/ensemble-prod.build-provenance.json` and
`frontend/dist/frontend/browser/index.html.build-provenance.json`). The basename glob
`ensemble-src-wt-stage-*` is only a NAME filter and neither covers nor equals the class:
rows 1–12 below are the 12 glob-named SUBSET of the class; the glob MISSES **four** genuine class
members (rows 13–16 — `ensemble-src-wt-sfw-stage` / `ensemble-src-wt-sfw-stage2` /
`ensemble-src-wt-sfw-gate` / `ensemble-src-wt-merge-v03168`; the first three were found by the
round-2/round-3 content-defined re-enumeration, the FOURTH was missed by that enumeration as
well and surfaced only in the round-4 full predicate sweep); and it also matches
one NON-member (`ensemble-src-wt-stage-v0.32.16`,
observed 2026-12-04T12:07Z: born 2026-12-04T12:05:51Z, on branch `release/v0.32.16`, HEAD
`8406f49474` not exactly at a tag, no sidecars — an in-flight build, outside the class and
outside this capture).

- **ROUND-4 FOLD-IN (2026-12-04T15:23Z) — ROW 16 IS IN THE MAIN TABLES; THE CLASS IS 16 TREES
  / 25,802,190,848 bytes = 24.03 GiB.** An independent content-defined sweep of every registered
  worktree on this host (predicate: DETACHED HEAD exactly on a release tag AND carrying BOTH
  build-provenance sidecars) returns **16** members, and the 16th — `ensemble-src-wt-merge-v03168`
  (tag `v0.31.68`) — is now **row 16 of every main table below** (attestation table, §3b ladder,
  footprint table), measured with the same method and the same columns as rows 1–15.
  **It was NOT born after the round-1 capture: its directory birth is 2026-11-29T09:23:00Z and
  its BE sidecar `build_at` is 2026-11-29T10:48:06Z — five days BEFORE the round-1 capture
  (2026-12-04T08:44Z).** It was standing and measurable at round-1 time; the glob missed it, and
  so did the round-2/round-3 re-enumeration — the census was incomplete, not merely the glob.
  §3c records the miss and its consequences; the DATA lives in the main tables.
- **The `ensemble-src-wt-stage-v0.32.16` non-member, re-read at 2026-12-04T15:04Z:** its HEAD
  has MOVED to `d9db17884cb52980af2e072eec854b99a12a7d63` (still on branch `release/v0.32.16`,
  i.e. ATTACHED — so it fails the DETACHED predicate), and it now carries the FE sidecar
  (written 2026-12-04 14:05) but STILL has NO BE sidecar
  (`dist/ensemble-prod.build-provenance.json` is absent). It therefore remains OUTSIDE the
  class on two independent counts (attached, and missing one of the two sidecars).
- **Two further trees carry BOTH sidecars and are excluded by the DETACHED predicate alone**
  (measured 2026-12-04T15:04Z): `ensemble-src-wt-tool-usage-digest` (ATTACHED, HEAD at no exact
  tag) and `ensemble-src-wt-v0321-ragprobe` (ATTACHED on a branch whose HEAD is exactly tag
  `v0.32.1`). The class predicate is doing real work: sidecars alone do not make a member.

- **Capture timestamp (UTC):** 2026-12-04T08:44Z → 2026-12-04T08:50Z (2026-12-04).
- **Capture re-verified at:** 2026-12-04T08:51:29Z (tree count + porcelain re-read).
- **Scope of the measurement:** read-only git (`GIT_OPTIONAL_LOCKS=0`), file reads, `sha256sum`, `du -sh`, `stat`.
- **THIS IS A CAPTURE ONLY.** Nothing was deleted, archived, landed, committed, pushed, cleaned,
  pruned, repaired or locked. No branch or worktree was created. No stage tree was modified.
- **Canonical checkout `/home/nea/ensemble-src` was used for READ-ONLY inspection only.**
- **Capture executed from:** `/home/nea/ensemble-src-wt-worktree-close-after-merge` (branch
  `feature/stage-tree-lifecycle`). **The lane HEAD and `origin/latest` are NOT equal — and they
  were not equal at the time the earlier draft of this line asserted they were.** Measured
  2026-12-04T15:23Z (`git ls-remote origin latest`, read-only, re-measured after the
  `origin/latest` move): `origin/latest` = `d9db17884cb52980af2e072eec854b99a12a7d63`; lane HEAD
  = `9580ee7b7c537ef30cc782440ef60a7d8c98c8ed`; `git rev-list --left-right --count
  origin/latest...HEAD` = `23	5` — the lane is **5 commits AHEAD** and **23 commits BEHIND**
  `origin/latest`; the merge-base with `origin/latest` is
  `01d271f818514aa768013a8b38d3802780418b50`. The equality the earlier draft asserted
  (`01d271f81… == origin/latest`) was true AT THE ROUND-1 CAPTURE (2026-12-04T08:44Z) and was
  overtaken by upstream moves during this lane. The value `8406f49474b73a7ae030fd81eb1a0a24aa45e0e4`
  — quoted in an earlier dispatch as the current `origin/latest` — is an ANCESTOR of the current
  `origin/latest` (measured: `git merge-base --is-ancestor 8406f49474 origin/latest` → true;
  `git rev-list --count 8406f49474..origin/latest` = 1, i.e. exactly one commit upstream of it),
  so it is an EARLIER upstream value, not the current one; it is also the HEAD that the
  in-flight non-member tree `ensemble-src-wt-stage-v0.32.16` carried at 12:07Z.
- **Round-2 addendum (2026-12-04T12:44Z, ENSEMBLE-49-B review):** the class was re-enumerated
  CONTENT-DEFINED (detached at a release tag AND carrying both sidecars) instead of by the
  basename glob; the two glob-external members were measured READ-ONLY (`GIT_OPTIONAL_LOCKS=0`,
  `du -sh`, `du -s --block-size=1` one tree per invocation) and appended as rows 13–14; every
  count was restated over 14 trees AT THAT TIME (superseded by round 3: 15 trees / rows 13–15).
  Executed from the same worktree (branch `feature/stage-tree-lifecycle`), still a CAPTURE ONLY.
- **Round-3 addendum (2026-12-04T13:19Z, ENSEMBLE-49-B follow-up):** a THIRD glob-external class
  member, `ensemble-src-wt-sfw-gate` (v0.32.3), was measured READ-ONLY (`GIT_OPTIONAL_LOCKS=0`,
  `du -sh`, `du -s --block-size=1` one tree per invocation) and appended as row 15; every count
  and total was restated over 15 trees (24,188,198,912 bytes = 22.52 GiB) AT THAT TIME —
  superseded by round 4: 16 trees / rows 13–16 (25,802,190,848 bytes = 24.03 GiB). Executed from the
  same worktree (branch `feature/stage-tree-lifecycle`), still a CAPTURE ONLY.

## Why this capture exists

The build-provenance sidecars live ONLY inside each stage tree — the FE sidecar is deliberately
excluded from the release payload. `manifest.source_commit`, `manifest.binary_sha256` and the FE
manifest sha survive in `releases/<v>/`; but `git_dirty`, `build_at`, `build_tool` and
`rollback_safe`'s SOURCE exist NOWHERE ELSE. The same loss was already recorded once for
v0.25.2 (`.agents/tester/PACKS.md:2970`). Removing a stage tree without capturing these destroys
them permanently. Every field below is therefore captured here BEFORE any close/remove decision.

## Stage-tree attestation table (16 rows: 12 glob-named + 4 glob-external class members)

> **ROUND-4 SCOPE NOTE.** This table holds **16 rows**: the 12 glob-named trees, the three
> glob-external members found by the round-2/round-3 content-defined re-enumeration (rows 13–15),
> and the FOURTH glob-external member the census also missed, found by the round-4 full predicate
> sweep (**row 16**, `ensemble-src-wt-merge-v03168`). Every row's HEAD sha, tag, sidecar fields,
> sidecar file hash, re-hashed binary and standalone `du` figure was RE-MEASURED in this round
> and reproduced byte-identically. The content-defined class is **16 trees / 25,802,190,848 bytes
> = 24.03 GiB**.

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
| 16 | `ensemble-src-wt-merge-v03168` | `07a6fa8a811355e26524e1aff3e82e86b6ae37a0` | `v0.31.68` | present | `906e668859d7a707bb1263c713cd15be35ad1cc1dfa347c9f4dcae2d851ad045` | `17756a1f2a13d98a5f26adb485154c0cdadf7c13f39261d78d1a62fd76d85fc1` | false | 2026-11-29T10:48:06Z | pyinstaller:ensemble.spec | present | `f725a8439057ccde7ea0e2dbd2594b8795281d016fc1a306b0e6f58de8d09c4d` | `59b7cc2b0ecee7c4ff3ff41377b0e6450a0635869a2139175512996a30851d7a` | 2026-11-29T10:44:23Z / npm run build:frontend | 4 untracked tester files (none in any commit — see the unlanded-content note) | `1.6G` | 2026-11-29 09:23:00.027274627 +0000 |

> **ROW 16 SURVIVAL ANNOTATION — row 16's tree DID NOT SURVIVE (addendum-time, 2026-12-04T17:30–17:45Z,
> READ-ONLY RE-VERIFICATION).** This annotation is ADDITIVE: the table row above is left EXACTLY as
> captured and is now a **FROZEN CAPTURE-TIME RECORD**.
>
> `ensemble-src-wt-merge-v03168` was **REMOVED** by the external reclaim wave between this capture
> and this addendum. It is no longer on disk (`ls` → `No such file or directory`) and no longer
> registered (`git worktree list --porcelain` on `/home/nea/ensemble-src` returns **46** entries,
> none of them this path). **Every field of row 16 is therefore a historical measurement**: the
> ones that cannot be re-measured are marked NOT RE-MEASURABLE below, and the ones that survive
> are marked MATCH. This is NOT the annotation the dispatch anticipated — the dispatch expected
> this tree to have SURVIVED the removal and to be annotated as the last holder of the v0.31.68
> payload. It did not survive, and that is the finding.
>
> **What DID survive, byte-identical (verified by re-hash):** the four untracked tester files —
> the same four this capture called "the ONLY surviving copies of the v0.31.68 verification
> evidence" — were ARCHIVED by the removal path's ARCHIVE-BEFORE-REMOVE step at
> `/home/nea/reclaim-archive/staleness-reclaim-20261204T145235Z/home-nea-ensemble-src-wt-merge-v03168-20261204T170919Z-58b7db3564ab0c4969bf25e88543b5e43b1be5aaaa0390f8986d5f6da1e20fb7/dirty/`
> and **all four re-hash to the capture-time sha256 exactly**:
>
> | archived path (under the sidecar's `dirty/`) | capture-time sha256 | capture-time bytes | archive re-hash | bytes |
> |---|---|---|---|---|
> | `.agents/tester/LESSONS/2026-11-29-merge-time-static-pin-staleness.md` | `16a26dd4213baeef67322d1da477ddc62affe84b7a18c45e28befc15698d1079` | 2,908 | `16a26dd4213baeef67322d1da477ddc62affe84b7a18c45e28befc15698d1079` | 2,908 |
> | `.agents/tester/LESSONS/2026-11-29-staged-verification-v03168-method-notes.md` | `d5781ec132a3a44d8cae3537e88bb643e573553e1ea88264b3a7f8fa3a3ba723` | 3,455 | `d5781ec132a3a44d8cae3537e88bb643e573553e1ea88264b3a7f8fa3a3ba723` | 3,455 |
> | `.agents/tester/RESULTS/2026-11-29-merge-v03168-full-gate.md` | `b4ca700e41d643242ba7a801032df5c87dfa7b1dff3a1fe4c3ee8f204c06b5ba` | 14,202 | `b4ca700e41d643242ba7a801032df5c87dfa7b1dff3a1fe4c3ee8f204c06b5ba` | 14,202 |
> | `.agents/tester/RESULTS/2026-11-29-staged-verification-v03168.md` | `b12631f2a56fb686fe02ccd66b406223ea1fee8aa4a7d19bf09fbdfc1db2d671` | 14,289 | `b12631f2a56fb686fe02ccd66b406223ea1fee8aa4a7d19bf09fbdfc1db2d671` | 14,289 |
>
> The sidecar's `RECEIPT.md` records `dirty-delta file count 4` and `dirty-delta bytes 34854`;
> 2,908 + 3,455 + 14,202 + 14,289 = **34,854** — the receipt's byte figure and the capture's four
> size figures agree exactly. **The un-committed evidence this capture called "highest-urgency" is
> therefore NOT lost** — it is recoverable from the archive sidecar by the restore commands in that
> `RECEIPT.md`.
>
> **What did NOT survive:** the **v0.31.68 PAYLOAD** — the pyinstaller binary and BOTH
> build-provenance sidecars. The removal path classified `dist/` and `frontend/dist/` as
> `ignored-regenerable` and did **not** carry them (`NOT-CARRIED.txt`, 72 entries, listing
> `ignored-regenerable dist/` and `ignored-regenerable frontend/dist/`). Because
> `releases/v0.31.68` was already evicted, this tree was the ONLY copy of that payload and it is
> **gone**. Measured residue of the archive sidecar: `du -s --block-size=1` = **233,472 B**
> (`du -sh` = `228K`) against the tree's captured **1,613,991,936 B** (`1.6G`) — **0.014 %**; the
> missing 99.986 % is exactly the payload. The BE `artifact_sha256` `17756a1f…` can no longer be
> checked against a re-hash: it survives **only** as the provenance recorded in this document.
>
> **RE-VERIFICATION TABLE — capture-time value vs addendum-time measurement, per field.** The
> capture-time column is reproduced from row 16 and is NOT overwritten; the addendum-time column is
> what could be measured on 2026-12-04 at ~17:30–17:45Z, read-only, `GIT_OPTIONAL_LOCKS=0`.
>
> | Field | Capture-time value (2026-12-04T15:23Z) | Addendum-time measurement (2026-12-04 ~17:30–17:45Z) | Status |
> |---|---|---|---|
> | tree path | `/home/nea/ensemble-src-wt-merge-v03168` | same path | **ABSENT from disk** (`ls`: `No such file or directory`) |
> | registered in `git worktree list --porcelain` | yes | **NO** — 46 entries, none of them this path | **REMOVED** |
> | HEAD sha | `07a6fa8a811355e26524e1aff3e82e86b6ae37a0` | `07a6fa8a811355e26524e1aff3e82e86b6ae37a0` (archive `head.txt` + the removal lane's `sidecars.tsv` `head_sha` column) | **MATCH** |
> | exact tag at HEAD | `v0.31.68` | `refs/tags/v0.31.68` is present in the archive's ORIGINAL ref map (`head.txt`, tag object `90d767d0b8fea600bf331b8087d0d93702c41615`); the peel to `{commit}` is **not re-derivable** (the tree is gone) | **NOT RE-DERIVABLE IN PLACE** (tag object recorded) |
> | `head_matches_tag` | Y | not re-derivable in place | **NOT RE-MEASURABLE** |
> | sidecar `git_head` | `07a6fa8a811355e26524e1aff3e82e86b6ae37a0` | not re-measurable — `dist/` was NOT carried | **NOT RE-MEASURABLE** |
> | sidecar `git_dirty` | `false` | not re-measurable — `dist/` was NOT carried | **NOT RE-MEASURABLE** |
> | BE sidecar `artifact_sha256` | `17756a1f2a13d98a5f26adb485154c0cdadf7c13f39261d78d1a62fd76d85fc1` | not re-measurable — the BE sidecar was NOT carried | **NOT RE-MEASURABLE** |
> | re-hashed `sha256(dist/ensemble-prod)` | `17756a1f2a13d98a5f26adb485154c0cdadf7c13f39261d78d1a62fd76d85fc1` (== BE `artifact_sha256`) | **impossible** — `dist/ensemble-prod` no longer exists | **NOT RE-MEASURABLE** |
> | FE sidecar `artifact_sha256` | `59b7cc2b0ecee7c4ff3ff41377b0e6450a0635869a2139175512996a30851d7a` | not re-measurable — `frontend/dist/` was NOT carried | **NOT RE-MEASURABLE** |
> | `git status --porcelain` | 4 untracked tester files | 4 untracked tester files — now **4 ARCHIVED files**, all four sha256 **MATCH** the capture-time values (table above) | **MATCH** (via the archive) |
> | standalone size (`du -s --block-size=1`, one invocation) | 1,613,991,936 | **not re-measurable** — the tree is gone, so `du` was NOT run on it; the ARCHIVE sidecar measures 233,472 B (`du -sh` → `228K`) | **NOT RE-MEASURABLE** (tree); archive residue measured |
> | `releases/v0.31.68` | ABSENT (evicted) | **still ABSENT** — verified this addendum | **MATCH** |
> | `releases/v0.32.16` | (not in this capture) | **PRESENT** — `manifest.json` `staged_at` `2026-12-04T15:17:04Z`, `source_commit` `d9db17884cb52980af2e072eec854b99a12a7d63` (== the current `origin/latest`, `git ls-remote`); **staged, NOT promoted** (`state.json` `current = v0.32.15`) | see the addendum below |
>
> **HIGHEST-URGENCY CAPTURE-BEFORE-CLOSE: it was not closed first — it was closed LAST.** This
> capture named this tree the highest-urgency candidate precisely because it was simultaneously
> (a) payload-evicted — the sole holder of the v0.31.68 binary and both sidecars, (b) dirty — four
> untracked files in no commit on this host, and (c) the sole holder of the only surviving copy of
> the v0.31.68 verification evidence. The wave removed it anyway (phase `ens-a`, sidecar built
> `20261204T170919Z` — the LAST ensemble tree of the wave, after 35 others). The archive is the
> **mitigation**, not the **prevention**: it saved the un-committed evidence and it did NOT save
> the payload.

### Sidecar presence summary

| Condition | Count | Trees |
|---|---|---|
| BE sidecar present | 16 | ensemble-src-wt-stage-ari-empyrea-v0328, ensemble-src-wt-stage-v0.32.0, ensemble-src-wt-stage-v0.32.11, ensemble-src-wt-stage-v0.32.12, ensemble-src-wt-stage-v0.32.13, ensemble-src-wt-stage-v0.32.15, ensemble-src-wt-stage-v03137, ensemble-src-wt-stage-v0325, ensemble-src-wt-stage-v0326, ensemble-src-wt-stage-v0327, ensemble-src-wt-stage-v0342-rider, ensemble-src-wt-stage-v3214, ensemble-src-wt-sfw-stage, ensemble-src-wt-sfw-stage2, ensemble-src-wt-sfw-gate, ensemble-src-wt-merge-v03168 |
| BE sidecar **missing** | 0 | - |
| FE sidecar present | 16 | ensemble-src-wt-stage-ari-empyrea-v0328, ensemble-src-wt-stage-v0.32.0, ensemble-src-wt-stage-v0.32.11, ensemble-src-wt-stage-v0.32.12, ensemble-src-wt-stage-v0.32.13, ensemble-src-wt-stage-v0.32.15, ensemble-src-wt-stage-v03137, ensemble-src-wt-stage-v0325, ensemble-src-wt-stage-v0326, ensemble-src-wt-stage-v0327, ensemble-src-wt-stage-v0342-rider, ensemble-src-wt-stage-v3214, ensemble-src-wt-sfw-stage, ensemble-src-wt-sfw-stage2, ensemble-src-wt-sfw-gate, ensemble-src-wt-merge-v03168 |
| FE sidecar **missing** | 0 | - |
| Tree with a dirty porcelain | 3 | ensemble-src-wt-stage-v03137, ensemble-src-wt-stage-v0342-rider, ensemble-src-wt-merge-v03168 |

**Round-4 re-measure (2026-12-04T15:23Z).** Every row above was re-read: all **16** class
members carry **BOTH** sidecars — class-wide sidecar presence is 16 present / 0 missing on both
sides. The class has **THREE dirty trees, not two**: `ensemble-src-wt-stage-v03137`,
`ensemble-src-wt-stage-v0342-rider`, and `ensemble-src-wt-merge-v03168` (row 16), which carries
four untracked tester files that exist in NO commit (see §3c and the unlanded-content note).

**A missing sidecar would be a different condition from a mismatching one.** All 16 rows
carry BOTH sidecars — class-wide the count is 16 of 16 — so no tree is in the missing-sidecar condition. The only differing condition present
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

### Per-tree attribution result (three-way, not collapsed) — ATTRIBUTION axis and BUILD-IDENTITY axis

The distinction below is load-bearing for the Close Gate: **"cannot verify" is not "differs".**
A tree whose release manifest was trimmed is neither build-identity-provable NOR provably
mismatched. **Its ATTRIBUTION is not in doubt** — the construction proof (§3b) verifies it;
what is missing is only the MANIFEST-SIDE proof of build-identity, because the manifest was
evicted. That is why this table now records TWO AXES: `attribution` (verified / proved) and
`build-identity` (proven / unproven). A reading that treats "cannot prove build-identity" as
"attribution failed" — which is exactly what the earlier bare label did — is what this
relabelling removes: the runbook's ladder (S2a / S2b / S2c) SUPPORTS construction-proof
attribution, and an evicted manifest is a known provenance state (S2b), not a failure.

| Stage tree | BE `artifact_sha256` | Surviving manifest with that `binary_sha256` | Verdict |
|---|---|---|---|
| `ensemble-src-wt-stage-ari-empyrea-v0328` | `4e036d446d9bb13617a7faf3738225ea0b3cb7844478a4cbf3552a385624336f` | none | **attribution=verified (S2b construction-proof) · build-identity=UNPROVEN** — the release manifest that would prove build-identity was EVICTED (build-identity CANNOT BE PROVED here; *not* a proven mismatch) |
| `ensemble-src-wt-stage-v0.32.0` | `19b145472241fe87a7266a1e6c6db2f3bab20b6df34fdf59ce03b16097847f2c` | none | **attribution=verified (S2b construction-proof) · build-identity=UNPROVEN** — the release manifest that would prove build-identity was EVICTED (build-identity CANNOT BE PROVED here; *not* a proven mismatch) |
| `ensemble-src-wt-stage-v0.32.11` | `e0a28a926331e3a9dcd7bbfa639be1f4aae6f1c8998f993c287131a221523484` | none | **attribution=verified (S2b construction-proof) · build-identity=UNPROVEN** — the release manifest that would prove build-identity was EVICTED (build-identity CANNOT BE PROVED here; *not* a proven mismatch) |
| `ensemble-src-wt-stage-v0.32.12` | `ac59d0047272aedf591fdc88252bcd9d4ac31f78c07662f9dd638874e8a40364` | none | **attribution=verified (S2b construction-proof) · build-identity=UNPROVEN** — the release manifest that would prove build-identity was EVICTED (build-identity CANNOT BE PROVED here; *not* a proven mismatch) |
| `ensemble-src-wt-stage-v0.32.13` | `e1a61de68cad6477742e67451757476f34ff0cbd2103439cf82a71fc0f012763` | none | **attribution=verified (S2b construction-proof) · build-identity=UNPROVEN** — the release manifest that would prove build-identity was EVICTED (build-identity CANNOT BE PROVED here; *not* a proven mismatch) |
| `ensemble-src-wt-stage-v0.32.15` | `61159b99df09d3515357ae45001ede0f32259d13df7dadd6c9693803a936b06f` | **v0.32.15** | **attribution=verified (S2a manifest-match) · build-identity=PROVEN** — name and sha AGREE (corroborated: manifest `source_commit` == sidecar `git_head` == tree HEAD) |
| `ensemble-src-wt-stage-v03137` | `a42185ff38e359aa09b5c00dacf9817c3f02b221f1439cfd551e41049910943c` | none | **attribution=verified (S2b construction-proof) · build-identity=UNPROVEN** — the release manifest that would prove build-identity was EVICTED (build-identity CANNOT BE PROVED here; *not* a proven mismatch) |
| `ensemble-src-wt-stage-v0325` | `e450176f626688ac12a3ec7f2e8ac6368ecb112969cfb5b5849497dbecfd19ad` | none | **attribution=verified (S2b construction-proof) · build-identity=UNPROVEN** — the release manifest that would prove build-identity was EVICTED (build-identity CANNOT BE PROVED here; *not* a proven mismatch) |
| `ensemble-src-wt-stage-v0326` | `57f92d79d634aad6c38969f2f298f82c2cfa8d96bbf7c123df699e15413bb144` | none | **attribution=verified (S2b construction-proof) · build-identity=UNPROVEN** — the release manifest that would prove build-identity was EVICTED (build-identity CANNOT BE PROVED here; *not* a proven mismatch) |
| `ensemble-src-wt-stage-v0327` | `b303656814d93f873337e7eed3b170fe3a0d259de8d09bedc2610fdc364f4c6e` | none | **attribution=verified (S2b construction-proof) · build-identity=UNPROVEN** — the release manifest that would prove build-identity was EVICTED (build-identity CANNOT BE PROVED here; *not* a proven mismatch) |
| `ensemble-src-wt-stage-v0342-rider` | `f3219749240cbe156694dd22d92bd09f1b5cd9c9b255f98b75d6b74607336eb4` | none | **attribution=verified (S2b construction-proof) · build-identity=UNPROVEN** — the release manifest that would prove build-identity was EVICTED (build-identity CANNOT BE PROVED here; *not* a proven mismatch) |
| `ensemble-src-wt-stage-v3214` | `08a334bc1c81e2a6a2f3320575f580bcf0e942f20e817068d994a3ce5d4fcf0f` | none | **attribution=verified (S2b construction-proof) · build-identity=UNPROVEN** — the release manifest that would prove build-identity was EVICTED (build-identity CANNOT BE PROVED here; *not* a proven mismatch) |
| `ensemble-src-wt-sfw-stage` | `58b9ba89d515fe8e88ea2ce20bd2dc1405f1b55dfd0256200a88f0349458878a` | none | **attribution=verified (S2b construction-proof) · build-identity=UNPROVEN** — the release manifest that would prove build-identity was EVICTED (build-identity CANNOT BE PROVED here; *not* a proven mismatch) |
| `ensemble-src-wt-sfw-stage2` | `56395cdbc1c774ad87e6adc58f948f9741ef629e35c48dc2247f11450d2ff18b` | none | **attribution=verified (S2b construction-proof) · build-identity=UNPROVEN** — the release manifest that would prove build-identity was EVICTED (build-identity CANNOT BE PROVED here; *not* a proven mismatch) |
| `ensemble-src-wt-sfw-gate` | `5a9577b87eff7b1c7386b0e79105761a146d674ddc92a339939160bfce730d8c` | none | **attribution=verified (S2b construction-proof) · build-identity=UNPROVEN** — the release manifest that would prove build-identity was EVICTED (build-identity CANNOT BE PROVED here; *not* a proven mismatch) |
| `ensemble-src-wt-merge-v03168` | `17756a1f2a13d98a5f26adb485154c0cdadf7c13f39261d78d1a62fd76d85fc1` | none | **attribution=verified (S2b construction-proof) · build-identity=UNPROVEN** — the release manifest that would prove build-identity was EVICTED (build-identity CANNOT BE PROVED here; *not* a proven mismatch) |

- **attribution=verified (S2a manifest-match — the manifest survives and its `binary_sha256`
  equals the tree's sidecar `artifact_sha256`):** 1 of 16 — `ensemble-src-wt-stage-v0.32.15`.
- **attribution=verified (S2b construction-proof — the manifest was EVICTED, so the
  manifest-side comparison cannot be made; this is a known provenance state, NOT an
  attribution failure):** 15 of 16.
- **build-identity=PROVEN: 1 of 16** (the surviving manifest). **build-identity=UNPROVEN: 15
  of 16** — for those 15, the manifest that would prove build-identity was evicted.
- **PROVABLY MISMATCHED (attributable but sha differs):** **0 of 16** — no tree in this corpus
  can be shown to be a mismatching build, because for 15 of them the comparison cannot be made at all.
- **NAME-vs-SHA DISAGREEMENT: none.** The one attributable tree's name agrees with its sha
  (`stage-v0.32.15` → `v0.32.15`, and `current` → `v0.32.15`).

### Independent corroboration for the 15 manifest-evicted trees (candidate, not proof)

Because 15 trees have no surviving release manifest, their *name claim* cannot be checked against
a release manifest. A second, independent ground truth exists and was measured: every stage tree is
a DETACHED HEAD sitting exactly on a release **git tag**. All 16 tag readings AGREE with the tree
name (the names compress the version: `v03137`→`v0.31.37`, `v0325`→`v0.32.5`, `v3214`→`v0.32.14`,
`v0342-rider`→`v0.31.42`, `v0328`→`v0.32.8`, `merge-v03168`→`v0.31.68`; rows 13–15 carry the
version verbatim):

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
| `ensemble-src-wt-merge-v03168` | v0.31.68 (name compresses the version) | `v0.31.68` | AGREE |

**Caveat, stated plainly:** a tag at HEAD identifies the COMMIT the tree was cut from. It does
**not** prove the binary inside the tree equals the released binary of that version — that proof
needs the release manifest, which is gone for 15 of the 16 trees. So the tag reading is a
*candidate* attribution, sufficient to say "no name-vs-sha disagreement was found", and NOT
sufficient to satisfy a gate rule that demands `artifact_sha256 == manifest.binary_sha256`.

### FE artifact sha is NOT a discriminator — do not use it for attribution

Measured: the FE `artifact_sha256` value repeats across DIFFERENT versions and across DIFFERENT
trees, so FE matching is ambiguous and must not be used as an attribution key:

| FE `artifact_sha256` | Appears in trees | Matches released FE index.html of |
|---|---|---|
| `77586ecd498a22cad57a9f824602e4856fe0fc2ffddfec80595913461a845fa7` | ensemble-src-wt-stage-ari-empyrea-v0328, ensemble-src-wt-stage-v0.32.11, ensemble-src-wt-stage-v0.32.12, ensemble-src-wt-stage-v0.32.13, ensemble-src-wt-stage-v0.32.15, ensemble-src-wt-stage-v3214 | v0.32.10, v0.32.15 |
| `59b7cc2b0ecee7c4ff3ff41377b0e6450a0635869a2139175512996a30851d7a` | ensemble-src-wt-stage-v0.32.0, ensemble-src-wt-stage-v0325, ensemble-src-wt-stage-v0326, ensemble-src-wt-stage-v0327, ensemble-src-wt-sfw-stage, ensemble-src-wt-sfw-stage2, ensemble-src-wt-sfw-gate, ensemble-src-wt-merge-v03168 | v0.31.67 (verifiable match only — rows 13–16's own release manifests are evicted, so their released-FE match is not checkable) |
| `8f13546470d5437481d984295c726dc46b86b05bde14df3a3c2d0defa8d8645d` | ensemble-src-wt-stage-v03137, ensemble-src-wt-stage-v0342-rider | v0.31.44 |

The BE (pyinstaller) `artifact_sha256` is the unique per-build key; the FE `index.html` hash is
byte-identical across releases whose frontend source did not change (e.g. `77586ecd…` is the
released FE index.html of BOTH `v0.32.10` and `v0.32.15`).

**FE spans are capture-time.** The `Appears in trees` lists above name the trees as they stood at
capture, and the table rows are FROZEN CAPTURE-TIME RECORDS. Post-capture spans, DATED (the host
is still being reclaimed — RE-MEASURE before quoting any span): after wave 1 of the
`staleness-reclaim-20261204T145235Z` run (2026-12-04T16:41–17:09Z) the spans over the then-10
surviving trees stood 6 / 4 / 0; after wave 2 of the SAME run (~2026-12-04T19:28Z) removed all
four `59b7cc2b…` holders (`stage-v0325`, `stage-v0326`, `stage-v0327`, `sfw-stage2`), the current
on-disk span over the 6 surviving stage trees is **ONE distinct FE value** (`77586ecd…` → 6
trees), with `59b7cc2b…` → 0 and `8f135464…` → 0 — see the wave-2 section in the addendum below.

## The four glob-external class members (retention-evicted) — rows 13–16

**Rows 13–16 are the four class members the basename glob `ensemble-src-wt-stage-*` never
matched.** Rows 13–15 (`ensemble-src-wt-sfw-stage` v0.32.2, `ensemble-src-wt-sfw-stage2` v0.32.4,
`ensemble-src-wt-sfw-gate` v0.32.3) were found by the round-2/round-3 content-defined
re-enumeration; **row 16 (`ensemble-src-wt-merge-v03168`, v0.31.68) was missed by that
enumeration too** and surfaced only in the round-4 full predicate sweep — the census was
incomplete, not merely the glob (see §3c). Measured READ-ONLY — every measurement below was
taken with `GIT_OPTIONAL_LOCKS=0` (rows 13–14 between session start 2026-12-04T11:59Z and the
first write; row 15 in the round-3 pass at 13:19Z; row 16 re-measured in the round-4 pass at
15:2xZ):

- All four are DETACHED exactly at their release tag; rows 13–15 are CLEAN
  (`git status --porcelain` empty) and **row 16 is NOT clean** — it carries four untracked
  tester files (see the unlanded-content note below).
- All four carry BOTH build-provenance sidecars; all four construction-proof legs (i)–(iv) hold
  (see the §3b table below).
- All four are **retention-evicted**: their release dirs (`v0.32.2`, `v0.32.4`, `v0.32.3`,
  `v0.31.68`) do NOT survive in `/home/nea/agents-ensemble/releases/` (only v0.31.44, v0.31.67,
  v0.32.10, v0.32.15 remain), so `manifest=evicted` for all four and the ladder verdict is
  `tag+sidecar-self-consistent` (all four legs hold, manifest-match impossible).
- **Load-bearing consequence:** because the release payload was retention-evicted, the pyinstaller
  binary (`dist/ensemble-prod`) and BOTH sidecars of v0.32.2 exist ONLY inside
  `ensemble-src-wt-sfw-stage`, the same holds for v0.32.4 only inside
  `ensemble-src-wt-sfw-stage2`, for v0.32.3 only inside `ensemble-src-wt-sfw-gate`, and for
  v0.31.68 only inside `ensemble-src-wt-merge-v03168`. Closing
  any of the four trees with `--force` (or any payload-discarding removal) DESTROYS the only
  surviving copy of that release's payload plus the `git_dirty`, `build_at`, `build_tool`
  provenance facts. Capture-before-close applies to these four trees with the highest urgency —
  for the other 11 manifest-evicted trees at least the class of loss is the same, but here even the
  manifest-side copies are gone. **Within these four, `ensemble-src-wt-merge-v03168` is the
  HIGHEST-URGENCY candidate: it is the only one that is BOTH payload-evicted AND dirty** — it
  holds four tester files that exist in no commit anywhere on this host.
- All four PREDATE the round-1 capture (birth 2026-12-01T19:26:37Z, 2026-12-02T05:35:21Z,
  2026-12-01T21:11:12Z and 2026-11-29T09:23:00Z vs capture 2026-12-04T08:44Z) — they were
  standing and measurable at round-1 time; the glob (and, for row 16, the census too) is why
  they were missed.

## Measured footprint (per-tree standalone `du`)

Method: `du -s --block-size=1 <tree>` run as ONE invocation PER TREE (15 invocations in the
round-3 re-measure, and 15 FURTHER independent invocations in the round-4 re-measure at
2026-12-04T15:2xZ, plus 1 more for row 16 — 16 invocations in the round-4 pass), summed
individually — never a single multi-argument `du`, which inode-dedups
shared pages across arguments and understates the sum; display sizes are plain standalone
`du -sh <tree>`. Total re-measured over all 16 trees 2026-12-04T13:0x–13:19Z and again at
15:2xZ; the rows-1–12
figures were measured 2026-12-04 after the round-1 capture (08:51Z) and reproduced identically in
the round-3 re-measure AND in the round-4 re-measure (every one of the 15 byte figures below
reproduced byte-identically, and row 16's figure is a fresh measurement).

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
| `ensemble-src-wt-merge-v03168` | 1,613,991,936 | 1.6G |
| **Total (16 trees)** | **25,802,190,848** | **24.03 GiB** |

**DERIVATION (F3) — the 16-tree total is the sum of the 16 byte figures printed in the table
above, addend by addend; a reader can re-add them:**

```
rows  1-12 (the glob-named subset)
  1,613,426,688 + 1,612,025,856 + 1,614,409,728 + 1,614,458,880 + 1,614,467,072
+ 1,631,965,184 + 1,578,201,088 + 1,612,451,840 + 1,613,025,280 + 1,624,137,728
+ 1,592,905,728 + 1,614,524,416
= 19,335,999,488 bytes   (x 2^-30 = 18.008052825927734 GiB  ->  18.01 GiB)

rows 13-15 (glob-external, found by the round-2/round-3 re-enumeration)
  1,612,099,584 + 1,612,423,168 + 1,627,676,672
= 4,852,199,424 bytes   (x 2^-30 = 4.518962860107422 GiB  ->  4.52 GiB)

row 16 (glob-external, found only by the round-4 full predicate sweep)
  1,613,991,936 bytes    (x 2^-30 = 1.5031471252441406 GiB  ->  1.50 GiB)

CLASS TOTAL (16 trees)
  19,335,999,488 + 4,852,199,424 + 1,613,991,936
= 25,802,190,848 bytes  (x 2^-30 = 24.030162811279297 GiB  ->  24.03 GiB)
```

Every one of the 16 addends above was MEASURED (per-tree standalone `du -s --block-size=1`, one
invocation per tree, never a multi-argument `du` — the rows-1–15 figures were re-measured in the
round-3 pass and AGAIN in the round-4 pass at 2026-12-04T15:2xZ, reproducing byte-identically;
row 16 was measured in the round-4 pass).

Total precision note: 25,802,190,848 bytes = 24.030162811279297 GiB exact, which prints as
**24.03 GiB** at standard 2-dp rounding. The byte total is the primary, exact figure. (For
reference, the 15-row subtotal that preceded row 16 was 24,188,198,912 bytes =
22.527015686035156 GiB — the "22.52 GiB" headline quoted elsewhere in this lane; standard 2-dp
rounding of that figure prints 22.53.)

**THE EARLIER "14 TREES / ~21 GiB" FIGURE WAS GLOB-BLIND (F5) — AND THE CENSUS WAS INCOMPLETE
TOO.** The 14-tree and ~21 GiB figures that circulated earlier in this lane counted only what
the basename glob `ensemble-src-wt-stage-*` matched, plus whatever the then-current round had
appended. They were **GLOB-DERIVED, not CLASS-DERIVED**, and the glob is a name filter that
demonstrably does not equal the class. Measured on this host: the round-2 "14 trees" set (the 12
glob-named trees plus `ensemble-src-wt-sfw-stage` and `ensemble-src-wt-sfw-stage2`) sums to
**22,560,522,240 bytes = 21.011123657226562 GiB — the "~21 GiB" figure** — while the 12
glob-named trees alone are 19,335,999,488 bytes = 18.008052825927734 GiB, which is exactly the
runbook's earlier "12 glob-matched stage trees held 18.00 GiB" figure, reproduced here to the
byte. The content-defined class measures 16 trees / 25,802,190,848 bytes = 24.03 GiB.

**BOTH ENUMERATIONS WERE INCOMPLETE; ONLY THE PREDICATE IS AUTHORITATIVE.** The glob missed
**FOUR** class members (rows 13–16: `sfw-stage`, `sfw-stage2`, `sfw-gate`, `merge-v03168`).
The round-2/round-3 content-defined re-enumeration found three of them but **missed the fourth**
(`merge-v03168`, v0.31.68) — it was standing and measurable from 2026-11-29 and only surfaced in
the round-4 sweep that applied the predicate to every registered worktree. **A census is a
snapshot of whatever it enumerated; the PREDICATE (DETACHED HEAD exactly on a release tag AND
carrying BOTH build-provenance sidecars) is the class definition.** Any total derived from a
name glob — or from a re-enumeration that did not sweep the whole registry — is a lower bound.

**The 16-member total (25,802,190,848 bytes = 24.03 GiB) is the current one**; the 15-member
subtotal (24,188,198,912 bytes = 22.52 GiB) remains the exact sum of rows 1–15 and is quoted
above only as that subtotal, not as the class total.

## The unlanded-content note (three dirty trees)

**All three trees below hold UNLANDED content that must be LANDED or ARCHIVED before any removal.**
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

### 3. `ensemble-src-wt-merge-v03168` — four untracked tester artifacts (the 16th class member)

Porcelain lines (verbatim, all four):

```
?? .agents/tester/LESSONS/2026-11-29-merge-time-static-pin-staleness.md
?? .agents/tester/LESSONS/2026-11-29-staged-verification-v03168-method-notes.md
?? .agents/tester/RESULTS/2026-11-29-merge-v03168-full-gate.md
?? .agents/tester/RESULTS/2026-11-29-staged-verification-v03168.md
```

Proof that NONE of the four exists in any commit (all read-only, `GIT_OPTIONAL_LOCKS=0`), run
per path:

```
$ git -C <tree> ls-files --error-unmatch -- <path>
error: pathspec '<path>' did not match any file(s) known to git
$ git -C <tree> log --all --oneline -- <path>
(no output  ->  exists in NO commit)
$ git -C <tree> cat-file -e 'HEAD:<path>'
fatal: path '<path>' exists on disk, but not in 'HEAD'
```

On-disk artifacts (size / sha256 / mtime / first line):

| Path | bytes | sha256 | mtime (UTC) | first line |
|---|---|---|---|---|
| `.agents/tester/LESSONS/2026-11-29-merge-time-static-pin-staleness.md` | 2,908 | `16a26dd4213baeef67322d1da477ddc62affe84b7a18c45e28befc15698d1079` | 2026-11-29 10:23:09 | `# Lesson — merge-time staleness of lane-local static pins (gate @ merge-v03168, 2026-11-29)` |
| `.agents/tester/LESSONS/2026-11-29-staged-verification-v03168-method-notes.md` | 3,455 | `d5781ec132a3a44d8cae3537e88bb643e573553e1ea88264b3a7f8fa3a3ba723` | 2026-11-29 11:22:34 | `# Staged verification method notes — v0.31.68 (2026-11-29)` |
| `.agents/tester/RESULTS/2026-11-29-merge-v03168-full-gate.md` | 14,202 | `b4ca700e41d643242ba7a801032df5c87dfa7b1dff3a1fe4c3ee8f204c06b5ba` | 2026-11-29 10:23:09 | `# Test Report: FULL GATE at the merged tip — merge-v03168 (liveness instrument truth ⊕ never-dispatched husk recovery)` |
| `.agents/tester/RESULTS/2026-11-29-staged-verification-v03168.md` | 14,289 | `b12631f2a56fb686fe02ccd66b406223ea1fee8aa4a7d19bf09fbdfc1db2d671` | 2026-11-29 11:22:34 | `# Staged Verification v0.31.68 — S1–S5 (2026-11-29)` |

These four files are the ONLY surviving copies of the v0.31.68 verification evidence — they are
in no commit on this host — and they sit in a tree whose release payload (the v0.31.68 binary
and both sidecars) is retention-evicted, so the tree holds the ONLY copy of that release's
payload as well. `--force` would destroy both.

> **HIGHEST-URGENCY CAPTURE-BEFORE-CLOSE CANDIDATE IN THE CORPUS.** Of the three dirty class
> trees, `ensemble-src-wt-merge-v03168` is the only one that is **simultaneously**
> (a) payload-evicted — it is the sole holder of the v0.31.68 binary and both sidecars,
> (b) dirty — four untracked files, none of which exists in any commit on this host, and
> (c) the sole holder of the only surviving copy of the v0.31.68 verification evidence.
> The other two dirty trees (`ensemble-src-wt-stage-v03137`, `ensemble-src-wt-stage-v0342-rider`)
> hold unlanded content but their release manifests' siblings are less unique. **Whatever close
> ordering is chosen, this tree must be captured first.**

## 3b. S2b construction-proof ladder (the attribution leg of S2)

Read-only application of the ladder written into
`docs/runbooks/stage-tree-lifecycle.md` §S2 (round 2 of ENSEMBLE-49-B). For every
standing stage tree the four construction-proof conditions were actually
checked, not inferred. All 16 rows passed (i)–(iv) at capture (2026-12-04T15:23Z. Survival since,
DATED: after wave 1 of the `staleness-reclaim-20261204T145235Z` reclaim run (2026-12-04T16:41–
17:09Z) the class stood at 10 surviving trees / 6 removed; after wave 2 of the SAME run
(~2026-12-04T19:28Z) it stands at **6 stage trees + the canonical checkout = 7** — and the host
is STILL being reclaimed, so RE-MEASURE the population before any count is quoted — see the
addendum below); only the `v0.32.15` tree
also satisfies S2a (its release manifest survives), so it is `manifest-match`;
the other 15 are `tag+sidecar-self-consistent` with an evicted manifest.
Rows 13–15 (`ensemble-src-wt-sfw-stage`, `ensemble-src-wt-sfw-stage2`,
`ensemble-src-wt-sfw-gate`) were added in the round-2/round-3 review addenda
after the class was re-enumerated CONTENT-DEFINED: the basename glob
`ensemble-src-wt-stage-*` misses them, and their release payloads are
retention-evicted (see the dedicated section above). Row 16
(`ensemble-src-wt-merge-v03168`, v0.31.68) was added in the round-4 fold-in
after the full predicate sweep found it — it is glob-external AND was missed by
the earlier census, so both enumerations were incomplete (see §3c and the F5 note).
`Size` is standalone `du -sh` (one tree per invocation).

**OWNERSHIP IS A SEPARATE LEG OF S2, AND NO TREE IN THIS CORPUS SATISFIES IT
TODAY.** The runbook (§S2) splits the gate in two: *"S2 has two halves —
OWNERSHIP (may this lane close the tree?) and ATTRIBUTION (which release is it?).
BOTH must hold."* **The ladder below is the ATTRIBUTION half only: it attests
ATTRIBUTION and it does NOT attest ownership.** Measured on this host at
2026-12-04T15:23Z (`shared_meta_kv` read — partition-scoped, read-only, no
writes): the live `wt.claim.*` census holds exactly ONE row,
`wt.claim.worktree-close-after-merge`; that row names THIS lane's own worktree
(`/home/nea/ensemble-src-wt-worktree-close-after-merge`), it names NONE of the 16
stage trees, and it carries NEITHER of the two fields the claim-row
ownership-transfer leg (S2-O2) reads. **The M1-mandated canonical field names are
`release_version` and `stage_tag`** — the runbook now requires the claim row to
carry the WRITTEN FIELDS `release_version=<v>` and `stage_tag=<tag>` (in addition
to `path`, `slug`, `branch`, `state`), and S2-O2 reads exactly those two fields
(`docs/runbooks/stage-tree-lifecycle.md:156-157`, 2026-12-04T15:2xZ). **The live
row carries NEITHER `release_version` NOR `stage_tag`** — its key set is `base,
path, slug, venv, agent, state, branch, purpose, task_id, base_sha, head_sha,
upstream, fence_env, created_at, feature_tip, base_subject, heartbeat_at,
previous_lane, worktree_reused, registry_count_after, registry_count_before,
origin_latest_observed` — there is no release field and no tag field at all, and
its `purpose` is free text (the runbook is explicit that *"a version mentioned in
`purpose` is NOT ownership evidence; equality is by field"*).
**So none of the 16 satisfies the ownership leg today** — for the 16 stage trees
there is NO `wt.claim.*` row naming them at all (`reason=no-claim-row`), and the
single live row that does exist would fail the other way (`reason=claim-row-lacks-release`);
the S2-O1 creation-receipt leg is a release-lane artefact this capture does not
hold and does not assert.
(NAME-STATUS NOTE, measured 2026-12-04T15:2xZ: `release_version` and `stage_tag` are now
present in this repo — `stage_tag` appears in exactly 4 tracked files (the runbook,
`agents/giter/workflow.md`, `agents/sonic-developer/workflow.md`, and this document) and
`release_version` appears in those plus a pre-existing, unrelated wedge-capture field of the
same name (`daemon/repositories/wedge_captures/models.py:108`, "the daemon's release version").
**The field NAMES are settled; the field CONTRACT is not yet satisfiable, because no live row
carries either field.**)

**Leg (iv) is now ATTESTED, not asserted.** The two new columns carry the raw
values the leg compares: `git_head` is the sidecar's OWN recorded `git_head`, and
`sha256(<tree>/dist/ensemble-prod)` is a hash I computed by re-hashing the binary
on disk inside each tree (read-only `sha256sum`, one invocation per tree,
2026-12-04T15:0x–15:2xZ). For all 16 rows the re-hash EQUALS the sidecar's
`artifact_sha256` recorded in the main attestation table above — the comparison was
executed row by row, not inferred from the sidecar.

| # | Stage tree | tag | tag_commit (short) | head_matches_tag | (i) HEAD==tag^{commit} | (ii) sidecar git_head==tag_commit | (iii) sidecar git_dirty==false | (iv) sidecar artifact_sha256==sha256(dist/ensemble-prod) | git_head (sidecar-recorded) | sha256(<tree>/dist/ensemble-prod) (re-hashed 2026-12-04T15:0x–15:2xZ) | attribution (S2) | build-identity | Size (standalone) |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | `ensemble-src-wt-stage-ari-empyrea-v0328` | `v0.32.8` | `14d07f8e9676` | Y | Y | Y | Y | Y | `14d07f8e9676e8d796a988c9b647d4bd72689291` | `4e036d446d9bb13617a7faf3738225ea0b3cb7844478a4cbf3552a385624336f` | `attribution=tag+sidecar-self-consistent` (S2b, manifest=evicted) | `build-identity=UNPROVEN` | `1.6G` |
| 2 | `ensemble-src-wt-stage-v0.32.0` | `v0.32.0` | `c731696f21af` | Y | Y | Y | Y | Y | `c731696f21af1dee46367b86d9293f7c89bcc780` | `19b145472241fe87a7266a1e6c6db2f3bab20b6df34fdf59ce03b16097847f2c` | `attribution=tag+sidecar-self-consistent` (S2b, manifest=evicted) | `build-identity=UNPROVEN` | `1.6G` |
| 3 | `ensemble-src-wt-stage-v0.32.11` | `v0.32.11` | `ce13f29bbe26` | Y | Y | Y | Y | Y | `ce13f29bbe2681574ad3540cfb0e6a35a8655716` | `e0a28a926331e3a9dcd7bbfa639be1f4aae6f1c8998f993c287131a221523484` | `attribution=tag+sidecar-self-consistent` (S2b, manifest=evicted) | `build-identity=UNPROVEN` | `1.6G` |
| 4 | `ensemble-src-wt-stage-v0.32.12` | `v0.32.12` | `859a28382ce6` | Y | Y | Y | Y | Y | `859a28382ce6679481207e7279740125e447f73a` | `ac59d0047272aedf591fdc88252bcd9d4ac31f78c07662f9dd638874e8a40364` | `attribution=tag+sidecar-self-consistent` (S2b, manifest=evicted) | `build-identity=UNPROVEN` | `1.6G` |
| 5 | `ensemble-src-wt-stage-v0.32.13` | `v0.32.13` | `07c766789ee6` | Y | Y | Y | Y | Y | `07c766789ee61403e4ed2b84ee56c0cff953f216` | `e1a61de68cad6477742e67451757476f34ff0cbd2103439cf82a71fc0f012763` | `attribution=tag+sidecar-self-consistent` (S2b, manifest=evicted) | `build-identity=UNPROVEN` | `1.6G` |
| 6 | `ensemble-src-wt-stage-v0.32.15` | `v0.32.15` | `0f63e145d8d3` | Y | Y | Y | Y | Y | `0f63e145d8d363754cc1e78285a0839917130a23` | `61159b99df09d3515357ae45001ede0f32259d13df7dadd6c9693803a936b06f` | `attribution=manifest-match` (S2a, manifest survives) | `build-identity=PROVEN` | `1.6G` |
| 7 | `ensemble-src-wt-stage-v03137` | `v0.31.37` | `f30d0d917e4c` | Y | Y | Y | Y | Y | `f30d0d917e4cec57ec5476b88f260ca0ea8761aa` | `a42185ff38e359aa09b5c00dacf9817c3f02b221f1439cfd551e41049910943c` | `attribution=tag+sidecar-self-consistent` (S2b, manifest=evicted) | `build-identity=UNPROVEN` | `1.5G` |
| 8 | `ensemble-src-wt-stage-v0325` | `v0.32.5` | `9077373194e8` | Y | Y | Y | Y | Y | `9077373194e86cce17437106dd913601bb71bde8` | `e450176f626688ac12a3ec7f2e8ac6368ecb112969cfb5b5849497dbecfd19ad` | `attribution=tag+sidecar-self-consistent` (S2b, manifest=evicted) | `build-identity=UNPROVEN` | `1.6G` |
| 9 | `ensemble-src-wt-stage-v0326` | `v0.32.6` | `d6f00f7364de` | Y | Y | Y | Y | Y | `d6f00f7364de5bf422635502fc5cba7ebdb28af7` | `57f92d79d634aad6c38969f2f298f82c2cfa8d96bbf7c123df699e15413bb144` | `attribution=tag+sidecar-self-consistent` (S2b, manifest=evicted) | `build-identity=UNPROVEN` | `1.6G` |
| 10 | `ensemble-src-wt-stage-v0327` | `v0.32.7` | `592a406bf26e` | Y | Y | Y | Y | Y | `592a406bf26e187b308e3608fc8bbeba85cd9117` | `b303656814d93f873337e7eed3b170fe3a0d259de8d09bedc2610fdc364f4c6e` | `attribution=tag+sidecar-self-consistent` (S2b, manifest=evicted) | `build-identity=UNPROVEN` | `1.6G` |
| 11 | `ensemble-src-wt-stage-v0342-rider` | `v0.31.42` | `ea5325a60ed3` | Y | Y | Y | Y | Y | `ea5325a60ed3c7c04b32a3eeeaa5dea83565bf26` | `f3219749240cbe156694dd22d92bd09f1b5cd9c9b255f98b75d6b74607336eb4` | `attribution=tag+sidecar-self-consistent` (S2b, manifest=evicted) | `build-identity=UNPROVEN` | `1.5G` |
| 12 | `ensemble-src-wt-stage-v3214` | `v0.32.14` | `ab8ab3f199e0` | Y | Y | Y | Y | Y | `ab8ab3f199e06152c4a7fd0e39be3d0196090f11` | `08a334bc1c81e2a6a2f3320575f580bcf0e942f20e817068d994a3ce5d4fcf0f` | `attribution=tag+sidecar-self-consistent` (S2b, manifest=evicted) | `build-identity=UNPROVEN` | `1.6G` |
| 13 | `ensemble-src-wt-sfw-stage` | `v0.32.2` | `b8189cd790e9` | Y | Y | Y | Y | Y | `b8189cd790e91aa69022a4557effb4ac23c583b9` | `58b9ba89d515fe8e88ea2ce20bd2dc1405f1b55dfd0256200a88f0349458878a` | `attribution=tag+sidecar-self-consistent` (S2b, manifest=evicted) | `build-identity=UNPROVEN` | `1.6G` |
| 14 | `ensemble-src-wt-sfw-stage2` | `v0.32.4` | `6b79cc900894` | Y | Y | Y | Y | Y | `6b79cc9008947acd3bae85838c81ed70082e6241` | `56395cdbc1c774ad87e6adc58f948f9741ef629e35c48dc2247f11450d2ff18b` | `attribution=tag+sidecar-self-consistent` (S2b, manifest=evicted) | `build-identity=UNPROVEN` | `1.6G` |
| 15 | `ensemble-src-wt-sfw-gate` | `v0.32.3` | `7f165db8e3b6` | Y | Y | Y | Y | Y | `7f165db8e3b6c2900b6477970cdfe9b5f86bbe44` | `5a9577b87eff7b1c7386b0e79105761a146d674ddc92a339939160bfce730d8c` | `attribution=tag+sidecar-self-consistent` (S2b, manifest=evicted) | `build-identity=UNPROVEN` | `1.6G` |
| 16 | `ensemble-src-wt-merge-v03168` | `v0.31.68` | `07a6fa8a8113` | Y | Y | Y | Y | Y | `07a6fa8a811355e26524e1aff3e82e86b6ae37a0` | `17756a1f2a13d98a5f26adb485154c0cdadf7c13f39261d78d1a62fd76d85fc1` | `attribution=tag+sidecar-self-consistent` (S2b, manifest=evicted) | `build-identity=UNPROVEN` | `1.6G` |

Attribution counts over the 16 rows (capture-time, 2026-12-04T15:23Z. Survival since, DATED:
wave 1 (16:41–17:09Z) → 10 surviving / 6 removed; wave 2 of the same run (~19:28Z) → 6 stage
trees + the canonical checkout = 7, host still being reclaimed — RE-MEASURE before quoting; see
the addendum below): `attribution=manifest-match` (S2a) = 1,
`attribution=tag+sidecar-self-consistent` (S2b) = 15, `refused-unproven` (S2c) = 0.
No tree failed any of (i)–(iv) at capture; no tree is refused-unproven.

Build-identity counts over the same 16 rows (capture-time, as above) — the SEPARATE axis the runbook's own
S2b caveat names (*"S2b proves COMMIT-CONSISTENCY, NOT BUILD-IDENTITY"*, and the
manifest's `binary_sha256` is the only build-identity check in the ladder):
`build-identity=PROVEN` = 1 (`v0.32.15`, whose surviving manifest `binary_sha256`
equals its sidecar `artifact_sha256`), `build-identity=UNPROVEN` = 15 (for those 15
the manifest that would prove build-identity was EVICTED by the retention sweep).
`PROVABLY MISMATCHED` = 0.

The FE sidecar sha is recorded in the receipt per tree (see the existing table
above) and is NOT used to decide attribution — at capture, three distinct FE values spanned the
16 trees and one value (`77586ecd…`) spanned two versions (post-capture: after wave 1
(16:41–17:09Z) they spanned the then-10 surviving trees as 6 / 4 / 0; after wave 2 (~19:28Z) the
same three values span the 6 surviving stage trees as 6 / 0 / 0 — see the FE-table note above
and the addendum below).

## 3c. The census miss: `ensemble-src-wt-merge-v03168` (v0.31.68) — now row 16

**THE GLOB AND THE CENSUS WERE BOTH INCOMPLETE.** An independent content-defined sweep at
2026-12-04T15:04–15:23Z — predicate: DETACHED HEAD exactly on a release tag AND carrying BOTH
build-provenance sidecars, applied to every registered worktree on this host — returns **16**
members. The 16th is `ensemble-src-wt-merge-v03168`, tag `v0.31.68`. **It was standing and
measurable at round-1 time:** directory birth `2026-11-29 09:23:00.027274627 +0000`, BE sidecar
`build_at` `2026-11-29T10:48:06Z`, FE sidecar `build_at` `2026-11-29T10:44:23Z` — five days
BEFORE the round-1 capture (2026-12-04T08:44Z). The basename glob `ensemble-src-wt-stage-*`
never matched it (its name carries no `stage` token), **and the round-2/round-3 content-defined
re-enumeration missed it too** — it found rows 13–15 but not this one, so the census was
incomplete, not merely the glob. **Only the PREDICATE is authoritative; a census (a glob or a
re-enumeration) is a lower bound.**

**Its data now lives in the MAIN TABLES — row 16 of the attestation table, the §3b ladder table
and the footprint table.** This section keeps the miss narrative and its consequences, and is
deliberately NOT a second copy of the measurements (one source of truth per figure). The
measured values, all reproduced in row 16 of each main table:

- HEAD `07a6fa8a811355e26524e1aff3e82e86b6ae37a0` == `v0.31.68^{commit}`; DETACHED; sidecar
  `git_head` == the same commit; sidecar `git_dirty=false`; BE sidecar
  `artifact_sha256` = `17756a1f2a13d98a5f26adb485154c0cdadf7c13f39261d78d1a62fd76d85fc1` ==
  the re-hash of `dist/ensemble-prod` (measured: **84,274,688 bytes**, `sha256sum`).
- FE sidecar `artifact_sha256` = `59b7cc2b0ecee7c4ff3ff41377b0e6450a0635869a2139175512996a30851d7a`
  == the re-hash of `frontend/dist/frontend/browser/index.html` (the same FE value as seven
  other trees — FE is still not a discriminator).
- `du -s --block-size=1` = **1,613,991,936** bytes (standalone `du`, one invocation, one tree);
  `du -sh` = `1.6G`.
- `git status --porcelain` = 4 untracked tester files (listed in the unlanded-content note).

**Ladder legs for this member (the same four legs as §3b, re-measured):** (i) HEAD ==
`v0.31.68^{commit}` — **Y**; (ii) sidecar `git_head` == that commit — **Y**; (iii) sidecar
`git_dirty` == false — **Y**; (iv) sidecar `artifact_sha256` == re-hash of `dist/ensemble-prod` —
**Y** (both values are printed in row 16 of the §3b ladder and are byte-identical). Attribution
verdict: `attribution=tag+sidecar-self-consistent` (S2b); **build-identity=UNPROVEN** — the
release dir `v0.31.68` does NOT survive in `/home/nea/agents-ensemble/releases/` (only v0.31.44,
v0.31.67, v0.32.10, v0.32.15 remain), so the manifest that would prove build-identity was
evicted, and this tree's `artifact_sha256` (`17756a1f…`) matches NONE of those four manifests'
`binary_sha256` values.

**Class-wide totals:** 16 trees / **25,802,190,848 bytes = 24.030162811279297 GiB** (24.03 GiB
at standard 2-dp rounding) — the derivation is printed in the footprint section above.

**Consequence for the Close Gate (the same class of loss as rows 13–15, and the WORST of the
four):** the v0.31.68 release payload — the pyinstaller binary and BOTH sidecars — exists ONLY
inside this tree (measured: `/home/nea/agents-ensemble/releases/v0.31.68` does not exist), AND
the four untracked tester files listed in the unlanded-content note exist in NO commit anywhere
on this host. Closing this tree with `--force` destroys both. **This is the highest-urgency
capture-before-close candidate in the corpus: it is the only tree that is simultaneously
payload-evicted, dirty, and the sole holder of un-committed evidence.**

**Ownership:** like the other 15 stage trees, this tree carries NO `wt.claim.*` row naming it
(the live census holds exactly one row, for this lane's own worktree, and that row carries
neither `release_version` nor `stage_tag`), so the ownership leg of S2 is not satisfied by it
either — `reason=no-claim-row`.

## 4. Recovery path (root-only)

`/home/nea/.install-snapshots/` is `0700 root:root` (98 dirs, unreadable as `nea`)
and MAY hold the evicted manifests; a root-side read is the only way to upgrade a
`tag+sidecar-self-consistent` attribution to a `manifest-match`. DO NOT attempt
the read.

## Closing

**This document is a CAPTURE ONLY.** It records state; it changes none. No stage tree was
deleted, archived, landed, modified, cleaned, pruned, repaired or locked; no branch or worktree
was created; nothing was committed, pushed or staged.

**POST-CAPTURE UPDATE (2026-12-04T16:41–17:09Z external reclaim wave — see the addendum below):**
the three dirty trees listed above **no longer hold their unlanded content — it was ARCHIVED, not
landed and not lost.** The wave's ARCHIVE-BEFORE-REMOVE step carried every flagged file
byte-identical into `/home/nea/reclaim-archive/staleness-reclaim-20261204T145235Z/` (the four
`merge-v03168` tester files, the `v03137` results file and the `v0342-rider` `## 6.` block each
re-hash exactly to their capture-time sha256 values recorded in this document), recoverable via
the restore commands in each sidecar's `RECEIPT.md`. What did **not** survive is the **payload** —
`dist/` and `frontend/dist/` were classified `ignored-regenerable` and NOT carried by the wave.

---
Attestation generated 2026-12-04T08:51:29Z · read-only capture · round 1: 12/12 glob-named trees enumerated and measured · round-2 addendum 2026-12-04T12:44Z: class re-enumerated content-defined, 14/14 stage trees enumerated and measured · round-3 addendum 2026-12-04T13:19Z: third glob-external member (sfw-gate) added, 15/15 stage trees enumerated and measured · round-4 fold-in 2026-12-04T15:23Z (ENSEMBLE-49-B review round 2): all 16 class rows RE-MEASURED and reproduced byte-identically (HEADs, tags, sidecar fields, re-hashed `dist/ensemble-prod` binaries, per-tree standalone `du`, FE sidecar presence); the 16th class member `ensemble-src-wt-merge-v03168` (v0.31.68) FOLDED IN as row 16 of the attestation table, the §3b ladder and the footprint table — the glob AND the round-2/3 census were both incomplete, only the predicate is authoritative; §3b retitled and split onto the ATTRIBUTION axis with the OWNERSHIP leg stated as separately unsatisfied and the field names corrected to the M1-mandated `release_version` / `stage_tag`; leg (iv) attested by comparison (2 new columns); the lane-HEAD / `origin/latest` relationship corrected and re-measured (`origin/latest` = `d9db17884`); the totals derivation and the glob-blind note added and extended — class = 16 trees / 25,802,190,848 bytes = 24.03 GiB · 0 stage trees mutated

---

## Addendum 2026-12-04 (post-capture) — external removal of 6 class members

> **PREMISE CORRECTION — READ THIS FIRST.** The dispatch that commissioned this addendum named
> **5** removed class members, a census move of **16 → 11**, **34 of 111** registered worktrees
> removed, a window of "~13:20Z → ~17:08Z", `releases/v0.32.16` as "a promote COMPLETED", and
> said the trees' untracked content "died with" them. Measured on the live host at
> 2026-12-04T17:30–17:45Z (read-only, `GIT_OPTIONAL_LOCKS=0`) and cross-checked against the
> removal lane's own receipts, **four of those premises are wrong**:
>
> | dispatch premise | MEASURED (2026-12-04, ~17:30–17:45Z) | how it was measured |
> |---|---|---|
> | 5 removed class members | **SIX** — the 5 named **plus `ensemble-src-wt-merge-v03168` (row 16)**, which did NOT survive | `ls` + `git worktree list --porcelain` on `/home/nea/ensemble-src` |
> | census 16 → 11 | the capture table's **16 rows fall to 10**; an independent content-defined sweep of the host NOW returns **11** — the 10 survivors **PLUS the canonical checkout** `/home/nea/ensemble-src` (detached at tag `v0.30.9`, both build-provenance sidecars present), which was never a row of this table | re-ran the class predicate (detached HEAD on an exact release tag AND both sidecars) over every tree on the host |
> | 34 of 111 registered worktrees removed | **66 of 111** removed (111 → 45 ensemble-repo worktrees). **`111` is confirmed; `34` is not** | 66 archive sidecars under `/home/nea/reclaim-archive/staleness-reclaim-20261204T145235Z/` + 45 live trees = 111; the removal lane's own `registry-before/after` diffs agree |
> | removal window ~13:20Z → ~17:08Z | **~16:41Z → ~17:09Z** | the wave's own `measured_at_start.txt` = `2026-12-04T15:29:57Z`; its earliest sidecar is `20261204T164107Z`; its last is `20261204T170919Z` |
> | `releases/v0.32.16` = "a promote COMPLETED" | **STAGED, NOT PROMOTED** | `/home/nea/agents-ensemble/releases/state.json` → `current = v0.32.15`, `previous = v0.32.10`, `in_flight = None`, `pending_op = None`; `releases/current` → `v0.32.15` |
> | the untracked content "died with" the trees | **the untracked content did NOT die — it was ARCHIVED byte-identical**; what died is the **PAYLOAD** | re-hash of the archived `dirty/` trees against this document's capture-time sha256 values (all MATCH) |

> **The section title is kept VERBATIM as dispatched** so the cross-reference resolves; every
> number in the body below is the MEASURED one. Nothing in the main body above is edited by this
> addendum.
>
> **45 vs 46 — the live-tree registry figure, reconciled (measured 2026-12-04T17:37Z):**
> `git worktree list --porcelain` on `/home/nea/ensemble-src` returns **46** entries — i.e.
> **46 live trees including the main checkout** — and that is the same post-wave-1 registry state
> the row above states as "111 → 45 ensemble-repo worktrees": 45 registered non-main worktrees
> plus the main checkout itself (always the first `git worktree list` entry) = 46. The two
> figures are one measurement read two ways, not a discrepancy. (Registered count has since moved
> again — **44** after wave 2 of the same run, ~19:28Z; see the wave-2 section below.)

### The window, and who removed what

Between **~16:41Z and ~17:09Z on 2026-12-04**, an actor **outside this lane** — the
`staleness-reclaim-20261204T145235Z` reclaim wave — removed **66 of the 111 registered
ensemble-repo worktrees** on this host. The wave's receipts are on disk and are the authority for
every number in this section:

| receipt | path |
|---|---|
| wave archive (sidecars + restore commands) | `/home/nea/reclaim-archive/staleness-reclaim-20261204T145235Z/` |
| wave evidence (gates, manifests, registry diffs, proofs) | `/home/nea/ensemble-src/.agents/maintenancer/RESULTS/evidence/staleness-reclaim-20261204T145235Z/` |
| phase `ens-b` (35 ensemble trees, 16:41–16:43Z) | `…/phase2-ens-b/` (`result-block.md`, `gates.tsv`, `sidecars.tsv`, `removal-log.txt`) |
| phase `ens-a` (31 ensemble trees, 17:09Z) | `…/phase2-ens-a/` (`result-block.md`, `gates.tsv`, `sidecars.tsv`, `removal-log.txt`) |
| phase `code-tmp` (27 trees, non-ensemble repos) | `…/phase2-code-tmp/` |

The removal **mechanic** was `G9a git worktree remove --force` on registered worktrees, preceded by
a sidecar (a "RECEIPT" naming where every datum lives) and by the ARCHIVE-BEFORE-REMOVE step the
`worktree-reclaim` skill requires. `releases/v0.32.16` was **staged** at `2026-12-04T15:17:04Z`
(`manifest.json` `source_commit` `d9db17884cb52980af2e072eec854b99a12a7d63`, which is the current
`origin/latest` per `git ls-remote`), i.e. **before** the removals began — the removals FOLLOWED
the cut, but the cut was a stage, not a promote (live is still `v0.32.15`).

### The SIX removed class members, and what actually died with each

The capture table above lists **16** class rows. **SIX** of them are gone from the host; **TEN**
survive. The SIX, with the wave's own receipt for each:

| # | removed class member | tag | capture-time `du` (bytes) | wave phase / sidecar stamp | archive sidecar `du` (bytes) | what DIED | what SURVIVED |
|---|---|---|---|---|---|---|---|
| 2 | `ensemble-src-wt-stage-v0.32.0` | `v0.32.0` | 1,612,025,856 | `ens-b` / `20261204T164329Z` | 299,008 | **v0.32.0's ONLY payload copy** — the pyinstaller binary and BOTH build-provenance sidecars (`releases/v0.32.0` is ABSENT) | nothing to save: the tree was clean (0 dirty files) |
| 7 | `ensemble-src-wt-stage-v03137` | `v0.31.37` | 1,578,201,088 | `ens-b` / `20261204T164331Z` | 323,584 | the tree's **payload** | **the untracked results file, byte-identical**: `.agents/tester/RESULTS/sonic-two-defect-lanes-20261122-results.md`, `sha256 9c85a278a0011df41f1fdc8a3d76fd5cb5f9d7d3744f4fafc8ac8d19c1df0193` — the exact value this capture recorded at 2026-11-23 01:25 UTC, and it exists in NO commit anywhere on this host |
| 11 | `ensemble-src-wt-stage-v0342-rider` | `v0.31.42` | 1,592,905,728 | `ens-b` / `20261204T164332Z` | 331,776 | the tree's **payload** | **the uncommitted `## 6.` block, byte-identical**: `.agents/shared/planning/agentic-bridge-repin/decisions.md`, `sha256 e8c11d10a9d59686e4bb9964b373a68372f8f602339af203d861b456e781222e`. The archived copy still carries `## 6. Post-incident resolution (2026-11-23)` and the line `**v0.31.40 (agentic-bridge) stays staged-unpromoted and MUST NOT be …**` |
| 13 | `ensemble-src-wt-sfw-stage` | `v0.32.2` | 1,612,099,584 | `ens-b` / `20261204T164322Z` | 299,008 | **v0.32.2's ONLY payload copy** (`releases/v0.32.2` is ABSENT) | nothing to save: the tree was clean (0 dirty files) |
| 15 | `ensemble-src-wt-sfw-gate` | `v0.32.3` | 1,627,676,672 | `ens-b` / `20261204T164317Z` | 303,104 | **v0.32.3's ONLY payload copy** (`releases/v0.32.3` is ABSENT) | nothing to save: the tree was clean (0 dirty files) |
| 16 | `ensemble-src-wt-merge-v03168` | `v0.31.68` | 1,613,991,936 | `ens-a` / `20261204T170919Z` | 233,472 | **v0.31.68's ONLY payload copy** (`releases/v0.31.68` is ABSENT) | **all FOUR untracked tester files, byte-identical** (sha256 table above) — the only surviving copies of the v0.31.68 verification evidence |

**The TEN wave-1-surviving class rows** (the capture table's 16 minus these 6; DATED
2026-12-04T17:09Z — **wave 2 below removed FIVE of these ten at ~19:28Z**): `stage-ari-empyrea-v0328`
(v0.32.8), `stage-v0.32.11`, `stage-v0.32.12`, `stage-v0.32.13`, `stage-v0.32.15`, `stage-v0325`,
`stage-v0326`, `stage-v0327`, `stage-v3214` (v0.32.14), and `sfw-stage2` (v0.32.4).

### Wave 2 of the SAME reclaim run (~2026-12-04T19:28Z) — FIVE more class members removed

A SECOND pass of the SAME reclaim run fired at ~2026-12-04T19:28Z and removed **five more class
members** (anomaly `b62c39c1`, filed by the runbook lane — see the anomalies section below).
**The wave id `staleness-reclaim-20261204T145235Z` is REUSED by the second pass**, so the archive
directory name does NOT segment the passes — the five new sidecars sit in the same archive tree,
distinguished only by their stamps. Facts below are **dispatcher-verified from the archive
sidecars** (attributed, not re-verified in place by this lane):

| # (capture row) | removed class member (wave 2) | exact tag at HEAD | capture-time porcelain (frozen rows above) | capture-time `du -s` (frozen, bytes) | sidecar stamp | payload |
|---|---|---|---|---|---|---|
| 14 | `ensemble-src-wt-sfw-stage2` | `v0.32.4` | (clean) | 1,612,423,168 | `20261204T192818Z` | ONLY payload copy — `releases/v0.32.4` ABSENT |
| 1 | `ensemble-src-wt-stage-ari-empyrea-v0328` | `v0.32.8` | (clean) | 1,613,426,688 | `20261204T192818Z` | ONLY payload copy — `releases/v0.32.8` ABSENT |
| 8 | `ensemble-src-wt-stage-v0325` | `v0.32.5` | (clean) | 1,612,451,840 | `20261204T192819Z` | ONLY payload copy — `releases/v0.32.5` ABSENT |
| 9 | `ensemble-src-wt-stage-v0326` | `v0.32.6` | (clean) | 1,613,025,280 | `20261204T192820Z` | ONLY payload copy — `releases/v0.32.6` ABSENT |
| 10 | `ensemble-src-wt-stage-v0327` | `v0.32.7` | (clean) | 1,624,137,728 | `20261204T192820Z` | ONLY payload copy — `releases/v0.32.7` ABSENT |

**Running payload-loss total: NINE releases' build provenance is now unrecoverable from this
host** — wave-1's four (`v0.32.0`, `v0.32.2`, `v0.32.3`, `v0.31.68`) plus wave-2's five
(`v0.32.4`, `v0.32.5`, `v0.32.6`, `v0.32.7`, `v0.32.8`). For all nine, the frozen rows of this
document are the only surviving provenance.

**The live population, DATED AND NOT DURABLE — measured 2026-12-04 ~20:0xZ, AFTER the ~19:28Z
wave; the host is STILL being reclaimed, so RE-MEASURE before any count is quoted.** A
content-defined sweep over every registered worktree (dispatcher-verified) returns **7**:
`/home/nea/ensemble-src` (the canonical checkout, detached at `v0.30.9`, both sidecars — never a
capture-table row), `ensemble-src-wt-stage-v0.32.11`, `ensemble-src-wt-stage-v0.32.12`,
`ensemble-src-wt-stage-v0.32.13`, `ensemble-src-wt-stage-v0.32.15`,
**`ensemble-src-wt-stage-v0.32.17`** (NEW — not a capture-table row; its build COMPLETED after
the runbook lane measured, so it now carries BOTH build-provenance sidecars and qualifies under
the predicate — the class can also GROW), and `ensemble-src-wt-stage-v3214`. Registered
worktrees: **44** (46 at the 17:37Z measurement; 45/46 earlier still).

### What this document preserves, and what it does not

- **PROVENANCE — PRESERVED HERE.** For each of the six removed class members, this document holds
  its HEAD sha, its exact release tag, its BE sidecar file sha256, its BE `artifact_sha256`, its FE
  sidecar file sha256, its FE `artifact_sha256`, its `git_dirty` flag, its `build_at` /
  `build_tool`, its `git status --porcelain` output, its standalone `du` figure and its directory
  birth time. **None of those fields can be re-measured in place** — the trees are gone — so this
  document is now the ONLY surviving copy of them.
- **PAYLOAD — NOT PRESERVED, AND LOST.** The pyinstaller binary and BOTH build-provenance
  sidecars of every one of the six were classified by the removal path as `ignored-regenerable`
  (`dist/`, `frontend/dist/`) and **not carried**; for `v0.32.0`, `v0.32.2`, `v0.32.3` and
  `v0.31.68` the corresponding `releases/<v>/` dir was already evicted, so the tree was the ONLY
  copy and those four releases' build provenance is now **unrecoverable from this host**. The
  residue makes the arithmetic visible: 233,472 B archived against 1,613,991,936 B captured for
  `merge-v03168` — **0.014 %**, the missing 99.986 % being exactly the payload.
- **UN-COMMITTED CONTENT — PRESERVED, BUT BY THE REMOVAL PATH, NOT BY THIS DOCUMENT.** Every
  untracked or modified file the capture flagged (§1, §2, §3) was archived byte-identical by the
  wave's ARCHIVE-BEFORE-REMOVE step, with the restore commands in each sidecar's `RECEIPT.md`.
  This document preserves their **provenance** (sha256 + size); the **bytes** live in the reclaim
  archive, not here.

### The anomalies

Five anomalies are on record against this event — **ALL FIVE ATTRIBUTED, NOT INDEPENDENTLY
VERIFIED HERE**:

- **`d9b700ec`** — critical — **filed by the dev lane** (this lane's commit lane) — the bulk removal.
- **`efad9799`** — major — **filed by the dev lane** (this lane's commit lane) — the worktree-count proof failure.
- **`06323d2b`** — critical, NEW cluster — **filed by the dev lane's addendum lane** — the reclaim path's hardcoded two-name allowlist stage-tree guard.
- **`4036d702`** — **filed by the leader** — the `dist/` `ignored-regenerable` NOT-CARRIED classification and the two-skill doctrine conflict.
- **`b62c39c1`** — critical — **filed by the runbook lane** — the SECOND wave of the same reclaim run (~2026-12-04T19:28Z): five more class members removed, nine releases' build provenance now unrecoverable from this host.

**ATTRIBUTED, NOT INDEPENDENTLY VERIFIED HERE**: the nest anomaly store is
served only behind auth (`daemon/routers/nest_reports.py` — `_require_auth_on` returns a typed
`503` when auth is off, and the route answers `302`/auth-gated on this host), and the daemon
PostgreSQL (`10.44.0.2:5432/ensemble_prod`) is not reachable from this lane without a credential
this lane must not exfiltrate into a transcript. The two commit-lane ids (`d9b700ec`, `efad9799`)
were checked against the daemon logs and the wave's evidence tree at addendum time and neither
appears there (`ensemble.log`, `.1`, `.2` — 0 matches each); the later ids (`06323d2b`,
`4036d702`, `b62c39c1`) were not checked against any store.

### The lesson, with the mechanism that produced the loss

**A prompt-text precondition did not survive contact with a bulk cleanup, and neither did a
NAME-based guard: the land-or-archive precondition must be enforced by the REMOVAL PATH against
the CONTENT-DEFINED class predicate — not by a prompt, and not by a two-name allowlist.**

The removal path **did** carry a stage-tree guard. It was a **hardcoded two-name substring
allowlist**, and it is in the wave's own source:

- `phase2-ens-b/scripts/gates_0_4.py:25` — `STAGE_GUARD = ["wt-stage-v0.32.15", "wt-stage-v0.32.16"]`
- `phase2-ens-b/scripts/gates_0_4.py:200` — `sg = [p for p in STAGE_GUARD if p in t]`
- `phase2-ens-a/scripts/g123_gates.py:48-51` — `for s in ("wt-stage-v0.32.15", "wt-stage-v0.32.16"): if s in path: return "protected", …`

That guard skipped exactly **two** trees (`stage-v0.32.15`, `stage-v0.32.16`). Every other class
member was recorded `G2 PASS — not a guarded stage tree` in `phase2-ens-b/gates.tsv` — including
`stage-v0.32.0`, `stage-v03137`, `stage-v0342-rider`, `sfw-stage` and `sfw-gate`; and
`merge-v03168` was recorded `G2 PASS` in `phase2-ens-a/gates.tsv`. The guard was a **name
allowlist of two trees**, so it neither covered the content-defined class nor protected
`wt-stage-v0.32.0` — a tree whose name has the same shape as the two it did protect. This is the
same class of defect this capture already documents: *a census (a glob or a re-enumeration) is a
lower bound; only the predicate is authoritative.* The removal path's guard was a census of two.

The **second** precondition failure is in the removal path's own NOT-CARRIED policy: it classified
`dist/` and `frontend/dist/` as `ignored-regenerable`. For a *release-stage* tree those directories
are **not** regenerable — they ARE the release payload and the build-provenance sidecars, and for a
retention-evicted release the tree is their only copy. A removal path that archives the dirty delta
but drops the payload has not archived the tree.

### Status of the census above

**The census in the main body is a DATED SNAPSHOT (capture-time, 2026-12-04T08:44Z → 15:23Z).**
This addendum supersedes it **ONLY** for:

1. the **COUNT** — wave-1 DATED: after the 16:41–17:09Z wave the 16-row class stood at **10 rows /
   6 removed** (and a host-wide predicate sweep then returned 11, counting the canonical checkout,
   which was never a row of the table); wave 2 of the SAME run (~19:28Z) reduced it further —
   see the wave-2 section above, and RE-MEASURE before quoting any count; and
2. the **SURVIVAL STATUS of row 16** (`ensemble-src-wt-merge-v03168`) — removed; see the row-16
   survival annotation above.

It supersedes **NOTHING** else. Every measured field in the main body — HEAD shas, exact tags,
sidecar file shas, `artifact_sha256` values, `git_dirty`, `build_at` / `build_tool`, the porcelain
outputs, the per-tree `du` figures, the directory birth times, the 16-tree total and its derivation
— stands **exactly as captured** and is not restated, re-derived or "refreshed" here. The six
removed rows are now historical measurements; their values are unchanged, and the only reason they
can no longer be reproduced is that their subjects no longer exist.

*Addendum written 2026-12-04T17:30–17:45Z · read-only re-verification · 0 stage trees mutated ·
0 worktrees created, removed, pruned, repaired or locked by this addendum · no branch or commit
created · nothing staged, committed or pushed.*
