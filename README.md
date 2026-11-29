# Moraine

**Your retired crypto-mining board has been reskilled. It does AI now.**

The AMD BC-250 is half a PlayStation 5 that spent its formative years in a
warehouse, hashing numbers nobody needed, screaming through fans, never once
allowed to play a game. Then the mining boom ended and it was laid off in
bulk. It now sells for less than a nice dinner, it has 16 GB of fast shared
memory, and it would really like to feel useful again.

Moraine is its career-change programme. Flash a USB stick, boot, pick a
model, and the board answers questions over an OpenAI-compatible API. It's a
minimal Linux appliance built on [Alpine Linux](https://alpinelinux.org) with
exactly one personality trait: **every megabyte the operating system doesn't
use is a megabyte the model gets.** It will bring this up at parties.

> **Status:** version 0.7, early and experimental. It boots, it loads models, it answers
> questions. Occasionally it answers them *correctly*. Rough edges are
> included free of charge. Issues and pull requests are very welcome;
> complaints about the jokes will be read aloud to the board, which has
> feelings now.

---

## Features

- **Boots straight into an LLM server.** [llama.cpp](https://github.com/ggml-org/llama.cpp)'s
  `llama-server` on the Vulkan backend: `/v1/chat/completions`, `/v1/models`
  and friends, plus an optional web chat UI for when you want to talk to it
  like a person instead of like a `curl` command.
- **Two more engines for the models that deserve them.**
  [QuarkStar](https://github.com/Ninnix/q36) (`q36-server`) is a small C
  engine for a handful of models, Qwen3.6-35B-A3B, Qwen3.8-27B, the 50 GB
  Qwen3.8 Flash Next (streamed from disk) and Inkling 2 Mini, tuned on this
  very board. [PreonStar](https://github.com/Trecto34/PreonStar)
  (`p36-server`) is its fork with even more BC-250 tuning and the fastest
  Inkling 2 Mini path around (its project measured ~84 tokens/s on one
  board, against ~47 for llama.cpp). Both bring speculative decoding, SSD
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
- **An admin web page** on port 8081, for the days SSH feels like effort:
  - VRAM and GTT usage in MiB (because "about 14 GB" is not a memory plan),
    temperature, compute units, free RAM, uptime
  - profiles: activate, edit, delete, or create new ones with the same
    options, advice and memory estimate as `moraine-setup`
  - a **model loading progress bar** with throughput and time left, whether
    the load was started from the page, from `moraine-setup` or at boot
  - **system settings**: 24/40 CU mode and per-WGP masking, governor
    frequency/voltage points and thermal limits, GTT pool, password,
    benchmark and drive speed test. Everything `moraine-setup` can do, minus
    the parts that need a terminal (`amdgpu_top`)
  - **downloads & uploads**: a Hugging Face browser (search GGUF
    repositories, see every quant with its size), a **download-from-URL**
    box that takes any file (models, projectors, LoRAs, the ISO you forgot)
    into the folder you pick (`/models`, its subfolders, writable drives,
    or a new folder), and an **uploader** that streams files from your
    browser to disk in 32 MiB slices, so a 20 GB GGUF doesn't need 20 GB of
    patience from a web server that was written to fit on a floppy. All with
    progress bars, speed and time left. Downloads run on the box with
    busybox `wget` (~1-2 MB of RAM, resumable, with a Retry button), split
    models included, gated models with an optional token that is only ever
    sent to huggingface.co. GGUF files that llama.cpp can't load are
    rejected from `/models` instead of cluttering the model picker
  - **themes**: ten of them (from polite light to green-phosphor terminal
    and high contrast), plus your own colours, font, text size, corner
    radius and page width, with a live preview. Saved on the box, so every
    browser gets the same look
  - start/stop, start-at-boot, the llama-server log, and a reboot button

  It's busybox `httpd` plus shell scripts, idling at a few hundred KB of RAM,
  because the alternative was a Python web framework and we've all seen what
  those eat. Log in with `root` and the root password. GPU clock and power
  are deliberately absent: this board reports them wrong in 8-core mode, and
  a wrong number is worse than no number.
- **`moraine-setup`: menus instead of config files.** Because nobody's first
  instinct at 11 p.m. is to hand-edit `/etc/conf.d`.
  - a model picker that finds `.gguf` files in `/models` and on USB drives,
    with a folder browser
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
- **Designed to survive your ambition.** Tried a 70B model "just to see"? We
  saw you coming.
  - A pre-flight check refuses models bigger than GPU memory before they try.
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
   [Releases](../../releases) and verify, because trust is earned, not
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
4. **Boot** the BC-250 from the stick (UEFI). On first boot the root partition
   stretches to fill the whole drive, like a cat on a warm bed.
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
| Base system | Alpine Linux 3.24 (musl, busybox, OpenRC, dropbear) |
| Kernel | Alpine `linux-lts` 6.18.65 + `amdgpu` rebuilt with the [BC-250 40 CU unlock patch](https://github.com/duggasco/bc250-40cu-unlock) |
| GPU driver | Mesa 26.3.1 (mainline), RADV only, built without LLVM |
| Inference | llama.cpp b12782 (mainline), Vulkan backend, statically linked `llama-server` / `llama-bench` |
| Second engine | [QuarkStar](https://github.com/Ninnix/q36) (commit `7963ac4`), Vulkan, `q36-server` / `q36-bench`, for Qwen3.6-35B-A3B, Qwen3.8-27B, Qwen3.8 Flash Next and Inkling 2 Mini |
| Third engine | [PreonStar](https://github.com/Trecto34/PreonStar) (commit `f05b651`), Vulkan, `p36-server` / `p36-bench`, for Qwen3.6-35B-A3B (and finetunes), Qwen3.8-27B and Inkling 2 Mini |
| Vocabulary pruning | `moraine-prune-vocab`, a C port of [ASCII-Condensed-prune-tools](https://github.com/bsaleh03/ASCII-Condensed-prune-tools) |
| GPU governor | [cyan-skillfish-governor](https://github.com/filippor/cyan-skillfish-governor/tree/smu), `smu` branch (commit `34cea69`), fixed at the stock 1500 MHz |
| Monitoring | [amdgpu_top](https://github.com/Umio-Yasuno/amdgpu_top) (from Alpine edge/testing) |
| Firmware | `linux-firmware-amdgpu`, `linux-firmware-rtl_nic`, and absolutely nothing else |

Everything is a regular Alpine package, built from source with `abuild` and
signed. The image carries its own package repository, so `apk` works like it
does anywhere else. Alpine edge/testing is enabled as a *tagged* repo
(`apk add foo@testing`): the shiny packages are within reach, but they only
come in when you invite them by name, like vampires.

## When the model doesn't fit

It happens to the best of us. Your options, sorted from "calm" to "it's
3 a.m. and the fans sound like a jet":

- **At boot:** press **D** on the console progress bar. It cancels the load
  and stops it trying again at every boot like an optimistic toddler.
- **In `moraine-setup`:** "LLM server: RUNNING – stop it and unload the
  model" once it's up, or set "Start LLM server at boot" to no.
- **Over SSH:** `moraine-llama-cancel`. It works even while the service is
  halfway through starting, when a polite `rc-service stop` would just stand
  there saying "it's starting, please wait". Add `--disable` to stop it
  starting at boot.
- **From another computer, when the box is having a moment:** put an empty
  file named `skip-llama` in the boot partition's `moraine/` folder. The next
  boot skips the server once, and you can go pick a smaller model with your
  dignity mostly intact.

## Building from source

Any x86_64 Linux host with root (or a privileged container) can build the
image. All the work happens inside an Alpine builder chroot under `work/`,
so your host only needs `sh`, `curl`, `tar`, `mount` and `chroot`, and stays
as tidy as it was before. Tidier, probably, than your desk.

```sh
git clone https://github.com/<user>/moraine.git
cd moraine
$EDITOR config.env          # optional: hostname, password, keys, defaults
sudo ./build.sh             # builder -> packages -> rootfs -> image
# output: work/out/moraine.img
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
  moraine-base/                 GTT sizing, first-boot growth, boot-partition import,
                                llama-server service, load progress, UKI tooling, status
  moraine-setup/                  menu-driven setup tool + GGUF metadata reader
  bc250-amdgpu-40cu/            patched amdgpu.ko, pinned to the linux-lts version
  cyan-skillfish-governor-smu/  GPU governor + service + config
  llama-cpp-vulkan/             llama.cpp server/bench
  mesa-radv-minimal/            RADV-only Mesa
```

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
  of the same models may be turned away at the door. They have no API keys,
  so anyone on your network can use such a profile's API. Their
  compute-buffer estimates in Moraine are rough figures; the "context
  buffers" line in the log is the real one. PreonStar is new in 0.7 and has
  not run on Moraine hardware yet.
- **Pruned vocabularies are for the scripts they kept.** A model pruned to
  "english" can still read and write other characters byte by byte, but it
  was never trained to, and output quality there drops. Nobody has
  published benchmark numbers for pruned models yet; compare the original
  and the pruned file on your own prompts before deleting anything.
- **SSD streaming wants an SSD.** Qwen3.6 Q4 and Flash Next read the model
  from disk while generating. From an NVMe drive that is "modest"; from a
  USB stick it is geological. Keep those models on the fastest disk you
  have, and keep both Flash Next parts together.

## Acknowledgements

Moraine is mostly other people's excellent work, arranged with enthusiasm:

- [Alpine Linux](https://alpinelinux.org), the base system and build tooling
- [llama.cpp](https://github.com/ggml-org/llama.cpp) and [Mesa](https://mesa3d.org)
- [Ninnix/q36](https://github.com/Ninnix/q36) (QuarkStar), itself a port of
  antirez's [DwarfStar](https://github.com/antirez/ds4)
- [filippor/cyan-skillfish-governor](https://github.com/filippor/cyan-skillfish-governor/tree/smu), the SMU-based GPU governor
- [duggasco/bc250-40cu-unlock](https://github.com/duggasco/bc250-40cu-unlock), the 40 CU `amdgpu` patch
- [WinnieLV/bc250-cu-live-manager](https://github.com/WinnieLV/bc250-cu-live-manager), the live CU/WGP routing research
- [Umio-Yasuno/amdgpu_top](https://github.com/Umio-Yasuno/amdgpu_top)
- The BC-250 community documentation, e.g.
  [mothenjoyer69/bc250-documentation](https://github.com/mothenjoyer69/bc250-documentation)

## License

The build scripts, setup tools and service files in this repository are
licensed under the terms in [LICENSE](LICENSE). Every packaged component
keeps its own upstream license (GPL-2.0 for the kernel module, MIT for Mesa
and llama.cpp, and so on).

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
