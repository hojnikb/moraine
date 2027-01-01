# Engine packs

Moraine's inference engines move faster than Moraine. The workflow
[`engines.yml`](../.github/workflows/engines.yml) builds their latest versions
every night, with the same recipes as the image (`packages/`), and puts them on
the pre-release `engines`. Boards offer them to their owner
(`moraine-engine`, *System → Engines*); nothing installs itself.

| Script | What it does |
|---|---|
| `plan INDEX` | Compares upstream's versions with the published ones, prints what to build |
| `bump ENGINE [REF]` | Points a recipe at upstream's newest version, or at one you name. Also the way to update the engines for a Moraine release |
| `../build.sh engine ENGINE` | Builds the engine, checks it, writes the pack to `work/out/engines/` |
| `publish FOLDER` | Uploads packs, updates the index, deletes all but the last three versions |

Engines: `llama` (llama.cpp), `bc250` (llama.cpp-bc250), `q36` (QuarkStar),
`p36` (PreonStar).

A pack is only published if the engine starts and knows every option Moraine
passes to it: `packages/moraine-base/ENGINE.options`. **Whoever makes Moraine
pass a new option adds it there.** The board repeats the check with its own
list, so an old Moraine never gets an engine that dropped something it needs.
There is no GPU on GitHub, so nothing is known about speed or output. The
board loads the model and asks for a short answer before it keeps a new
version, and goes back by itself if that fails.

## Setting it up

1. *Settings → Actions → General*: Actions allowed. The workflow asks for its own
   write permission, the default can stay read-only.
2. Signing (recommended). On your own computer, not on GitHub:

   ```sh
   openssl ecparam -name prime256v1 -genkey -noout -out engine-key.pem
   openssl pkey -in engine-key.pem -pubout -out engines/key.pub.pem
   ```

   Put the content of `engine-key.pem` into the repository secret
   `ENGINE_SIGNING_KEY` (*Settings → Secrets and variables → Actions*), then
   commit `engines/key.pub.pem`; the other way round, publishing stops. Keep a
   copy of `engine-key.pem` somewhere safe: images built with the public key
   accept only lists signed with this one. Without the two, boards check the
   checksums and trust GitHub's HTTPS.
3. *Actions → Engine packs → Run workflow* for the first round.

GitHub switches the nightly run off after 60 days without activity in the
repository. The *Actions* page has a button to switch it on again.
