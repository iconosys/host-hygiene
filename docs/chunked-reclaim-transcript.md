# A dead owner root over the manifest limit is reclaimed in chunks: end-to-end CLI transcript

Recorded on a Linux host against this branch (0.2.12) with the installed `host-hygiene` command.
The config and the tree are synthetic and live in a fresh temporary directory, shown as
`/tmp/demo`, so no host state or file outside it was touched. The recording script made a
scratch root with `host-hygiene scratch-root --label demo --owner-pid <pid of a sleep>`, filled
it with five directories of nine files each (52 entries with the root and its owner record),
then killed the owner.

The config sets `manifest_limit = 20`, so the root is three times over the limit, and
`chunk_max_per_pass = 2` on the `owner-root` class with `grace_seconds = 0`. It also declares
the two `residency_unreadable_allow` entries shown in the README for `sshd` and `(sd-pam)`.
Without them, every chunk on this host was kept as `residency/unreadable-same-user-process`,
which is the existing fail-closed behaviour and would keep a whole-root reclaim too.

Each file next to this one is the complete output of one command:
[00-tree.txt](chunked-reclaim-transcript/00-tree.txt) counts the tree, and for each pass
`NN-run.json.txt` is `host-hygiene run --pass fast` and `NN-status.txt` is `host-hygiene status`
followed by a listing of the root.

| Pass | Run outcome | `chunked` row in the class report | `status` after it | Root after it |
|---|---|---|---|---|
| 1 | `completed`, `reclaimed: 2`, `refused: {}` | `chunks_reclaimed: 2`, `entries_left: 32` | `chunking <root> entries_left=32` | record and `part2` to `part4` |
| 2 | `completed`, `reclaimed: 2`, `refused: {}` | `chunks_reclaimed: 2`, `entries_left: 12` | `chunking <root> entries_left=12` | record and `part4` |
| 3 | `completed`, `reclaimed: 1`, `refused: {}` | none: the root is under the limit and goes whole | no `chunking` line | gone |
| 4 | `completed`, `reclaimed: 0` | none | no `chunking` line | gone |

The owner record stays in the root until pass 3, when the root and its record are reclaimed
together. The run reports show that each chunk was removed with 10 inodes, under the limit of 20.
The README bounds a root whose top level splits into 5 chunks at ceil(5 / 2) + 1 = 4 passes.
This one took 3, because after 4 chunks the 12 entries left were under the limit and the root
went whole.
