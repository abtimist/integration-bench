# Back up, upgrade and roll back a local installation

Use this with the [standard Compose installation](../README.md#run-locally), Bash on Linux and a local Docker engine. The commands use Python and SQLite inside the image. Allow space for both images, the compressed image archive and two copies of the database. Run the numbered steps in a dedicated shell. A failed check stops that shell. Save the printed backup path.

**Rollback restores the backup point.** Writes made after the backup stay in the upgraded volume. They will be absent from the restored service. Keep the two histories separate. They can reuse run IDs, and there is no automatic merge. Never start the old application on the upgraded volume. Avoid `docker compose down -v` throughout.

## When a save returns HTTP 413

`POST /api/runs` accepts a JSON selection of up to **1,024 bytes** including whitespace. The limit is fixed in [the route](../app/main.py) for both Compose and local development. It requires no configuration. A larger body returns 413 before JSON parsing and creates no history entry. Use the status code to detect this response. The pinned server can return `Content Too Large` as plain text or as the JSON `detail` value.

Send only the scenario ID, for example `{"scenario":"healthy"}`. To rerun an existing record, use `POST /api/runs/{id}/rerun` with an empty body and the [optional retry header](../README.md#recover-an-uncertain-save). For an exported file, use [the offline CLI](../README.md#share-a-failure-and-replay-it-offline). Its separate input limit remains 32 KiB.

## Local API and browser defaults

The single local server shares a rolling budget of **120 save attempts in 60 seconds** across first saves, retries and reruns. The default allows two requests per second sustained for a minute, well above a manual walkthrough. The counter resets on restart. It does not coordinate multiple workers. A local **HTTP 429** means wait for the indicated `Retry-After` seconds, then retry with the same request ID. History and exports stay available. The synthetic CRM 429 is part of a normal **HTTP 201** save and has its own simulated retry delay.

A nonempty rerun body returns 422. Submit only the saved ID in the path and optional request ID in the header. Validation errors identify the part to correct and omit the submitted values. The image and documented Uvicorn commands turn off access logging to keep paths and query strings out of routine logs. Runtime failures can still produce server logs. Keep those local.

FastAPI serves the built page with a same-origin resource policy, blocked framing, MIME sniffing disabled and no referrer. API responses request no caching. Vite serves its own development page. Keep the service on loopback with one trusted operator. These controls provide no login or per-user separation.

## Prepare the next image

Use a second clean checkout at the commit you intend to install. From that checkout, build under a separate tag while the original service is still available. If your builder needs the [proxy option](../README.md#run-locally), add the same `--secret` flag before the final dot.

```sh
next_commit=$(git rev-parse HEAD)
docker build --label "org.opencontainers.image.revision=$next_commit" \
  -t "integration-bench-local:$next_commit" .
```

## 1. Capture the running installation

Start in the checkout that runs the old version. In **Run history**, note the latest ID and a rerun’s parent ID. Use **Export run** for both parent and child. Keep the JSON outside the checkout for comparison. An export covers one run. Restoring all history also requires the database.

Use the same Compose project setting you used to start the old service. If you used `-p`, include it in the first `docker compose ps` command.

```bash
set -euo pipefail
umask 077
cid=$(docker compose ps -q bench)
project=$(docker inspect -f '{{index .Config.Labels "com.docker.compose.project"}}' "$cid")
volume=$(docker inspect -f '{{range .Mounts}}{{if eq .Destination "/data"}}{{.Name}}{{end}}{{end}}' "$cid")
old=$(docker inspect -f '{{.Image}}' "$cid")
test "$volume" = "${project}_bench-data"
backup=$(mktemp -d "$(dirname "$PWD")/bench-backup.XXXXXXXX")
printf 'Save this backup path: %s\n' "$backup"
printf '%s\n' "$project" > "$backup/project"
printf '%s\n' "$old" > "$backup/image-id"
git rev-parse HEAD > "$backup/checkout"
cp compose.yaml "$backup/"
docker image save "$old" | gzip -1 > "$backup/image.tar.gz"
gzip -t "$backup/image.tar.gz"
```

The recorded checkout identifies your source tree. The image ID and archive preserve the actual running build even if a base image tag changes.

## 2. Stop writes and verify the backup

Finish pending runs, close open tabs and stop any other clients. Keep the service down until the checks succeed. Stop on any error. If the upgrade has not started, the original image and volume are still available.

```bash
docker compose -p "$project" down
test -z "$(docker ps -q --filter "volume=$volume")"
docker volume inspect "$volume" >/dev/null
docker run --rm --network none --mount "type=volume,src=$volume,dst=/data,readonly" \
  "$old" python -c '
import shutil, sqlite3, sys
source = sqlite3.connect("file:/data/bench.sqlite3?mode=ro", uri=True)
copy = sqlite3.connect("/tmp/history.db")
source.backup(copy)
copy.close()
with open("/tmp/history.db", "rb") as f:
    shutil.copyfileobj(f, sys.stdout.buffer)
' > "$backup/bench.sqlite3"
```

Test the saved bytes in a disposable container. The same check will restore into a fresh volume during rollback. Exclusive creation refuses to overwrite an existing database.

```bash
cat > "$backup/restore.py" <<'PY'
import shutil, sqlite3, sys
path = "/data/bench.sqlite3"
with open(path, "xb") as out:
    shutil.copyfileobj(sys.stdin.buffer, out)
db = sqlite3.connect("file:" + path + "?mode=ro", uri=True)
if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
    raise SystemExit("SQLite integrity check failed")
if db.execute("PRAGMA foreign_key_check").fetchone():
    raise SystemExit("Broken references")
print("Runs and latest ID", db.execute("SELECT count(*), max(id) FROM runs").fetchone())
print("Recent IDs and parents", db.execute(
    "SELECT id,parent FROM runs ORDER BY id DESC LIMIT 12").fetchall())
PY
docker run --rm -i --network none "$old" python -c "$(cat "$backup/restore.py")" \
  < "$backup/bench.sqlite3"
(cd "$backup" && sha256sum project image-id checkout compose.yaml image.tar.gz \
  bench.sqlite3 restore.py > SHA256SUMS && sha256sum -c SHA256SUMS)
```

Compare the latest ID and parent links with your notes. Keep the whole backup directory in a safe location. Checksums detect accidental changes. Use only a backup you trust.

## 3. Upgrade the original project

Change to the new checkout. Use the original project name even if the directory name changed. Set `backup` to the saved directory if you opened a new shell. Confirm that the new Compose file still uses the service `bench` and volume `bench-data` mounted at `/data`.

```bash
set -euo pipefail
(cd "$backup" && sha256sum -c SHA256SUMS)
project=$(cat "$backup/project")
next_commit=$(git rev-parse HEAD)
next=$(docker image inspect -f '{{.Id}}' "integration-bench-local:$next_commit")
test "$(docker image inspect -f '{{index .Config.Labels "org.opencontainers.image.revision"}}' "$next")" = "$next_commit"
docker volume inspect "${project}_bench-data" >/dev/null
docker image tag "$next" "$project-bench"
docker compose -p "$project" up --no-build -d --wait
cid=$(docker compose -p "$project" ps -q bench)
test "$(docker inspect -f '{{.Image}}' "$cid")" = "$next"
test "$(docker inspect -f '{{range .Mounts}}{{if eq .Destination "/data"}}{{.Name}}{{end}}{{end}}' "$cid")" = "${project}_bench-data"
```

Open [the local console](http://127.0.0.1:8000) in a new tab. In **Run history**, check IDs, timestamps and parent links. Re-export the saved runs and use `cmp` against the originals. If history is empty unexpectedly, stop and check the project and mount before writing anything. Once history matches, rerun an old parent. Confirm a new child appears and the original still exports identically.

To check persistence, recreate the container and reopen the new child.

```bash
docker compose -p "$project" down
docker compose -p "$project" up --no-build -d --wait
```

## 4. Roll back into a different volume

Run this only if you want the service back at the backup point. Finish pending runs, close tabs and export any important newer results. From the upgraded checkout, set `backup` to the directory from step 1. The old project name plus `-restore` must be unused. If any check fails, stop. Use a different unused recovery name for a later attempt.

```bash
set -euo pipefail
(cd "$backup" && sha256sum -c SHA256SUMS)
project=$(cat "$backup/project")
old=$(cat "$backup/image-id")
recovery="${project}-restore"
test -z "$(docker volume ls -q --filter "name=${recovery}_bench-data")"
test -z "$(docker ps -aq --filter "label=com.docker.compose.project=$recovery")"
test -z "$(docker image ls -q "$recovery-bench")"
docker compose -p "$project" down
docker image load -i "$backup/image.tar.gz"
docker image tag "$old" "$recovery-bench"
test "$(docker image inspect -f '{{.Id}}' "$recovery-bench")" = "$old"
docker compose -p "$recovery" -f "$backup/compose.yaml" run --rm -T --no-deps \
  --pull never bench python -c "$(cat "$backup/restore.py")" < "$backup/bench.sqlite3"
```

Check that the count and IDs match step 2 before starting the old service. The original project retains its volume, including any newer runs.

```bash
docker compose -p "$recovery" -f "$backup/compose.yaml" up --no-build -d --wait
cid=$(docker compose -p "$recovery" -f "$backup/compose.yaml" ps -q bench)
test "$(docker inspect -f '{{.Image}}' "$cid")" = "$old"
test "$(docker inspect -f '{{range .Mounts}}{{if eq .Destination "/data"}}{{.Name}}{{end}}{{end}}' "$cid")" = "${recovery}_bench-data"
```

Check the original exports and rerun links again in a fresh tab. Use `-p "$recovery" -f "$backup/compose.yaml"` for this restored instance. To return to the upgraded history, stop the restored project first. From the upgraded checkout, use the original project name and upgraded image.

```bash
docker compose -p "$recovery" -f "$backup/compose.yaml" down
docker compose -p "$project" up --no-build -d --wait
```

Recheck the runs saved after the backup. Writes made in the restored instance stay on its own volume.

## What the local rehearsal verified

The [previous snapshot](https://github.com/abtimist/integration-bench/commit/518ffc6e2f0b09845786801840af1477fb6528bb) stored runs in `runs`. The [next snapshot](https://github.com/abtimist/integration-bench/commit/3d02e19d0dd37f871e2ace6b95f41599d6bb194f) added `rerun_requests` at startup. Both reported SQLite `user_version` 0. The four synthetic reports, parent links and exported files survived the upgrade and the separate restore.

The upgrade saved #5 as a rerun of #1 and #6 as a timeout. The restored copy started at #4 and assigned #5 to a delayed webhook. Switching back to the upgraded volume recovered the original six runs. Compare exports and identify the volume when referring to a run ID across a rollback.

## When a saved run is unreadable

A row labeled **Saved run unreadable** retains its original ID. Other rows remain available. Opening, exporting or retrying an unreadable record returns HTTP 409. It has no reliable workflow verdict, so the unexpected-failures filter omits it. Clear the filter to see affected IDs.

Stop the writer. Keep the original volume intact and use the separate restore procedure above with a checked backup from before the damage. Compare the affected IDs and their exports in the restored instance before relying on that copy. Later writes remain on the original volume. A backup that already contains the damage cannot recover the missing fields.

HTTP 503 with a history storage message means the operation could not access SQLite. Check local disk space, the volume mount and the process's access to that directory. Reuse the pending save ID when retrying.

## History schema 1

Use the backup procedure before upgrading. Startup migrates the old unversioned schema inside a transaction, adds first-save request identities and a derived unexpected-failure index, then sets SQLite `user_version` to 1. A database with a newer version stops startup. Keep the old build paired with a separately restored old backup for rollback.

Expect a one-time read of existing reports on upgrade or when the engine's fixture targets change. The index backfill reads batches of 128 records. It holds a write transaction, so allow it to finish before using history. Normal saves maintain the index atomically. Normal history pages use an indexed ID cursor and read at most 13 rows to display 12. The index does not set a retention policy. History remains append-only. Use the backup procedure to archive a volume before rotating to a fresh Compose project if space runs low.
