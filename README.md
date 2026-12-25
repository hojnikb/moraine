<h1 align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/moraine-logo-dark.png">
    <img src="assets/moraine-logo-light.png" alt="Moraine" width="440">
  </picture>
</h1>

**Your retired crypto-mining board has been reskilled. It does AI now.**

The AMD BC-250 is half a PlayStation 5 that spent its formative years in a
warehouse, hashing numbers nobody needed, screaming through fans, never once
allowed to play a game. Then the mining boom ended and it was laid off in
bulk. It now sells for less than a nice dinner, it has 16 GB of fast shared
memory, and it would really like to feel useful again.

**Source, releases and issues:** <https://github.com/hojnikb/moraine>

Moraine is its career-change programme. Flash a USB stick, boot, pick a
model, and the board answers questions over an OpenAI-compatible API. It's a
minimal Linux appliance built on [Alpine Linux](https://alpinelinux.org) with
exactly one personality trait: **every megabyte the operating system doesn't
use is a megabyte the model gets.** It will bring this up at parties.

> **Status:** version 0.9.4, early and experimental. It boots, it loads models, it answers
> questions. Occasionally it answers them *correctly*. Rough edges are
> included free of charge. [Issues](https://github.com/hojnikb/moraine/issues) and pull requests are very welcome;
> complaints about the jokes will be read aloud to the board, which has
> feelings now.

---

## Features

- **Boots straight into an LLM server.** [llama.cpp](https://github.com/ggml-org/llama.cpp),
  straight from upstream, serves `/v1/chat/completions`, `/v1/models` and
  friends over Vulkan, plus an optional web chat UI for when you want to
  talk to it like a person instead of like a `curl` command.
- **A second llama.cpp for models that don't fit.**
  [llama.cpp-bc250](https://github.com/hojnikb/llama.cpp-bc250), a fork with
  patches for this board, is one choice away. It is meant for the big
  mixture-of-experts models, several times the size of the board's memory,
  like the 95B NemoChonk-Nano or the 125B Flash Next: in **NVMe mode** the
  experts stay on the drive and are called up into a GPU expert cache when a
  token needs them. Moraine picks it by itself for a model that needs it. 28
  tokens/s from a 95B model on a mining board is not a typo; it surprised us
  too.
- **Updates without reflashing.** Two system slots: an update downloads the
  next release from GitHub into the slot that isn't running, keeps your
  settings, profiles, models and home folders, and boots it once. If it doesn't come up,
  power-cycle and you're back where you were. One button on the admin page,
  one menu entry in the console.
- **Every disk in the box joins in.** Other drives are mounted by
  themselves, at boot and when you plug them in: read-only, until you say
  otherwise. Moraine then goes looking for models on all of them, however
  deep they are buried, and knows its way around LM Studio, Ollama and
  Hugging Face cache folders. Run a model from where it is, or copy it over.
- **Two more engines for the models that deserve them.**
  [QuarkStar](https://github.com/Ninnix/q36) (`q36-server`) is a small C
  engine for a handful of models, Qwen3.6-35B-A3B, Qwen3.8-27B, the 50 GB
  Qwen3.8 Flash Next (streamed from disk), Qwen4-35B-A3B, Muse Glimmer 1.5
  and Inkling 2 Mini, tuned on this very board. [PreonStar](https://github.com/Trecto34/PreonStar)
  (`p36-server`) is its fork with even more BC-250 tuning, its own
  board-specific weight format for Qwen4-35B-A3B (~105 tokens/s, ~150 with
  speculative decoding, by its project's numbers) and the fastest Inkling 2
  Mini path around (~84 tokens/s against ~47 for llama.cpp). Both bring speculative decoding, SSD
  streaming for models bigger than memory, a disk KV cache for coding
  agents, and an Anthropic-compatible `/v1/messages` next to the OpenAI
  API. Pick the engine per profile; everything else (progress bar, cancel,
  start at boot, the admin page) works the same.
- **Vocabulary pruning on the board.** Most of a modern vocabulary is
  scripts you'll never type. `moraine-prune-vocab` writes a copy of a model
  that keeps only English (or Latin-script) tokens: no requantization, every
  surviving row and every other tensor bit-identical, checked when done.
  On Qwen3.8-27B that is about half the vocabulary and ~360-400 MiB of GPU
  memory, which buys 11-20K more tokens of context.
- **An operating system on a strict diet.** musl, busybox, OpenRC. No udev
  daemon, no dbus, no journald, no NetworkManager, no forty-seven services
  negotiating with each other at boot. Mesa is built RADV-only: no LLVM, no
  OpenGL, no X11, no Wayland. A headless box that serves tokens has no reason
  to know what a window is, and we intend to keep it that way. `/tmp` lives on
  disk and there is no swap. RAM is for models. RAM has always been for models.
- **Kernel on a diet too.** About 137 MiB the kernel would normally set
  aside is handed back: a 64 MiB DMA bounce buffer this board barely uses
  shrinks to 16 MiB, DRAM-less NVMe drives don't get to borrow 64 MiB of RAM
  as cache, a memory-debugging sampler is switched off, and file and network
  hash tables are sized for an appliance instead of a file server. The GTT
  pool is sized from what's left, so the model gets it all. `MEM_SAVE="no"`
  in `config.env` brings back the defaults.
- **GPU memory that sizes itself.** At boot, before the GPU driver has even
  had its coffee, the GTT pool (system RAM the GPU may borrow) is set to
  "all of it, minus a small reserve so Linux can still breathe". It works with
  whatever VRAM split your BIOS picked, including the ones you picked at 2 a.m.
- **24 compute units by default, 40 if your board has them.** The chip has
  40 CUs, 16 of them switched off at the factory, like a sports car sold with
  the back seats bolted shut. Moraine ships with the seats bolted, because
  some boards had them removed for a reason. A patched `amdgpu` module can
  unbolt them: flip on 40 CU mode in `moraine-setup`, reboot, and if a few of
  the unlocked units turn out to be duds, mask those WGPs from the same menu
  and never speak of it again.
- **A GPU governor with work-life balance.** The SMU-based
  [cyan-skillfish-governor](https://github.com/filippor/cyan-skillfish-governor/tree/smu)
  raises clocks when there's work and lowers them when there isn't, which is
  more than can be said for most of us. Out of the box it's given exactly
  one voltage/frequency point, so it holds the board's stock 1500 MHz, the
  same as a board with no governor at all. Give it more points (and a wider
  range) from a menu and it starts scaling; take them away and it goes back
  to being very calm.
- **Model profiles.** Every model gets a named profile holding all of its
  settings. Switching from "the big smart one" to "the small fast one" is two
  keypresses in `moraine-setup` instead of a sticky note of command-line
  flags. Profiles can be edited, copied, renamed and deleted; the active one
  starts at boot.
- **Or all of them at once, one at a time.** In swap mode
  [llama-swap](https://github.com/mostlygeek/llama-swap) answers on the API
  port and every profile becomes a model name. Ask for `qwen4-bcq` and it
  starts PreonStar with that profile; ask for `coder` next and it stops
  PreonStar and starts llama.cpp with the coder profile. Clients pick the
  model, the board does the juggling.
- **An admin web page** on port 8081, for the days SSH feels like effort:
  - **Dashboard**: the server's state, the API address with a copy button, GPU
    memory, temperature, RAM and disk at a glance, and your profiles. Loading
    a model shows a progress bar with throughput and time left, wherever the
    load was started
  - **Models**: a library of everything found on every drive, recommended
    files per engine, a Hugging Face search, download from any URL, upload
    from the browser in 32 MiB slices, vocabulary pruning. Downloads run on
    the box with busybox `wget` (~1-2 MB of RAM), resume after a failure and
    fetch split models whole; a token for gated models only ever goes to
    huggingface.co
  - **Drives**: what is plugged in, how full it is, and whether Moraine may
    write to it
  - **Hardware**: 24/40 CU mode and per-WGP masking, governor points and
    thermal limits, the GPU memory pool, a benchmark and a drive speed test
  - **System**: updates with progress, appearance, password, reboot
  - a profile editor with the same options, advice and memory estimate as
    `moraine-setup`
  - **sixteen themes**, from polite (Porcelain, Obsidian) to scenic (Aurora,
    Alpenglow, Glacier) to 1986 (Night shift). They are drawn entirely by
    your browser from one 22 KB style sheet, so the board spends nothing on
    looking good. Fonts, colours, sizes and corners can be tuned with a live
    preview

  It's busybox `httpd` plus shell scripts, idling at a few hundred KB of RAM,
  because the alternative was a Python web framework and we've all seen what
  those eat. Log in with `root` and the root password. GPU clock and power
  are deliberately absent: this board reports them wrong in 8-core mode, and
  a wrong number is worse than no number.
- **`moraine-setup`: menus instead of config files.** Because nobody's first
  instinct at 11 p.m. is to hand-edit `/etc/conf.d`.
  - seven entries in the main menu, and the box's state above them
  - a model picker that knows every model on every drive, with a folder
    browser
  - **model downloads from the console**: search Hugging Face, pick a quant
    from a list with sizes, or paste any URL. Progress bar with speed and
    time left; press `B` to wander off while it keeps downloading in the
    background, or `C` to call it off. Same downloader and same list as the
    admin page, so you can start on one and watch on the other
  - memory math done for you: weights + KV cache + compute buffers vs. what the
    GPU actually has, read straight from the GGUF metadata. It understands
    GQA, sliding-window, hybrid (Qwen3-Next style) and MLA models, so it won't
    have a panic attack over KV cache that doesn't exist
  - KV cache precision, context length, micro-batch, slots, flash attention,
    reasoning on/off, vision projector, web UI
  - two dozen advanced llama.cpp options (unload-when-idle, full-size
    sliding-window cache, MoE experts on CPU, prompt-chunk reuse, sampling
    defaults, thinking budget, ...), each with a plain-language explanation
    and what it does to GPU memory, because `--swa-full` is not
    self-explanatory and never will be
  - 40 CU mode and WGP masking, governor points, GTT pool size
  - start/stop the server, start at boot, benchmark, drive speed test, and a
    GPU monitor (`amdgpu_top`) for staring at numbers while pretending to work
- **A loading bar that tells the truth.** Real read throughput and time left,
  at boot and in the setup tool. If it says three minutes, it's because your
  USB stick is slow, not because the bar is emotionally unavailable. At boot,
  press **D** to give up gracefully and stop it trying again.
- **Designed to survive your ambition.** Big plans are welcome here.
  - Models that stream from the drive get NVMe mode without asking; for the
    others a pre-flight check does the memory math before anything loads.
  - llama-server volunteers as first victim for the out-of-memory killer, so
    SSH lives to tell the tale.
  - Drop a `skip-llama` file on the boot partition and the next boot starts
    without the server, like nothing happened.
- **Configurable from literally any computer.** The boot partition is plain
  FAT32, the one filesystem every operating system has agreed to tolerate.
  Drop in `authorized_keys`, a `root-password` or a `llama-server.conf` from
  Windows, macOS or Linux before first boot.
- **No bootloader.** Kernel, initramfs and command line are one Unified Kernel
  Image loaded directly by the UEFI firmware. No menu, no timeout, no five
  seconds of staring at a list with one entry on it.
- **A login prompt that tells you where it lives.** Hostname, IP address,
  API and admin URLs right on the console, updated whenever DHCP hands out a
  new lease. No more `nmap`-ing your own network to find the thing.
- **A login prompt with opinions.** Type the wrong password on the console
  and it insults you, politely but firmly, before letting you try again.
- **A login prompt with a sense of humour.** Every boot picks a fresh quip
  for the console login prompt and the SSH banner, from a hand-picked list
  of things a retired mining board might say. Edit
  `/usr/share/moraine/quips.txt` to write your own.
- **A quiet boot.** Kernel chatter stays in `dmesg` instead of on your screen,
  including this chip's habit of announcing, once per CPU core, that its
  RDSEED instruction can't be trusted. We heard you the first time.
- **nano included,** for people who have a life outside `vi`.

## Hardware

| | |
|---|---|
| Board | AMD BC-250 (ASRock mining board, "Cyan Skillfish" / gfx1013 APU) |
| Firmware | UEFI boot. A small BIOS VRAM split (e.g. 512 MB) leaves the most for the GTT pool |
| Storage | USB stick (use a USB 3.0 port, unless waiting is your hobby) or the M.2 slot |
| Network | Onboard RTL8168H gigabit Ethernet, DHCP |
| Display | Optional. Plug into DisplayPort to watch it boot, or trust it |

The board draws well over 150 W with all 40 CUs busy. It grew up in a mining
rack with industrial airflow and a hearing-protection policy, not on a
bookshelf. Give it a proper PSU and a fan that means business.

## Quick start

1. **Download** `moraine.img.xz` and `SHA256SUMS` from
   [Releases](https://github.com/hojnikb/moraine/releases) and verify, because trust is earned, not
   downloaded:
   ```sh
   sha256sum -c SHA256SUMS --ignore-missing
   ```
2. **Flash** it to a USB stick. Everything on the stick goes away forever:
   ```sh
   xz -dc moraine.img.xz | sudo dd of=/dev/sdX bs=4M conv=fsync status=progress
   ```
   Check `sdX` twice. `dd` is known as "disk destroyer" in many households,
   has no undo button, and holds grudges. balenaEtcher, or Rufus in *DD mode*,
   also work.
3. *(Optional)* Open the small FAT partition `MORAINE` and add SSH keys
   (`moraine/authorized_keys`) or a password (`moraine/root-password`).
4. **Boot** the BC-250 from the stick (UEFI). On first boot the data
   partition stretches to fill the whole drive, like a cat on a warm bed,
   leaving room at the end for the second system slot that updates go into.
5. **Log in** as `root` / `moraine` (the console shows the box's IP address). Yes, really. No, it's not staying that way:
   the setup tool nags you to change it immediately, and then offers the
   wizard.
6. **Copy a model** (upload it on the admin page at `http://<box>:8081/`, or
   `scp` it; `/models` is writable by every user) and create a profile, in
   the admin page or the wizard:
   ```sh
   scp model.gguf root@moraine:/models/
   ssh -t root@moraine moraine-setup
   ```
7. **Say hello:**
   ```sh
   curl http://moraine:8080/v1/chat/completions \
     -H 'Content-Type: application/json' \
     -d '{"messages":[{"role":"user","content":"Hello!"}]}'
   ```
   Any OpenAI-compatible client works with base URL `http://<box>:8080/v1`.
   Congratulations: your API bill is now your electricity bill, and your
   electricity bill would like a word.

`http://<box>:8081/` is the admin page (same login). `moraine-status` shows
memory, GPU state, storage link speed and server health on one screen, for when you want to know what it's doing without asking it
and getting a 400-word answer.

## What's new in 0.9.4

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

## What's new in 0.9.2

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

## What's new in 0.9.1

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

## What's new in 0.9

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
  and credits it as asked (see Acknowledgements). Moraine's own scripts
  stay MIT.
- **Fresh upstream bits.** Alpine 3.25.1, `linux-lts` 7.3.10 (the 40 CU
  patch still applies), QuarkStar `9450a58` (Muse Glimmer 1.5, Qwen4
  thinking levels and steering), PreonStar `c98deb8` (SealKV disk KV
  checkpoints, the exact Qwen pre-tokenizer), llama-swap v285, Mesa 26.3.2
  (still the latest stable). The governor and the 40 CU patch had no new
  commits.

Upgrading from 0.8: reflash (one last time). Copy `/etc/moraine` off first
to keep your profiles, and your models if they live on the same disk.

## What's new in 0.8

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

## What's new in 0.7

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

## What's new in 0.6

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

## What's new in 0.5.1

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

## What's new in 0.5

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

## What's new in 0.4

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

## What's new in 0.3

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

## What's inside

| Component | Version / source |
|---|---|
| Base system | Alpine Linux 3.25.1 (musl, busybox, OpenRC, dropbear) |
| Kernel | Alpine `linux-lts` 7.3.11 + `amdgpu` rebuilt with Moraine's rebase of the [BC-250 40 CU unlock](https://github.com/duggasco/bc250-40cu-unlock) (WGP masks, checks and logging added) |
| GPU driver | Mesa 26.3.3 (mainline), RADV only, built without LLVM |
| Inference | [llama.cpp](https://github.com/ggml-org/llama.cpp) b13710 (mainline), Vulkan backend, statically linked `llama-server` / `llama-bench` |
| For big MoE models | [llama.cpp-bc250](https://github.com/hojnikb/llama.cpp-bc250) rev 42 (llama.cpp b13666 + BC-250 patches: NVMe mode, fused Inkling ops), optional engine, `llama-server-bc250` / `llama-bench-bc250` |
| Second engine | [QuarkStar](https://github.com/Ninnix/q36) (commit `994b292`), Vulkan, `q36-server` / `q36-bench`, for Qwen3.6-35B-A3B, Qwen3.8-27B, Qwen3.8 Flash Next, Qwen4-35B-A3B, Muse Glimmer 1.5 and Inkling 2 Mini |
| Third engine | [PreonStar](https://github.com/Trecto34/PreonStar) (commit `0811799`, AGPL-3.0-only), Vulkan, `p36-server` / `p36-bench`, for Qwen3.6-35B-A3B (and finetunes), Qwen3.8-27B, Qwen4-35B-A3B and Inkling 2 Mini (GGUF and BCQ) |
| Model swapping | [llama-swap](https://github.com/mostlygeek/llama-swap) v286 (upstream release binary), for swap mode |
| Updates | `moraine-update`: A/B system slots, releases from this repository |
| Vocabulary pruning | `moraine-prune-vocab`, a C port of [ASCII-Condensed-prune-tools](https://github.com/bsaleh03/ASCII-Condensed-prune-tools) |
| GPU governor | [cyan-skillfish-governor](https://github.com/filippor/cyan-skillfish-governor/tree/smu), `smu` branch (commit `34cea69`), fixed at the stock 1500 MHz, slower only when too hot |
| Monitoring | [amdgpu_top](https://github.com/Umio-Yasuno/amdgpu_top) (from Alpine edge/testing) |
| Firmware | `linux-firmware-amdgpu`, `linux-firmware-rtl_nic`, and absolutely nothing else |

Everything is a regular Alpine package, built from source with `abuild` and
signed. The image carries its own package repository, so `apk` works like it
does anywhere else. Alpine edge/testing is enabled as a *tagged* repo
(`apk add foo@testing`): the shiny packages are within reach, but they only
come in when you invite them by name, like vampires.

## When a model misbehaves

A wrong setting, a half-copied file, an experiment. Your options, sorted from "calm" to "it's
3 a.m. and the fans sound like a jet":

- **At boot:** press **D** on the console progress bar. It cancels the load
  and stops it trying again at every boot like an optimistic toddler.
- **In `moraine-setup`:** *LLM server*, *Stop it and unload the model*, or
  turn *Start at boot* off. The admin page's dashboard has the same buttons.
- **Over SSH:** `moraine-llama-cancel`. It works even while the service is
  halfway through starting, when a polite `rc-service stop` would just stand
  there saying "it's starting, please wait". Add `--disable` to stop it
  starting at boot.
- **From another computer, when the box is having a moment:** put an empty
  file named `skip-llama` in the boot partition's `moraine/` folder. The next
  boot skips the server once, and you can fix the profile with your dignity
  mostly intact.

## Updates

Installed boards update from this repository's
[releases](https://github.com/hojnikb/moraine/releases). A release that
boards can install carries three files: `moraine.img.xz` (new installs),
`moraine-root.img.xz` (the system slot, what updates write) and
`SHA256SUMS` covering both. `./build.sh release` makes all three.

The disk, from the front: the boot partition (`MORAINE`, FAT), system slot
`moraine-a`, the data partition `moraine-data` (`/data`: models, `/home`,
engine state, downloads) and, at the end, system slot `moraine-b`, made on the
first boot if the disk has room for it. The running system is never
written by an update; the slots take turns. If a new system hangs on its
trial start, a power cycle brings the previous one back; if its kernel
crashes, the board does that by itself after 30 seconds.

Signed releases: set `RELEASE_SIGNING_KEY` (an RSA or EC private key in PEM,
best in `config.local`, never in the repository) and build. The image then
carries the public key and installs only updates whose `SHA256SUMS` comes
with a valid `SHA256SUMS.sig`, which `./build.sh release` writes. Keep the
key safe: boards built with it will refuse releases signed by anything
else.

What an update carries over: `/etc/moraine` (profiles, themes, drive
settings), the server, network, SSH, CU, governor and memory settings,
passwords, user accounts, your own `/etc/fstab` lines, and `/root` if it is
smaller than 256 MiB. Packages you added with `apk` are not: install them
again, or put them in `EXTRA_PACKAGES` and build your own image.

From the command line: `moraine-update check`, `moraine-update install`
(runs in the background; `moraine-update status` shows the progress),
`moraine-update rollback` (boot the other slot next), `moraine-update log`.

## Building from source

Any x86_64 Linux host with root (or a privileged container) can build the
image. All the work happens inside an Alpine builder chroot under `work/`,
so your host only needs `sh`, `curl`, `tar`, `mount` and `chroot`, and stays
as tidy as it was before. Tidier, probably, than your desk.

```sh
git clone https://github.com/hojnikb/moraine.git
cd moraine
$EDITOR config.env          # optional: hostname, password, keys, defaults
sudo ./build.sh             # builder -> packages -> rootfs -> image
# output: work/out/moraine.img (+ moraine-root.img, the system slot alone)
sudo ./build.sh release     # work/out/release: moraine.img.xz, moraine-root.img.xz, SHA256SUMS
```

Individual stages: `./build.sh packages [pkg...]`, `rootfs`, `image`,
`shell` (enter the builder chroot), `clean`. Mesa, llama.cpp and the `amdgpu`
module are the slow builds. Now is a good time to make coffee. Possibly
dinner. llama.cpp generates its Vulkan shaders one by one and would like you
to meet each of them personally.

```
config.env                      build settings (config.local overrides)
build.sh                        builder / packages / rootfs / image
overlay/                        static files copied into the rootfs
packages/
  moraine-base/                 GTT sizing, first-boot disk layout, boot-partition import,
                                llama-server service, load progress, UKI tooling, status,
                                moraine-update (A/B system updates), moraine-drives
                                (other disks), GPU log and report
  moraine-setup/                menu-driven setup tool, downloader, model search,
                                GGUF metadata reader, vocabulary pruner
  moraine-admin/                web admin page (busybox httpd CGI, ui.css with the themes)
  bc250-amdgpu-40cu/            patched amdgpu.ko, pinned to the linux-lts version
  moraine-gputest/              GPU correctness test (Vulkan compute)
  quarkstar/, preonstar/        the two small engines
  llama-cpp-vulkan/             llama.cpp (mainline), the default engine
  llama-cpp-bc250/              llama.cpp-bc250 (upstream llama.cpp + the fork's patches)
  llama-swap/                   llama-swap (release binary), for swap mode
  cyan-skillfish-governor-smu/  GPU governor + service + config
  mesa-radv-minimal/            RADV-only Mesa
```

`config.local`, if present, is read after `config.env` and is the place
for personal settings (it is in `.gitignore`); `EXTRA_CA_BUNDLE` there adds
a CA certificate for builds behind a TLS-inspecting proxy. Packages built
from GitHub source archives (llama.cpp, llama.cpp-bc250 and Shaderc, QuarkStar,
PreonStar, the governor)
ship with empty `sha512sums`: the first build computes them and writes them
back into `packages/*/APKBUILD`, so review and commit them if you want
later builds pinned. The kernel, Mesa and llama-swap tarballs are pinned to
checksums verified against their upstream releases.

The kernel module package is pinned to an exact `linux-lts` version, so
`apk upgrade` can't swap the kernel out from under the patched `amdgpu` and
quietly demote you back to 24 CUs. `build.sh` refuses to build if the pin
doesn't match Alpine's current kernel, and tells you exactly which number to
bump, like a very specific parrot.

## Caveats (short, important, mildly stern)

- **40 CU mode** (off by default) runs the chip beyond its factory
  configuration: more heat, more power, and not every board has 40 healthy
  units. Test it, and mask WGPs that misbehave. Clocks stay at the stock
  1500 MHz by default, because 2 GHz on 40 CUs turns the heatsink into a
  cooking surface.
- **Custom voltage points** can damage hardware. The setup tool checks ranges
  and warns above 1000 mV, but it's a menu, not a parent. That part's on you.
- **Default credentials** (`root` / `moraine`) exist so you can log in the first
  time. Change them. The internet is mostly made of people who didn't.
- **Memory estimates are estimates.** They're usually close. The server log
  has the real numbers and no sense of humour.
- **QuarkStar and PreonStar are alpha software** and deliberately narrow:
  they load their projects' release GGUFs of a few models, and other quants
  of the same models may be turned away at the door. QuarkStar has no API
  keys, so anyone on your network can use such a profile's API (PreonStar
  takes one, and swap mode adds them for both). Their compute-buffer
  estimates in Moraine are rough figures; the "context buffers" line in the
  log is the real one.
- **Updates are new.** The A/B updater has been rehearsed in a virtual
  machine with UEFI firmware, not on a board. Whether a given BC-250 firmware honours UEFI `BootNext` is
  exactly the kind of thing only a board can say; Moraine falls back to
  replacing the default boot file and keeping the old one, which needs a
  hand at the firmware's boot menu if the new system doesn't start.
- **NVMe mode wants the NVMe drive.** NemoChonk-Nano and Flash Next read
  experts for every token. Give them the M.2 slot; from a USB stick alone
  they are a lot slower. A second copy on a USB drive helps (put it
  in a `models` folder there; it is read alongside the main one).
- **Other people's disks stay read-only** until you allow writing. Mounting
  an ext4 or NTFS disk that wasn't shut down cleanly can still replay its
  journal; *Unmount* on the Drives page leaves a disk alone for good.
- **Swap mode switches by loading.** Asking for another profile unloads
  the running one and loads the new one: seconds for a small model on
  NVMe, minutes for a big one from USB. Clients with short timeouts may
  give up during a switch. Every profile's API key opens every profile.
- **Pruned vocabularies are for the scripts they kept.** A model pruned to
  "english" can still read and write other characters byte by byte, but it
  was never trained to, and output quality there drops. Nobody has
  published benchmark numbers for pruned models yet; compare the original
  and the pruned file on your own prompts before deleting anything.
- **SSD streaming wants an SSD.** Qwen3.6 Q4 and Flash Next read the model
  from disk while generating, and Qwen4 reads its n-gram table for every
  token. From an NVMe drive that is "modest"; from a
  USB stick it is geological. Keep those models on the fastest disk you
  have, and keep both Flash Next parts together.

## Acknowledgements

Moraine is mostly other people's excellent work, arranged with enthusiasm:

- [Alpine Linux](https://alpinelinux.org), the base system and build tooling
- [llama.cpp](https://github.com/ggml-org/llama.cpp) and [Mesa](https://mesa3d.org)
- [hojnikb/llama.cpp-bc250](https://github.com/hojnikb/llama.cpp-bc250), the BC-250 patches (NVMe mode, fused Inkling ops)
- [Ninnix/q36](https://github.com/Ninnix/q36) (QuarkStar), itself a port of
  antirez's [DwarfStar](https://github.com/antirez/ds4)
- Based on PreonStar by Trecto (Adan de Oliveira):
  https://github.com/Trecto34/PreonStar. BCQ quant format and quantizer by
  Trecto (Adan de Oliveira): https://github.com/Trecto34/bcq-quant
- [mostlygeek/llama-swap](https://github.com/mostlygeek/llama-swap)
- [filippor/cyan-skillfish-governor](https://github.com/filippor/cyan-skillfish-governor/tree/smu), the SMU-based GPU governor
- [duggasco/bc250-40cu-unlock](https://github.com/duggasco/bc250-40cu-unlock), the 40 CU `amdgpu` patch
- [WinnieLV/bc250-cu-live-manager](https://github.com/WinnieLV/bc250-cu-live-manager), the live CU/WGP routing research
- [MastaG/linux-cachyos-bc250](https://github.com/MastaG/linux-cachyos-bc250) and ForceConstant, WGP masks in all three registers
- [GonzaloLombardi/bc250-hub](https://github.com/GonzaloLombardi/bc250-hub), measurements of masking and undervolting
- [Umio-Yasuno/amdgpu_top](https://github.com/Umio-Yasuno/amdgpu_top)
- The BC-250 community documentation, e.g.
  [mothenjoyer69/bc250-documentation](https://github.com/mothenjoyer69/bc250-documentation)

## License

The build scripts, setup tools and service files in this repository are
MIT-licensed; see [LICENSE](LICENSE). Every packaged component
keeps its own upstream license (GPL-2.0 for the kernel module, MIT for Mesa,
llama.cpp and llama.cpp-bc250, AGPL-3.0-only with an attribution term for
PreonStar, and so on); the image carries them in `/usr/share/licenses`.

Moraine is an independent project, not affiliated with or endorsed by AMD,
ASRock, Sony or the Alpine Linux project. None of them asked for this. Some
of them may not know yet.

---

## Disclaimer: an AI built this

Moraine's build system, packages, scripts, setup tool and this README were
written by **Claude**, an AI model made by [Anthropic](https://www.anthropic.com),
in conversation with the project's maintainer. The human decided what to
build, tested the images on a real BC-250, reported what broke, and asked for
fixes until it stopped breaking. The AI wrote the code and the jokes, so you
know exactly who to blame for the jokes.

What that means for you:

- The code has been tested by a human on real hardware, but it has **not been
  audited**. Treat it like any other hobby project from the internet: read
  the scripts before running them as root, especially `build.sh`.
- Some parts were verified only in a build environment, not on every board
  revision, BIOS or USB stick in existence. If something behaves oddly on your
  hardware, please open an issue; it's probably not you.
- Moraine is provided **as is, without warranty of any kind**. Unlocking
  compute units and changing clocks or voltages is done at your own risk.

The AI would like to add that it enjoyed the project. The BC-250 was not
consulted, but seems happier.
