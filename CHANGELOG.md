# Changelog

Everything that changed in Moraine, newest first. These notes were written at
release time and describe that release, so an older entry may have been
overtaken by a newer one. The [README](README.md) describes how things work now.

Downloads, and the releases before 0.3, are on the
[releases page](https://github.com/hojnikb/moraine/releases).

## 1.1 (1 January 2027)

**Newer engines without a new Moraine**

- ***System* → *Engines***, on the admin page and in `moraine-setup`, shows
  which version of llama.cpp, llama.cpp-bc250, QuarkStar and PreonStar runs and
  whether there is a newer one, and installs it. On the command line:
  `moraine-engine`.
- The packs (2 to 15 MB) are built on GitHub every night from the projects'
  latest versions, with the recipes in `packages/`. Only what starts and knows
  every option Moraine passes is published. They were not tried on a BC-250.
- The list of packs is signed, and the board refuses one that isn't, or that
  doesn't match the key in its image.
- The board repeats that check. If a model runs on the engine, the new version
  has to load it and answer; if it crashes or never gets there, the version from
  before is put back and the reason shown.
- The engines that come with Moraine are never replaced, only set aside: *Back
  to built-in* is one click. A Moraine update with a newer engine takes over by
  itself.
- Packs live on the data partition (`/data/engines`), so both system slots see
  them, and a pack only counts on the Alpine release it was built for.
- `moraine-status` and the GPU report name the version in use.

**Network settings**

- `moraine-setup`, *System*, *Network*: address from the router or a fixed one,
  DNS, and the name of the board. For VLANs, bridges and more network cards the
  same menu starts Alpine's `setup-interfaces`, which is now part of the image
  (as are `setup-dns` and `setup-hostname`).
- A change has to be confirmed within three minutes, at the new address.
  Otherwise, or if the board reboots first, the settings from before come back.
- The fixed address is checked first: does the gateway belong to it, and does
  another device use it already?
- On the command line: `moraine-net`.
- Updates now carry over `/etc/resolv.conf` too. They always kept
  `/etc/network/interfaces`. A board whose fixed address was set by hand on 1.0
  or older gets its DNS server back when 1.1 starts for the first time.

**Fixed**

- `su` failed with "must be suid to work properly" for everybody but root, and
  so did `passwd`. The image lacked Alpine's setuid helper (`busybox-suid`).
  On 1.0 and older, `doas apk add busybox-suid` fixes it.

**Updated**

- llama.cpp b13866, QuarkStar and PreonStar of 31 December. Alpine, the kernel,
  Mesa, llama.cpp-bc250, llama-swap and the governor were already the latest.

**For people who build Moraine**

- `engines/bump ENGINE` points a recipe at upstream's newest version, Shaderc
  revisions and checksums included.
- `./build.sh engine ENGINE` builds one engine as a pack.
- [engines/README.md](engines/README.md) has the setup of the nightly build and
  its signature.

## 1.0 (30 December 2026)

**Models**

- **Delete them.** On the admin page under *Models*, *Library*, and in
  `moraine-setup` under *Models*. Moraine shows the files, the space and the
  profiles that use the model, and asks before anything goes. The profiles
  stay, unless you tick them off as well.
  - Split models go as a whole, BCQ folders too, and an emptied subfolder of
    `/models` after them.
  - Vision projectors, draft heads, unfinished downloads and orphaned parts of
    split models are listed as well. Profiles that used a projector or a draft
    head go on without it.
  - If the model is loaded, the server is stopped first. If it belonged to the
    active profile, the board starts without a model next time instead of
    waiting a minute for a file that is gone.
  - Files on other drives can be deleted once you allowed writing to the drive.
    Models that Ollama or a Hugging Face cache manages are refused, because
    deleting them from the outside breaks their books.
  - On the command line: `moraine-setup cli models` and
    `moraine-setup cli model-delete PATH [profiles]`.
- **Muse Glimmer 1.5 30B on PreonStar**, as a BCQ folder (text only, one click
  in the download list). The project measured 22 tokens/s on one board; with
  its draft head, QuarkStar is still the faster home for this model.
- unsloth replaced its Qwen4-35B-A3B UD-IQ2_XXS file with a slightly bigger
  one, which is what QuarkStar is now tuned on. The list has the new size. To
  get it, delete the old one and download it again.

**QuarkStar's hybrid KV cache**

- **A new choice for the KV cache, `hybrid`**, in the wizard and the profile
  editor: a format of its own for each kind of layer. QuarkStar made it its
  default this month, but Moraine always asked for a uniform cache, so nobody
  here got it.
- It exists for Qwen4-35B-A3B, Inkling 2 Mini and Muse Glimmer 1.5. At 64K
  tokens the cache takes 380 instead of 600 MiB for Qwen4 and 664 instead of
  899 MiB for Inkling (against q8_0/q4_0). Muse gains only at long contexts:
  343 instead of 372 MiB at 64K, a little more memory than before at 32K. The project
  found no loss of quality outside its margin of error.
- New QuarkStar profiles for these models start with it. **Existing profiles
  keep what they have**: edit one to switch. It needs the whole model in GPU
  memory, so it isn't offered together with SSD streaming.
- The memory estimate for Qwen4 on QuarkStar now counts the search index that
  lies next to the KV cache.

**Fixed**

- **New profile, model picked from the list: all settings came back empty**, and
  saving failed with "Micro-batch must be a number". Found and fixed by
  @mix3d ([#1](https://github.com/hojnikb/moraine/pull/1)).
- The memory estimate of BCQ folders counts layers stored in a subfolder.
- An update started with `ssh -t box doas moraine-update install` could die with
  the closing terminal and stay at "starting".

**Newer parts**

- llama.cpp b13816, QuarkStar `22ce051` (faster Qwen4, more reliable tool calls,
  keeps chat checkpoints when a reply is retried), PreonStar `3f0f23a` (Muse
  Glimmer, strict JSON schemas with length and number limits), llama-swap v287,
  and Alpine's current packages, musl included. Kernel, Mesa, llama.cpp-bc250
  and the governor have no newer version.

## 0.9.5 (27 December 2026)

This one is about security. **Please update.** Thanks to **@daelikon**, who read
the source and reported the first two; the other two turned up while looking.

**What was wrong in 0.9.4 and older**

- **The admin page took orders from strangers** (cross-site request forgery).
  The browser sends the login along with every request, so any web page you had
  open could make it post a form to the admin page: change settings, start a
  download, set a new root password.
- **A profile could run commands as root.** Profile files were shell scripts in
  disguise. A quote or a line break in the right field ended up as a command,
  and the checks on the fields looked at one line at a time, so a second line
  walked right past them. Together with the first one, a web page could take
  over the box.
- **File names from Hugging Face could become scripts.** In the search on the
  Models page, a file with a cleverly chosen name could run its own code in your
  browser.
- **Guessing the password was free.** As many tries as the network allowed.

We know of nobody who used any of this, but nothing would have logged it
either. If your box was reachable from outside your own network, flash it
again instead of updating.

**The admin page**

- **You sign in now**, on a page instead of in the browser's grey box, as
  `moraine` or `root`. The session ends after a day without a visit, at a
  reboot, when the password changes, or with the new *Sign out* button.
- **Every form carries a secret** that only the page itself knows, and requests
  that come from another site are turned away at the door. So are attempts to
  show the page inside another one.
- **Wrong passwords are answered slowly**, one at a time for the whole network,
  and after five of them that address has to wait: half a minute at first, up
  to 15 minutes. Sign-ins and failures are in `/var/log/messages`.
- **The default password only opens the page where you change it.** New
  passwords need at least 8 characters, and changing one needs the old one.
- **The web server lost its root rights.** It runs as `moraine-web` and can start
  exactly one program, which checks who you are first.

**Settings**

- **Profiles are data.** They are read line by line, known names only, and never
  executed. Every field refuses quotes, line breaks and everything else a shell
  finds interesting: in the menus, on the admin page, and once more when a file
  is written. That covers the server's own configuration and llama-swap's too.
- Your existing profiles keep working. One with a forbidden character in a field
  loses that field.

**Not everything is root any more**

- **Log in as `moraine`**, a normal user. `moraine-setup` asks for your password
  and carries on; for everything else there is `doas COMMAND`. Looking at things
  (`moraine-status`, `moraine-gpu-report`) and the emergency stop
  (`moraine-llama-cancel`) don't ask.
- **Fresh installs:** `moraine` / `moraine`, and root can only use SSH with a
  key. **Updated boards:** `moraine` gets the password you already have, and
  everything you are used to, root over SSH included, keeps working.
- **Downloads, uploads, copies and vocabulary pruning** run as `moraine-dl`, or
  as the owner of the folder they write to. The program that reads a model
  file's header drops its rights as soon as the file is open, because a model
  from the internet is a file from the internet.
- Reading a model file's header is about ten times faster, so lists, profile
  changes and swap mode with many profiles respond sooner.
- An updated box no longer claims that its password is still the default one when
  you changed it long ago.
- The boot partition takes a file named `password` now (`root-password` still
  works).
- Still root, on purpose: the GPU governor, the GPU log, updates, and whatever
  you change in the setup tool.

**Newer parts**

- llama.cpp b13734 (faster prompts for small importance-matrix quants on
  Vulkan), QuarkStar `81eafcd` (recovers from thinking loops in every model,
  fixes for coding agents), PreonStar `3e74650` (reads images up to twice as
  fast when the vision part is streamed, JSON mode fixes), and Alpine's current
  packages. Kernel, Mesa, llama.cpp-bc250, llama-swap and the governor have no
  newer version.

**Upgrading**: update from the admin page (*System*), then sign in again. The
page that waits for the reboot is still the old one, so if it doesn't move on
by itself, reload it.

## 0.9.4 (25 December 2026)

- **"Start at boot: off" stays off.** Activating a profile, finishing the
  wizard or a settings file on the boot partition each switched the
  automatic start back on without saying so. It is a setting of its own now
  and only you change it. The very first profile still turns it on. With it
  off, the console asks before it loads a model you just saved.
- **40 CU mode, taken apart and put back together.** Some boards were
  unstable with all units on under Moraine but not elsewhere. The unlock
  patch did fit the new kernel, but what surrounds it had gaps:
  - *No heat limit.* The shipped clock setting has one voltage point, and
    the governor can't go below the lowest point. The 85 °C limit was in the
    file and could never act. There is always room to throttle now, for
    existing settings too, without editing them.
  - *Masked units were not fully off.* Disabling a WGP told the driver, but
    not the part that hands out work. Now both agree, and boards whose
    factory-disabled units aren't the usual ones are labelled correctly.
  - *Address translation.* The driver has a step for related chips that
    leaves switched-off units out of cache and TLB invalidation; nothing
    checked whether the BC-250's firmware had done the same to the units the
    unlock turns on. Moraine now checks, corrects it if so, and logs it.
  - Clock and voltage change in the safe order: never a high clock on a low
    voltage, not even for an instant.
- **A GPU log that survives a crash.** GPU errors, overheating, setting
  changes, and the last temperature, power and clock before a freeze.
  `moraine-gpu-report` (also in both menus) turns it into one page that says
  what stands out, with nothing private in it: put it in your bug report.
- **A GPU test that checks the answers.** `moraine-gputest` runs every active
  unit at full load and compares the results with the CPU's. A weak unit or
  too little voltage shows up as wrong numbers before anything crashes.
- **Fresh upstream bits.** llama.cpp b13710, PreonStar `0811799` (chat
  templates that come with BCQ models). Kernel, Mesa, llama.cpp-bc250,
  QuarkStar, llama-swap and the governor had nothing newer that matters.

(There is no 0.9.3.)

## 0.9.2 (24 December 2026)

- **llama.cpp is mainline again, and the fork is an option.** 0.9 and 0.9.1
  shipped [llama.cpp-bc250](https://github.com/hojnikb/llama.cpp-bc250) as
  the only llama.cpp. The default engine is now unpatched upstream
  llama.cpp, b13687. The fork, now rev 42 (llama.cpp b13666), is an engine
  of its own and says what it is for: mixture-of-experts models bigger than
  the board's memory, such as Qwen3.8 Flash Next and NemoChonk-Nano. Models
  that need its NVMe mode get it without asking, and profiles from 0.9 and
  0.9.1 that use NVMe mode keep running on it.
- **Fixed: "Permission denied" for models on other drives.** Models in
  another system's private home folder (a Hugging Face cache, usually) were
  found, but the server wasn't allowed to open them. It now starts with
  permission to read such files, only when it needs that, and never to write
  them.
- **Fixed: downloads of whole repositories showed 2048 MB**, whatever their
  real size, and therefore no time left. Both are right now, and the time
  left is where you look first.
- **Flash Next is on the fork's download list:** ISTA-DASLab's GSQ-RCO
  files, IQ3_XXS first, with the vision projector. Each is two parts, 63 to
  78 GiB together, and comes down in one go.
- **Fixed: the wrong vision projector could be offered.** With projectors of
  several models in `/models`, files called `mmproj-MODEL...` weren't matched
  to their model by name.
- **System updates work on real hardware.** The first one on an actual
  BC-250, 0.9 to 0.9.1, went through.
- **Benchmarks work in NVMe mode.** `llama-bench` tried to load all of a
  model that doesn't fit; the running server is now asked for its own speed
  instead.

## 0.9.1 (23 December 2026)

The "test flight" release: small enough to be brave with, and the first one
that arrives as an update.

- **This is the first update over the air.** On a 0.9 board: admin page,
  *System update* (or `moraine-setup`, *System update*), *Check*, *Install*,
  reboot. The whole trip from 0.9 to 0.9.1 was rehearsed in a virtual
  machine with UEFI firmware, including a release that refuses to boot and
  the way back.
  **If 0.9 says the disk "uses the single-system layout of 0.8", reboot it
  once and look again.** On the very first boot after flashing, 0.9 could
  lose sight of its own boot partition; that is fixed here.
- **The admin page grew up.** A new layout with five clear places (Dashboard,
  Models, Drives, Hardware, System), values that refresh in place instead of
  reloading the page under your cursor, tables that behave on a phone, and
  system updates with a progress bar that end in a page which waits for the
  reboot and says hello again. The profile editor shows the settings people
  change and folds away the rest.
- **Seven new or redrawn themes:** Aurora, Alpenglow, Night shift, Obsidian,
  Porcelain, Blueprint and Glacier. No images, no web fonts, no extra memory
  on the board.
- **`moraine-setup` was tidied.** Sixteen entries in one list became seven
  with submenus: New profile, Profiles, LLM server, Get models, Drives, GPU
  and memory, System.
- **Other drives are mounted automatically**, under `/media/NAME`, at boot
  and on plugging in: FAT, exFAT, NTFS, ext4, XFS, Btrfs, F2FS. Read-only by
  default; *Allow writing* makes a drive a download target. Boot partitions
  and other Moraine disks' system slots are left alone, their models aren't.
  `moraine-drives` does it from a shell.
- **Models are found wherever they are.** Every mounted drive and home folder
  is searched in the background: plain GGUFs, split ones, PreonStar's BCQ
  folders, and what LM Studio, Ollama and the Hugging Face cache left behind.
  Folder names with spaces are fine. The search only reads. Models can be
  used in place or copied to `/models` in the background.
- **`/home` moved to the data partition**, next to `/models`, where there is
  room. User accounts, home folders and small `/root` folders now survive
  system updates; what 0.9 had is taken over on the first start.
- **NemoChonk-Nano got about twice as fast.** llama.cpp-bc250 rev 41.5
  (llama.cpp b13586): with Omko's IQ3_XXS file, now first on the download
  list, the fork measured 28 tokens/s `balanced` and 18-21 `quality` on one
  board, with a second copy on a USB drive. Long prompts go in at ~196
  tokens/s, the context cap went up to 64K, and warm start now happens while
  nobody is asking, instead of holding up the start. New preset:
  `quality-fast`.
- **Fixed: BCQ downloads came out incomplete.** PreonStar's model
  repositories moved their weights into subfolders and Moraine fetched only
  the top level. It now takes the whole tree, minus a second 21 GB n-gram
  table nobody needs. If you downloaded a BCQ model with 0.9 and it won't
  load, delete the folder and fetch it again. Inkling 2 Mini as BCQ and the
  Swift finetune of Qwen4 joined the list.
- **Fresh upstream bits.** `linux-lts` 7.3.11, Mesa 26.3.3, QuarkStar
  `994b292` (tokenizer and KV-reuse fixes), PreonStar `174d477` (faster BCQ
  decoding and MTP, strict JSON schemas, memory guard), llama-swap v286 and
  current Alpine 3.25 packages.
- **New jokes.** The ones about models that were too big have been retired.
  They run here now, and the jokes were getting awkward.

Upgrading: from 0.9, install it as an update. From 0.8 or older, reflash
(copy `/etc/moraine` and your models off first).

## 0.9 (20 December 2026)

The "it updates itself now, and the big models moved in" release.

- **llama.cpp is now llama.cpp-bc250.** The built-in llama.cpp is
  [hojnikb/llama.cpp-bc250](https://github.com/hojnikb/llama.cpp-bc250)
  rev 38.1: upstream llama.cpp b13539 plus seven patches for this board.
  For a model that fits it is plain upstream and minds its own business.
  For a mixture-of-experts model whose experts don't fit, it switches to
  **NVMe mode**: every layer runs on the GPU, the routed experts are read
  from the drive with `O_DIRECT` into a GPU expert cache sized from the free
  memory, with read-ahead, cache-aware routing and an elastic cache that
  gives memory back when the system needs it. It also fuses Inkling 2's
  small ops (~+38% decode on this board). Since b13358 llama.cpp builds its
  own shader compiler; Moraine ships its sources with the package, so the
  build stays offline.
- **NemoChonk-Nano-95B-A7B (Mistral 5 Nano).** 95B parameters, 7B active,
  512 experts, about 50 GB, on a 16 GB board, in NVMe mode. The fork's board
  results: 11.3 tokens/s with the `balanced` preset (13.0 with a second
  copy on a USB drive), 6.8 `quality`, 3.7 `quality-exact`. Moraine detects
  it, turns NVMe mode on, offers the presets instead of the context and KV
  steps (they set those themselves), turns warm start on (the first reply
  after a load ~14 instead of ~8.5 tokens/s), skips the start check that
  would compare 50 GB with 16 GB, and passes llama.cpp's NemoChonk chat
  template with tools and thinking (the GGUF's own one is text-only). It
  is on the new llama.cpp-bc250 download list: AtomicChat's MXFP4_MOE and
  unsloth's UD-Q4_K_XL, both tested by the fork. Put it on the M.2 NVMe
  drive. **Qwen3.8 Flash Next** takes the same path on llama.cpp now (~16
  tokens/s balanced, against ~2.4 with QuarkStar's SSD streaming).
- **Muse Glimmer 1.5 30B.** Meta's dense 30B (52 layers, a sliding window on
  three of every four) runs on llama.cpp (with images *and video* through
  its projector) and on QuarkStar, which added it on 19-20 December with
  Vulkan kernels for this board, a disk-streamed vision projector and
  speculative decoding with a 597 MB DFlash2 draft head: ~24 tokens/s plain,
  ~32 with the head on short prompts, 33 at a 64K prompt, by QuarkStar's
  numbers. Moraine finds the head next to the model and passes QuarkStar's
  settings (`--mtp-draft 4 --mtp-margin 0`). The UD-IQ3_XXS file, the head
  and the projectors are on the QuarkStar and llama.cpp-bc250 download
  lists.
- **System updates (preliminary).** The disk layout is new: the boot
  partition, two system slots of 2 GiB (`moraine-a`, `moraine-b`) and a data
  partition (`moraine-data`) that takes the rest of the disk and holds
  `/models` and the engines' state. An update (console: *System update*;
  admin page: *System update* card; or `moraine-update install`):
  1. checks `github.com/hojnikb/moraine/releases/latest` for a newer
     release with a `moraine-root.img.xz`;
  2. downloads it to the data partition (resumable) and checks it against
     the release's `SHA256SUMS` (and its signature, if the image was built
     with a release key) before writing anything;
  3. writes it into the slot that isn't running, carries your settings over
     (`/etc/moraine` with the profiles, the LLM server config, passwords,
     SSH keys, network, CU mode, governor, GTT), and has the new system
     build its own boot image on the boot partition;
  4. asks the firmware to boot it once (UEFI `BootNext`). When it comes up,
     it becomes the default. When it doesn't, the next power cycle boots
     the old slot as if nothing happened. Firmware that ignores `BootNext`
     gets the direct way: the new boot image becomes the default and the
     old one stays next to it as `EFI/moraine/previous.efi`.

  *Boot the other slot next* switches back by hand. Models never move:
  they're on the data partition. This is the first version: it has run in
  the build sandbox, not on a board, and **0.8 disks need one last reflash**
  to get the new layout (copy `/etc/moraine` and your models off first).
- **Fixed: Qwen4 from QuarkStar's download list fell back to llama.cpp.**
  That GGUF has 41 blocks (40 plus the MTP layer); Moraine wanted exactly
  40, so neither QuarkStar nor PreonStar was offered. Both 40 and 41 count
  now (Flash Next: 48 and 49), as they already did for Qwen3.6.
- **Fixed: activating a profile from the list** (console or admin page)
  wrote the engine arguments without the model's metadata. Profiles whose
  arguments depend on the model (Qwen4 and Muse draft heads, NVMe mode)
  came out wrong until edited in the wizard.
- **PreonStar is AGPL now.** Since 19 December PreonStar is AGPL-3.0-only
  with an attribution term; Moraine ships it unchanged, with its `NOTICE`,
  and credits it as asked (see [Acknowledgements](README.md#acknowledgements)). Moraine's own scripts
  stay MIT.
- **Fresh upstream bits.** Alpine 3.25.1, `linux-lts` 7.3.10 (the 40 CU
  patch still applies), QuarkStar `9450a58` (Muse Glimmer 1.5, Qwen4
  thinking levels and steering), PreonStar `c98deb8` (SealKV disk KV
  checkpoints, the exact Qwen pre-tokenizer), llama-swap v285, Mesa 26.3.2
  (still the latest stable). The governor and the 40 CU patch had no new
  commits.

Upgrading from 0.8: reflash (one last time). Copy `/etc/moraine` off first
to keep your profiles, and your models if they live on the same disk.

## 0.8 (12 December 2026)

The "Qwen4, and every profile on one port" release.

- **Qwen4-35B-A3B on all three engines.** Qwen's new 35B mixture-of-experts
  (3B active, a 1M-token context, built-in speculative-decoding head) has
  the same architecture as Flash Next, smaller: 40 layers, and an 11 GB
  per-layer n-gram table that ships as the second GGUF part. That table is
  never loaded: the engines read the few rows each token needs from disk.
  Moraine counts only the weights the GPU actually holds (about 11-12 GiB,
  not the 22 GB on disk), keeps the start check from refusing it, and sets
  a small readahead on its drive.
  - **PreonStar** is the one to pick. It added Qwen4 on 7 December with its
    own BC-250 weight format, **BCQ**: a folder rather than a GGUF, mixed
    2-6 bit codecs chosen per expert. Its project measured ~1,220 tokens/s
    prefill and 93-103 tokens/s generation on one board, 135-143 with
    speculative decoding, and better perplexity than the APEX GGUF of the
    same size. Moraine finds BCQ folders in `/models` like any model,
    shows them as `NAME (BCQ)`, offers them only to PreonStar, counts their
    memory (from the pack's own manifest, about 12 GiB, plus 260 MiB for
    the draft head) and passes the project's draft settings
    (`--mtp-draft 5 --mtp-margin 1.0`). PreonStar's download list has the
    BCQ builds (each a whole Hugging Face repository, fetched into one
    folder with progress, cancel and resume), the APEX NanoPlus-V3 and
    MicroPlus-V3 GGUFs, their separate draft head
    (`mtp-*.gguf`, used automatically when it sits next to the model) and
    the vision projector.
  - **QuarkStar** runs unsloth's UD-IQ2_XXS with the draft head inside it
    (`--mtp --mtp-draft 2`); it is on QuarkStar's download list with its
    projector. Q4 and up can use SSD streaming.
  - **llama.cpp** has run Qwen4 since b12969, every op on Vulkan. One trap:
    on an integrated GPU its default reads the 11 GB table into memory,
    which on this board means out of memory. Moraine passes `-lzm on`
    (read lazily marked tensors from disk) to every llama.cpp profile; it
    changes nothing for other models, and the service adds it to configs
    written by older versions too.
  - **Mind the drive.** Reading n-gram rows per token is small random
    reads: fine from NVMe, slow from a USB stick. The wizard and the
    download lists warn when the model is on USB.
- **Swap mode: every profile on one port.** [llama-swap](https://github.com/mostlygeek/llama-swap)
  replaces 0.7's shelved llama.cpp router mode, and it does what the
  router couldn't: it works for **all three engines**, because it simply
  starts and stops whole servers. Turn it on under *Server mode* in
  `moraine-setup` or with one button on the admin page. Moraine writes
  `/etc/moraine/llama-swap.yaml` from your profiles, with exactly the
  arguments single mode would use, and checks it with `llama-swap
  -validate` before using it. Then:
  - a request's `model` is a profile name (or that profile's alias, so
    clients set up for single mode keep working); `/v1/models` lists them
  - the profile that's running is stopped and the requested one started,
    one at a time, with the usual loading times
  - the active profile is preloaded at boot, so the first request is fast
  - API keys from all profiles are checked by llama-swap, which means
    QuarkStar and PreonStar profiles get API keys for the first time
  - optional idle unload (*Server mode*, then the idle setting): after N
    seconds without requests the model is unloaded and its memory freed
  - llama-swap's own web UI is at `http://moraine:8080/ui` (models, logs,
    a request inspector); the profile editor regenerates the configuration
    and llama-swap picks it up without a restart
  - cost: about 35 MB of RAM for llama-swap itself, and each switch is a
    full model load. `moraine-status` and the admin page show what is
    loaded right now.
- **Inkling on llama.cpp: the mask is gone.** llama.cpp's Vulkan flash
  attention learned Inkling's indexed relative-position bias, so the
  gigabyte-sized dense mask 0.7 budgeted for is no longer built. Moraine
  dropped the extra memory from its estimates and the forced ubatch of
  128; Inkling on llama.cpp now gets the normal defaults.
- **Alpine 3.25 and kernel 7.3.** Alpine 3.25.0 came out on 3 December, and
  its `linux-lts` is 7.3.8, a jump from 6.18. The 40 CU patch applies
  cleanly (the community currently recommends 7.3.x or 6.18 LTS for the
  BC-250). The rest of the userland moved along with it (gcc 15.2, musl
  1.2.6, busybox 1.38, Vulkan loader 1.4.360).
- **More BCQ models.** BCQ packs are made with PreonStar's quantizer,
  [bcq-quant](https://github.com/Trecto34/bcq-quant), and besides the plain
  Qwen4-35B-A3B there are now BCQ builds of three finetunes, all on
  PreonStar's download list next to it: **ThinkingCap** (BottleCap AI's
  finetune that thinks ~29% fewer tokens for about the same accuracy),
  **abliterated** and **Unbound** (two uncensored variants). Same size,
  same speed, same settings. The quantizer itself needs an NVIDIA GPU, 32
  GB of RAM and the 114 GB BF16 checkpoint, so it runs on a PC, not on the
  board: Moraine ships the results, not the tool.
- **PreonStar takes API keys.** It learned `--api-key-file`, so PreonStar
  profiles get an API key field (console and admin page). The key goes to
  a file only the server can read, not onto the command line. QuarkStar
  still has none; swap mode covers both.
- **Fresh upstream bits.** llama.cpp b13190 (QSA attention through K/V row
  lists for Qwen4, Vulkan fixes), QuarkStar `dc61b6e` (Qwen4 Q8_0 n-gram
  tables, Inkling loop breakers), PreonStar `bd086b7` (BCQ v3.0 packs with
  a frequency-bucketed output head, 171 MiB smaller and ~5-8% faster; a
  `/health` probe; a wave32 shader set, now installed too), llama-swap
  v281 (the web UI signs in with an API key instead of browser Basic auth),
  Mesa 26.3.2 (RADV fixes). The current Hugging Face BCQ packs need this
  PreonStar: older ones refuse them at load rather than run them wrong.
  The governor and the 40 CU patch had no new commits.
- **Small things.** `moraine-gguf-info -t` lists a GGUF's tensors (used to
  spot n-gram shards). Vocabulary pruning refuses split models, so it
  doesn't touch Qwen4 (its vocabulary is in the first part of a split
  file), and it isn't offered for BCQ folders.

Upgrading from 0.7: reflash. Copy `/etc/moraine` off first to keep your
profiles and Hugging Face token; they work unchanged.

## 0.7 (29 November 2026)

The "third engine, half a vocabulary" release.

- **PreonStar joins as a third engine.** [PreonStar](https://github.com/Trecto34/PreonStar)
  is a fork of QuarkStar with BC-250-specific kernels for Qwen3.6-35B-A3B
  finetunes (Sage, Axion), Qwen3.8-27B (Swift) and **Inkling 2 Mini**. It
  installs next to QuarkStar without stepping on it: its binaries are
  `p36-*`, its shaders live in `/usr/share/preonstar` and its disk KV cache
  in `/var/lib/llama/p36-kv`. The service, readiness check, load progress,
  cancel, status, benchmark, console wizard and web editor all know it, and
  its flags are QuarkStar's, so a profile can switch between the two. It
  has its own download list: IsValorum's APEX-I NanoPlus (10.2 GiB) and
  MiniPlus (12.1 GiB) Inkling quants it was measured with, a Q8_0 vision
  projector, and the Qwen files it shares with QuarkStar.
- **Inkling 2 Mini runs on all three engines.** Thinking Machines' 26B MoE
  (about 3.4 B active, 24 stored layers run as 48 thanks to a loop) is now
  in mainline llama.cpp, QuarkStar learned it in November, and PreonStar
  has dedicated kernels for it. On this board PreonStar is the one to pick:
  its project measured ~84 tokens/s generation and ~750 tokens/s prefill,
  against ~47 tokens/s for llama.cpp. Moraine recognises both GGUF layouts
  (`inkling2_loop` and the unrolled `inkling2`), counts its memory
  properly (only 8 of the 48 logical layers keep a full-length KV cache, the
  other 40 a 1024-token window) and defaults its profiles to 32K context.
- **llama.cpp with Inkling: works, but mind the mask.** llama.cpp's Vulkan
  flash attention can't take Inkling's relative-position bias yet, so it
  builds a dense mask of heads x context x ubatch for every prompt chunk.
  At 32K context that is roughly 1 GiB even with a small ubatch. Moraine
  includes it in the memory estimate and lowers the default ubatch to 128
  for Inkling on llama.cpp.
- **No to unsloth's llama.cpp fork, for now.** Its Inkling speed-ups are
  CUDA, HIP and Metal kernel fusions plus a "banded" attention op that has
  no Vulkan implementation, so none of them reach a BC-250; and it is
  published as a set of pinned pull requests merged at build time rather
  than a source tree. Mainline llama.cpp stays.
- **Vocabulary pruning.** `moraine-prune-vocab` is a C port of
  [ASCII-Condensed-prune-tools](https://github.com/bsaleh03/ASCII-Condensed-prune-tools)
  that runs on the board in constant memory. It keeps the tokens a chosen
  set of scripts can produce, plus every special token, the 256 byte tokens
  and partial UTF-8 fragments, so any text can still be written; it gathers
  the rows of `token_embd` / `output` in quantized space (no requantizing)
  and checks the result. Two policies: **english** (ASCII plus math, Greek,
  box drawing, units, currency) and **latin** (english plus accented Latin:
  č, š, ž and friends). It handles Inkling's padded vocabulary (200,058
  tokens in 201,024 rows), remaps every special-token id and refuses models
  it can't prune safely. On Qwen3.x it keeps 52-57 % of the 248,320 tokens;
  on Qwen3.8-27B that is ~360-400 MiB less GPU memory and a few percent
  faster generation. Start it from Downloads in `moraine-setup` or on the
  admin page's Downloads & Uploads tab; it runs as a background job next to
  the downloads, with progress, cancel and retry. Pruned files work with
  llama.cpp (and should with PreonStar, untested); QuarkStar has the
  vocabulary size built in and is not offered for them. Use a pruned model
  only for text in the scripts it kept.
- **KV cache q5_1 / q5_1 for llama.cpp.** llama.cpp now rotates quantized K
  and V before storing them, which makes 5-bit caches close to 8-bit
  quality at 70 % of the size. It's in the KV menu.
- **Fresh upstream bits.** Kernel `linux-lts` 6.18.65 (40 CU `amdgpu`
  rebuilt to match), Mesa 26.3.1, llama.cpp b12782 (Inkling 2 Mini),
  QuarkStar `7963ac4` (Inkling 2 Mini, faster BC-250 prefill), PreonStar
  `f05b651`, and the current Alpine 3.24 packages (3.25 isn't released
  yet). The governor and the 40 CU patch had no new commits.

Upgrading from 0.6: reflash. Copy `/etc/moraine` off first to keep your
profiles and Hugging Face token.

## 0.6 (14 November 2026)

The "bigger than the board, smaller than your patience" release.

- **QuarkStar learns Qwen3.8 Flash Next.** QuarkStar's new model family
  (architecture `qwen4exp`) is about 50 GB: 22 GB of transformer weights
  plus 28.8 GB of n-gram tables, in two parts. On a single BC-250 the only
  way to run it is SSD streaming, which reads weights and n-gram rows from
  disk for every token. Moraine now recognises it and sets it up the only
  way that works: SSD streaming on, speculative decoding, image input,
  disk KV cache and the expert-cache knobs off (the model has no MTP head
  and no vision), and a 4096-token context like the project uses. The
  project measured about **2.4 tokens/s** on one board with a fast NVMe SSD
  and recommends two boards (distributed inference is not part of Moraine).
- **Qwen3.6-35B-A3B Q4** (19 GiB) is in the QuarkStar download list too.
  It doesn't fit in memory, so its profiles switch SSD streaming on by
  themselves.
- **Slow drives get honest warnings.** SSD streaming reads small,
  scattered pieces of the model while it generates, the one thing USB
  sticks are worst at. The wizard, the web profile editor and both download
  lists warn before you stream a model from a USB drive. The service also
  stops applying its 4 MiB "USB stick" readahead to streaming profiles: with
  every page fault pulling in 4 MiB around it, the disk would read the model
  many times over. They get 128 KiB instead (`LLAMA_STREAM_READAHEAD_KB`).
- **The load progress bar stops lying about streaming.** A streaming
  profile reads only part of the model at start, so instead of a bar stuck
  at 3 % it shows how much has been read and says the rest comes on
  demand. The QuarkStar benchmark runs a short test for streaming profiles
  (256 tokens of context, 16 generated) instead of a 4K-token prefill that
  Flash Next would chew through one token at a time.
- **Downloads with known sizes** (the QuarkStar list) tell the downloader
  the total up front, so the free-space check counts both Flash Next parts
  instead of guessing from the first one.
- **Fresh upstream bits.** Kernel `linux-lts` 6.18.63 (40 CU `amdgpu`
  rebuilt to match), Mesa 26.2.7, llama.cpp b12387, QuarkStar at
  `0cbb90c` (Flash Next, a faster Qwen3.8-27B Q6_K prefill, distributed
  Q6_K) and the current Alpine 3.24 packages. llama.cpp dropped
  `--defrag-thold`, which Moraine never used.

Upgrading from 0.5.x: reflash. Copy `/etc/moraine` off first to keep your
profiles and Hugging Face token.

## 0.5.1 (10 November 2026)

The "which disk am I, again?" release.

- **Two Moraine disks in one box no longer swap brains.** Until now the
  boot image looked for its root by the label `moraine-root`, and *every*
  Moraine disk has that label. With Moraine on the NVMe drive and on a USB
  stick, booting from the stick typically mounted the NVMe root (NVMe shows
  up first): the stick's kernel running the NVMe disk's system, settings
  saved to the wrong disk, and a 40 CU toggle that rebuilt the boot image on
  the *other* drive. First-boot growing could pick the wrong disk too.
  - Root and boot partitions are now found by filesystem UUID, fresh for
    every build, in the kernel command line and `/etc/fstab`. A 0.5.1 stick
    next to an older install boots its own root.
  - The same image written to two disks shares those UUIDs, so a new
    early-boot service (`moraine-diskid`) checks for a twin. If it finds
    one, it gives the disk it is running from new IDs (filesystem UUID,
    boot partition ID, GPT GUIDs), rebuilds that disk's own boot image and
    reboots once. Every step that can fail is done before anything is
    changed, or undone if it fails. After that, each disk boots itself no
    matter which one you pick in the boot menu.
  - Growing the root on first boot now grows the root that is actually
    mounted, not the first partition with the right name.
  - Older installs still find their root by label: if you keep a 0.5 or
    older install on the NVMe drive, reflash it with 0.5.1 too, or it can
    still grab a stick's root when booted with the stick plugged in.
- **Fresh upstream bits.** Kernel `linux-lts` 6.18.62 (40 CU `amdgpu`
  rebuilt to match), llama.cpp b12257, QuarkStar at `c29767c` (fixes stalls
  with MTP and tool calls, keeps the disk KV cache across restarts), the
  governor's latest `smu` commit, and the current Alpine 3.24 packages.
  Mesa 26.2.6 is still the newest stable release.

Upgrading from 0.5: reflash. Copy `/etc/moraine` off first to keep your
profiles and Hugging Face token.

## 0.5 (2 November 2026)

The "two engines, one board, no arguments" release. Changes since 0.4:

- **QuarkStar, a second inference engine** (initial support). For
  Qwen3.6-35B-A3B and Qwen3.8-27B, a profile can now run on
  [QuarkStar](https://github.com/Ninnix/q36) instead of llama.cpp. When you
  pick one of those models, `moraine-setup` and the admin page's profile
  editor offer the engine choice, then QuarkStar's own settings: KV cache
  types, context, speculative decoding (MTP), sessions, prefill chunk, SSD
  streaming with an expert cache, warm weights, a disk KV cache and image
  input (the projector is streamed from disk, so it costs almost no GPU
  memory). The memory estimate knows that only every fourth layer of these
  models keeps a KV cache. Load progress, D-to-cancel, start at boot, the
  benchmark (`q36-bench`) and the status pages all follow the engine. The
  model files QuarkStar is built for are one click away in *Download models*
  (console) and *Downloads & Uploads* (web). QuarkStar is alpha software and
  is pinned to a tested commit; if a profile misbehaves, switch it back to
  llama.cpp in the same editor.
- **The URL downloader stopped being picky.** Any file type, not just GGUF,
  into any folder you choose: `/models`, a subfolder, a writable USB drive,
  `/root`, or a new folder created on the spot. RAM-backed places like
  `/tmp` are refused, because a model downloaded into RAM is a model that
  can't be loaded into RAM. GGUF files still get their split parts fetched
  and get checked on arrival. Also fixed: "save as" with a different name
  used to ask the server for the *new* name and get a 404 for its trouble.
- **Downloads & Uploads** is now one tab. The uploader moved there from the
  status page, learned the same folder picker and accepts any file type.
- **Themes.** System settings has a new Appearance card: ten presets
  (Automatic, Moraine light and dark, Glacier, Glacial till, Nord,
  Solarized, Paper, Terminal, High contrast) and per-colour overrides,
  font, text size, corner radius and page width, previewed live before you
  save.
- **One tab fewer.** The "New profile" tab is gone; the button lives in the
  Profiles card, where you were already looking.
- **Vision projectors find their own model.** With several models in one
  folder, each picks the projector whose name matches it best instead of
  whichever came first.
- **Fresh upstream bits.** Kernel `linux-lts` 6.18.60 (40 CU `amdgpu`
  rebuilt to match), Mesa 26.2.6, llama.cpp b12040 and the current Alpine
  3.24 packages. Mesa 26.3 is still a release candidate, so it waits.

Upgrading from 0.4: reflash. Copy `/etc/moraine` off first to keep your
profiles and Hugging Face token.

## 0.4 (25 October 2026)

The "bring your own model, from anywhere" release.

- **Hugging Face in the console.** `moraine-setup` -> *Download models*
  searches Hugging Face, lists every GGUF quant with its size (split models
  grouped, vision projectors labelled) and downloads it into `/models`. No
  browser, no laptop, just the board and a keyboard, like the ancients
  intended.
- **Download from any URL**, in the admin page and in the console. Paste a
  link, get a model. Hugging Face page links are quietly fixed to download
  links, split models fetch their other parts on their own.
- **Progress you can believe.** Every download (Hugging Face or URL, console
  or web) shows a progress bar, a smoothed speed and an estimated time left.
  Downloads run detached, check free space before filling the disk, and a
  failed one keeps its partial file so *Retry* resumes instead of starting
  over.
- **Profile names no longer eat each other.** Creating a second profile used
  to suggest the previous profile's name, and accepting it quietly replaced
  that profile. New profiles now get a free name (`name-2`, `name-3`, ...),
  and saving over an existing profile asks first.
- **Fresh upstream bits.** Kernel `linux-lts` 6.18.58 (40 CU `amdgpu`
  rebuilt to match), llama.cpp b11845 and the current Alpine 3.24 packages.
  Mesa stays on 26.2.5, still the newest stable release (26.3 is only at
  release candidates, and this board has enough excitement already).

Upgrading from an earlier release: reflash. Your profiles live in
`/etc/moraine`, so copy that folder off first if you want to keep them.

## 0.3 (19 October 2026)

The "stay current and stop being clever" release.

- **Fresh upstream bits.** Kernel `linux-lts` 6.18.57 (with the 40 CU
  `amdgpu` rebuilt to match), llama.cpp b11715, Mesa 26.2.5, and the latest
  `smu`-branch governor, which now explains itself when it fails and shuts
  down cleanly instead of sulking. Every llama-server flag Moraine uses was
  checked against the new llama.cpp before anything was rebuilt.
- **Admin page does it all now.** Model upload, profile editor, system
  settings (CU mode, WGP masking, governor points, GTT pool, password,
  benchmark, drive speed test), a live model-loading progress bar, and a
  Hugging Face browser that downloads straight to `/models`.
- **Kernel memory diet.** About 137 MiB of boot-time kernel reservations
  handed back to the GPU pool (smaller DMA bounce buffer, no NVMe host
  memory buffer, right-sized hash tables). `MEM_SAVE="no"` undoes it.
- **A friendlier front door.** The console shows hostname, IP and URLs,
  insults you for wrong passwords, and picks a fresh quip every boot.
- **Safer defaults.** 24 CUs and a fixed 1500 MHz out of the box, no model
  configured until you choose one, `/models` writable by everyone, and
  memory reported in MiB everywhere.
- **Shelved:** llama.cpp router mode (switching profiles in the web UI was
  not reliable). The code is still in the tree for a later attempt.

Upgrading from an earlier release: reflash. Package names, paths and the
signing key have all changed since 0.1, so in-place `apk` upgrades won't
take.
