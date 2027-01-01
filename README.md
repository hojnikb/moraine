<h1 align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/moraine-logo-dark.png">
    <img src="assets/moraine-logo-light.png" alt="Moraine" width="600">
  </picture>
</h1>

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

> **Status:** version 1.1, and still experimental. It boots, it loads
> models, it answers questions. Occasionally it answers them *correctly*.
> Rough edges are included free of charge.
> [Issues](https://github.com/hojnikb/moraine/issues) and pull requests are
> very welcome; complaints about the jokes will be read aloud to the board,
> which has feelings now.

**[Download the latest release](https://github.com/hojnikb/moraine/releases/latest)**

| Getting started | Using it | Reference |
|---|---|---|
| [What you need](#what-you-need) | [Features](#features) | [What's new](#whats-new) and the [changelog](CHANGELOG.md) |
| [Quick start](#quick-start) | [40 compute units, clocks and heat](#40-compute-units-clocks-and-heat) | [What's inside](#whats-inside) |
| [Finding your way around](#finding-your-way-around) | [Updates](#updates) | [Building from source](#building-from-source) |
| [Which model, which engine?](#which-model-which-engine) | [When something misbehaves](#when-something-misbehaves) | [Acknowledgements](#acknowledgements) |
| [Where the memory goes](#where-the-memory-goes) | [Accounts and security](#accounts-and-security) | [License](#license) and [disclaimer](#disclaimer-an-ai-built-this) |
| [Network](#network) | [Good to know](#good-to-know) | |

---

## What you need

| | |
|---|---|
| Board | AMD BC-250 (ASRock mining board, "Cyan Skillfish" / gfx1013 APU) |
| Firmware | UEFI boot. A small BIOS VRAM split (e.g. 512 MB) leaves the most memory for models |
| Storage | USB stick (use a USB 3.0 port, unless waiting is your hobby) or the M.2 slot |
| Network | Onboard gigabit Ethernet (RTL8168H). DHCP, or a [fixed address](#network) |
| Display | Optional. Plug into DisplayPort to watch it boot, or trust it |
| Power and cooling | A proper PSU and a fan that means business |

The board draws well over 150 W with all 40 CUs busy. It grew up in a mining
rack with industrial airflow and a hearing-protection policy, not on a
bookshelf.

## Quick start

1. **Download** `moraine.img.xz` and `SHA256SUMS` from
   [Releases](https://github.com/hojnikb/moraine/releases/latest) and verify,
   because trust is earned, not downloaded:

   ```sh
   sha256sum -c SHA256SUMS --ignore-missing
   ```

   (`moraine-root.img.xz` is for updates. You don't need it here.)

2. **Flash** it to a USB stick or an M.2 drive. Everything on it goes away
   forever:

   ```sh
   xz -dc moraine.img.xz | sudo dd of=/dev/sdX bs=4M conv=fsync status=progress
   ```

   Check `sdX` twice. `dd` is known as "disk destroyer" in many households,
   has no undo button, and holds grudges. balenaEtcher, or Rufus in *DD mode*,
   also work.

3. *(Optional)* **Prepare the login.** Open the small FAT partition `MORAINE`
   and add SSH keys (`moraine/authorized_keys`) or a password
   (`moraine/password`).

4. **Boot** the BC-250 from it (UEFI). On first boot the data partition
   stretches to fill the whole drive, like a cat on a warm bed, leaving room
   at the end for the second system slot that updates go into.

5. **Log in** as `moraine` / `moraine`, on the console, over SSH or on the
   admin page. The console shows the box's IP address. Yes, really. No, it's
   not staying that way: the setup tool nags you to change it immediately, and
   then offers the wizard. The admin page doesn't even nag. It just won't let
   you in any further.

6. **Get a model and create a profile.** Two ways, same result:
   - in a browser: `http://<box>:8081/`, page *Models*, then *New profile*
   - in a terminal: `moraine-setup`, *Models*, then *New profile*

   Not sure which model? [There is a table for that](#which-model-which-engine).
   Already have one? Upload it on the admin page or copy it over (`/models`
   is writable by every user):

   ```sh
   scp model.gguf moraine@moraine:/models/
   ssh -t moraine@moraine moraine-setup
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

## Finding your way around

`<box>` is the board's IP address, or its hostname (`moraine`) if your router
plays along.

| Where | What |
|---|---|
| `http://<box>:8080/v1` | The API, OpenAI-compatible |
| `http://<box>:8080/` | llama.cpp's chat page, if you switch it on in the profile |
| `http://<box>:8080/ui` | llama-swap's page, in [swap mode](#model-profiles-and-swap-mode) |
| `http://<box>:8081/` | The admin page. Same user and password as everywhere |
| `ssh moraine@<box>` | A shell, for people who prefer their buttons typed |

| Command | What it does |
|---|---|
| `moraine-setup` | Everything, in menus: models, profiles, server, drives, hardware, updates |
| `moraine-status` | Memory, GPU state, storage link speed and server health on one screen, for when you want to know what it's doing without asking it and getting a 400-word answer |
| `moraine-llama-cancel` | Stops a model that is loading or running |
| `moraine-drives list` | Other disks: what is mounted, and whether it's writable |
| `moraine-update check` | Looks for a new release ([more](#updates)) |
| `moraine-engine status` | Which engine versions run, and which are newer ([more](#newer-engines-between-releases)) |
| `moraine-net show` | Address, gateway and DNS, and how to change them ([more](#network)) |
| `moraine-gputest`, `moraine-gpu-report` | GPU trouble? [Start here](#gpu-errors-crashes-wrong-output) |

`moraine` is a normal user. Whatever needs root asks for your password (once
in a while, not every time): `moraine-setup` does so by itself, for anything
else there is `doas`, which is `sudo` after a diet. `su` works too, if you
like it old-fashioned. More in
[Accounts and security](#accounts-and-security).

| Files | Where |
|---|---|
| Models | `/models` |
| Profiles and settings | `/etc/moraine` |
| Server log | `/var/log/llama-server.log` |
| Other drives | `/media/NAME` |

## Which model, which engine?

Moraine carries four inference engines, because no single one is best at
everything on this board. You choose per profile, and the wizard only offers
engines that can run the model you picked. **For any ordinary GGUF, stay with
llama.cpp**, the default.

| Engine | Use it for |
|---|---|
| [llama.cpp](https://github.com/ggml-org/llama.cpp) | Everything that fits in memory. Straight from upstream |
| [llama.cpp-bc250](https://github.com/hojnikb/llama.cpp-bc250) | Mixture-of-experts models several times bigger than the memory (**NVMe mode**). Picked by itself when a model needs it |
| [QuarkStar](https://github.com/Ninnix/q36) | A handful of models, tuned on this very board |
| [PreonStar](https://github.com/Trecto34/PreonStar) | QuarkStar's fork with even more BC-250 tuning and its own weight format, BCQ |

These models are one click away in the download lists (*Models* on the admin
page and in `moraine-setup`):

| Model | Engine | Download | Speed | Drive |
|---|---|---|---|---|
| **Qwen4-35B-A3B** (BCQ) | PreonStar | 26 GB | ~105 tokens/s, ~150 with speculative decoding | NVMe: reads an 11 GB table while it runs |
| **Inkling 2 Mini** | PreonStar | 11-14 GB | ~84 tokens/s (llama.cpp: ~47) | Any |
| **Muse Glimmer 1.5 30B** | QuarkStar, llama.cpp, PreonStar (BCQ) | 13-15 GB | ~24 tokens/s, ~32 with its draft head (QuarkStar) | Any |
| **Qwen3.8-27B** | QuarkStar, PreonStar | 10-12 GB | - | Any |
| **Qwen3.6-35B-A3B** (Q2) | QuarkStar, PreonStar | 12 GB | - | Any |
| **NemoChonk-Nano 95B** | llama.cpp-bc250 | 41-53 GB | up to 28 tokens/s | NVMe, really |
| **Qwen3.8 Flash Next 125B** | llama.cpp-bc250 | 68-84 GB | ~16 tokens/s | NVMe, really |

Speeds are the engine projects' own measurements on a BC-250, with their
fastest settings and files. Yours will differ. Running from a USB stick?
Start with Inkling 2 Mini. Got an NVMe drive? Start with Qwen4.

28 tokens/s from a 95B model on a mining board is not a typo; it surprised us
too. (That one had a second copy of the model on a USB drive, read alongside
the first, and the `balanced` preset.)

## Where the memory goes

The board has 16 GB, shared by the system and the GPU.

- **The BIOS split** takes a fixed part as VRAM. Keep it small.
- **The GPU pool sizes itself.** At boot, before the GPU driver has even had
  its coffee, the GTT pool (system RAM the GPU may borrow) is set to "all of
  it, minus a small reserve so Linux can still breathe" (1 GB). It works with
  whatever VRAM split your BIOS picked, including the ones you picked at
  2 a.m.
- **A model needs** its weights + KV cache (grows with the context length) +
  compute buffers. The wizard and the profile editor add these up for you
  before anything loads.

**Doesn't fit?** In this order: a shorter context, a smaller KV cache type, a
smaller quant, a [pruned vocabulary](#getting-models). And if it's a
mixture-of-experts model, NVMe mode.

## Features

### The server

- **Boots straight into an LLM server.** It serves `/v1/chat/completions`,
  `/v1/models` and friends over Vulkan, plus an optional web chat UI for when
  you want to talk to it like a person instead of like a `curl` command.
- **Models that don't fit, fit.** In NVMe mode the experts of a big
  mixture-of-experts model stay on the drive and are called up into a GPU
  expert cache when a token needs them.
- **Two more engines for the models that deserve them.** QuarkStar and PreonStar bring
  speculative decoding, SSD streaming for models bigger than memory, a disk
  KV cache for coding agents, and an Anthropic-compatible `/v1/messages` next
  to the OpenAI API. Everything else (progress bar, cancel, start at boot,
  the admin page) works the same.
- **A loading bar that tells the truth.** Real read throughput and time left,
  at boot and in the setup tool. If it says three minutes, it's because your
  USB stick is slow, not because the bar is emotionally unavailable. At boot,
  press **D** to give up gracefully and stop it trying again.
- **Designed to survive your ambition.** Big plans are welcome here. A
  pre-flight check does the memory math before anything loads, and
  llama-server volunteers as first victim for the out-of-memory killer, so
  SSH lives to tell the tale.

### Model profiles and swap mode

- **Every model gets a named profile** holding all of its settings. Switching
  from "the big smart one" to "the small fast one" is two keypresses in
  `moraine-setup` instead of a sticky note of command-line flags. Profiles
  can be edited, copied, renamed and deleted; the active one starts at boot,
  unless you turn *Start at boot* off.
- **Or all of them at once, one at a time.** In swap mode
  [llama-swap](https://github.com/mostlygeek/llama-swap) answers on the API
  port and every profile becomes a model name. Ask for `qwen4-bcq` and it
  starts PreonStar with that profile; ask for `coder` next and it stops
  PreonStar and starts llama.cpp with the coder profile. Clients pick the
  model, the board does the juggling. Turn it on in `moraine-setup`, *LLM
  server*, *Serve*, or on the admin page.

### Getting models

- **Download on the board**, from the admin page or the console: search
  Hugging Face, pick a quant from a list with sizes, take one from the
  recommended lists, or paste any URL. Downloads run in the background,
  resume after a failure and fetch split models whole. Start one on the
  console, watch it on the admin page. A Hugging Face token for gated models
  only ever goes to huggingface.co.
- **Every disk in the box joins in.** Other drives are mounted by themselves,
  at boot and when you plug them in: read-only, until you say otherwise.
  Moraine then goes looking for models on all of them, however deep they are
  buried, and knows its way around LM Studio, Ollama and Hugging Face cache
  folders. Run a model from where it is, or copy it over.
- **Deleting is a button, too.** It shows what goes and which profiles use it,
  and asks first. Models that Ollama or a Hugging Face cache looks after are
  left to their owners.
- **Vocabulary pruning.** Most of a modern vocabulary is scripts you'll never
  type. `moraine-prune-vocab` writes a copy of a model that keeps only
  English (or Latin-script) tokens: no requantization, every surviving row
  and every other tensor bit-identical, checked when done. On Qwen3.8-27B
  that is about half the vocabulary and ~360-400 MiB of GPU memory, which
  buys 11-20K more tokens of context.

### The admin page

On port 8081, for the days SSH feels like effort:

| Page | What's there |
|---|---|
| **Dashboard** | Server state, API address, GPU memory, temperature, RAM, disk, and your profiles. Loading a model shows a progress bar with throughput and time left |
| **Models** | Everything found on every drive, downloads, Hugging Face search, upload from the browser, vocabulary pruning, deleting |
| **Drives** | What is plugged in, how full it is, and whether Moraine may write to it |
| **Hardware** | Compute units, clocks and thermal limits, the GPU memory pool, GPU test and report, benchmark, drive speed test |
| **System** | Updates, appearance, password, reboot |

- **A profile editor** with the same options, advice and memory estimate as
  `moraine-setup`.
- **Sixteen themes**, from polite (Porcelain, Obsidian) to scenic (Aurora,
  Alpenglow, Glacier) to 1986 (Night shift). They are drawn entirely by your
  browser from one 22 KB style sheet, so the board spends nothing on looking
  good. Fonts, colours, sizes and corners can be tuned with a live preview.
- **Behind a proper door.** You sign in, you can sign out, and after a few
  wrong passwords it takes longer and longer to answer, as any sensible person
  would.
- **Practically free.** It's busybox `httpd` plus shell scripts, idling at a
  few hundred KB of RAM, because the alternative was a Python web framework
  and we've all seen what those eat.
- **GPU clock and power are deliberately absent**: this board reports them
  wrong in 8-core mode, and a wrong number is worse than no number.

### `moraine-setup`: menus instead of config files

Because nobody's first instinct at 11 p.m. is to hand-edit `/etc/conf.d`.

- **Memory math done for you**, read straight from the GGUF metadata. It
  understands GQA, sliding-window, hybrid (Qwen3-Next style) and MLA models,
  so it won't have a panic attack over KV cache that doesn't exist.
- **The settings people change**: KV cache precision (including QuarkStar's
  hybrid layout, for the models that have one), context length,
  micro-batch, slots, flash attention, reasoning on/off, vision projector,
  web UI.
- **Two dozen advanced llama.cpp options** (unload when idle, MoE experts on
  the CPU, sampling defaults, thinking budget, ...), each with a plain-language
  explanation and what it does to GPU memory, because `--swa-full` is not
  self-explanatory and never will be.
- **Downloads that don't hold you hostage**: press `B` to wander off while one
  keeps going in the background, or `C` to call it off.
- **A GPU monitor** (`amdgpu_top`) for staring at numbers while pretending to
  work.

### The system underneath

- **An operating system on a strict diet.** musl, busybox, OpenRC. No udev
  daemon, no dbus, no journald, no NetworkManager, no forty-seven services
  negotiating with each other at boot. Mesa is built RADV-only: no LLVM, no
  OpenGL, no X11, no Wayland. A headless box that serves tokens has no reason
  to know what a window is, and we intend to keep it that way. `/tmp` lives on
  disk and there is no swap. RAM is for models. RAM has always been for
  models.
- **Kernel on a diet too.** About 137 MiB the kernel would normally set aside
  is handed back: a 64 MiB DMA bounce buffer this board barely uses shrinks to
  16 MiB, DRAM-less NVMe drives don't get to borrow 64 MiB of RAM as cache, a
  memory-debugging sampler is switched off, and file and network hash tables
  are sized for an appliance instead of a file server. (Building your own
  image? `MEM_SAVE="no"` in `config.env` brings back the defaults.)
- **Configurable from literally any computer.** The boot partition is plain
  FAT32, the one filesystem every operating system has agreed to tolerate.
  Drop `authorized_keys`, a `password` or a `llama-server.conf` into its
  `moraine/` folder from Windows, macOS or Linux before first boot.
- **No bootloader.** Kernel, initramfs and command line are one Unified Kernel
  Image loaded directly by the UEFI firmware. No menu, no timeout, no five
  seconds of staring at a list with one entry on it.
- **A quiet boot.** Kernel chatter stays in `dmesg` instead of on your screen,
  including this chip's habit of announcing, once per CPU core, that its
  RDSEED instruction can't be trusted. We heard you the first time.
- **nano included,** for people who have a life outside `vi`.

### The login prompt, which got out of hand

- **It tells you where it lives.** Hostname, IP address, API and admin URLs
  right on the console, updated whenever DHCP hands out a new lease. No more
  `nmap`-ing your own network to find the thing.
- **It has opinions.** Type the wrong password on the console and it insults
  you, politely but firmly, before letting you try again.
- **It has a sense of humour.** Every boot picks a fresh quip for the console
  login prompt and the SSH banner, from a hand-picked list of things a retired
  mining board might say. Edit `/usr/share/moraine/quips.txt` to write your
  own.

## 40 compute units, clocks and heat

**24 compute units by default, 40 if your board has them.** The chip has 40
CUs, 16 of them switched off at the factory, like a sports car sold with the
back seats bolted shut. Moraine ships with the seats bolted, because some
boards had them removed for a reason. A patched `amdgpu` module can unbolt
them:

1. `moraine-setup`, *GPU and memory*, *Compute units*, enable 40 CU mode (or
   *Hardware* on the admin page). Reboot.
2. Run the GPU test from the same place: 10 minutes to begin with, an hour
   before you trust it. It compares the GPU's results with the CPU's, so a
   weak unit shows up as wrong numbers before anything crashes.
3. If a few of the unlocked units turn out to be duds, mask those WGPs from
   the same menu and never speak of it again.

> [!WARNING]
> 40 CU mode runs the chip beyond its factory configuration: more heat, more
> power, and not every board has 40 healthy units.

**A GPU governor with work-life balance.** The SMU-based
[cyan-skillfish-governor](https://github.com/filippor/cyan-skillfish-governor/tree/smu)
raises clocks when there's work and lowers them when there isn't, which is
more than can be said for most of us. Out of the box its range is one point,
so it holds the board's stock 1500 MHz, the same as a board with no governor
at all, and only slows down when the chip passes 85 °C. Give it more points (and a wider range) from a menu and it
starts scaling; take them away and it goes back to being very calm.

Clocks stay at the stock 1500 MHz by default, because 2 GHz on 40 CUs turns
the heatsink into a cooking surface.

> [!CAUTION]
> Custom voltage points can damage hardware. The setup tool checks ranges and
> warns above 1000 mV, but it's a menu, not a parent. That part's on you.

## Updates

No reflashing: **admin page, *System*** or **`moraine-setup`, *System*,
*System update***. Check, install, reboot.

There are two system slots. An update downloads the next release from
[GitHub](https://github.com/hojnikb/moraine/releases) into the slot that isn't
running, checks it, and boots it once. The running system is never written by
an update; the slots take turns. If the new one doesn't come up, power-cycle
and you're back where you were; if its kernel crashes, the board does that by
itself after 30 seconds.

**What survives an update:**

- models, `/home` and downloads (they're on the data partition, which updates
  never touch)
- profiles, themes, drive and server settings, network, SSH, passwords and
  user accounts
- CU, governor and memory settings, and your own `/etc/fstab` lines
- `/root`, if it is smaller than 256 MiB

**What doesn't:** packages you added with `apk`. Install them again, or put
them in `EXTRA_PACKAGES` and build your own image.

On the command line:

```sh
moraine-update check
moraine-update install    # runs in the background
moraine-update status     # shows the progress
moraine-update rollback   # boot the other slot next
moraine-update log
```

**Coming from 0.8 or older?** Those disks have a different layout: flash once
more, and copy `/etc/moraine` and your models off first. From 0.9 on, updates
do it.

### Newer engines, between releases

llama.cpp publishes a new version every few hours, QuarkStar and PreonStar
every other day, and Moraine when somebody has had enough coffee. So the
engines can be updated on their own: ***System* → *Engines*** on the admin page
or in `moraine-setup`.

- **GitHub builds them every night**, from the projects' latest versions, with
  the recipes in this repository, and publishes what starts and still knows
  every option Moraine uses. A pack is 2 to 15 MB.
- **Nothing installs itself.** You look for newer ones, you pick, you press the
  button.
- **The board has the last word.** If a model runs on that engine, it is loaded
  again and has to answer a question. If it doesn't, the version from before is
  put back, and Moraine tells you what went wrong.
- **There is always a way back**: to the version before, or to the engine that
  came with Moraine, which stays installed. When a Moraine update brings a
  newer one, that one takes over by itself.

What nobody checks for you: nobody has run last night's build on a BC-250. It may
be faster, or slower, or have opinions. If answers look odd after an update,
go back first and ask questions later.

```sh
moraine-engine check
moraine-engine update q36     # llama, bc250, q36 or p36
moraine-engine status
moraine-engine back q36       # the built-in one again ("back q36 previous": the one before)
```

How the packs are made, and signed: [engines/README.md](engines/README.md).

## Network

The board asks your router for an address (DHCP). If you would rather decide
yourself: `moraine-setup`, *System*, *Network*.

- **A fixed address**: address, gateway and DNS in one form. Moraine checks
  that they fit together and that nobody else on the network has the address.
- **Anything beyond that** (VLANs, bridges, a second network card) is asked for
  by Alpine's own `setup-interfaces`, in the same menu.
- **You can't lock yourself out.** After a change, log in at the new address
  and say that you want to keep it. If you don't within three minutes, or the
  board reboots first, the old settings come back. A typo costs you three
  minutes, not a trip to the cellar with a monitor under your arm.
- **The board's name** is changed there as well.

The same on the command line:

```sh
moraine-net show
moraine-net static 192.168.1.50/24 192.168.1.1 192.168.1.1   # address, gateway, DNS
moraine-net dhcp
moraine-net keep              # after logging in at the new address
moraine-net undo
```

The settings are ordinary Alpine ones, in `/etc/network/interfaces` and
`/etc/resolv.conf`. If you edit them by hand or run `doas setup-interfaces`
yourself, that works too, but without the safety net. Updates carry them over.
Wi-Fi is not included: neither the board nor the image has any.

## Accounts and security

| | |
|---|---|
| **`moraine`** | The user to log in with: SSH, console, admin page. Runs things as root with `doas` and its password |
| **`root`** | Same password. Works on the console and the admin page; over SSH only with a key (boards updated from 0.9.4 or older keep password logins for root, so nobody is locked out by an update) |
| **`llama`** | Runs the LLM server. Can read models and talk to the GPU |
| **`moraine-dl`** | Does downloads, uploads, copies and pruning. Can write to `/models` |
| **`moraine-web`** | Runs the web server of the admin page. Can ask to see the admin page, and is asked for the password like everybody else |

What still runs as root, because it has to: the GPU governor (it talks to the
chip's power controller), the GPU log, updates, and the parts of the setup tool
and admin page that change the system, once you have signed in.

**One password for everything.** Change it in `moraine-setup` (*System*), on
the admin page (*System*), or by putting a file named `password` in the boot
partition's `moraine/` folder. More people? `doas adduser NAME`, and
`doas addgroup NAME wheel` if they may administer the box. (Plain `passwd`
changes the password of the user who runs it and nobody else's, so `moraine`
and `root` would go separate ways.)

**Keep it on a network you trust.** The API and the admin page speak plain
HTTP, so somebody who can listen in on your network can read along. Don't
forward the ports to the internet. If you need to get in from outside, use a
VPN or an SSH tunnel:

```sh
ssh -L 8081:localhost:8081 -L 8080:localhost:8080 moraine@<box>
```

## When something misbehaves

### A model won't load, or won't stop

A wrong setting, a half-copied file, an experiment. Your options, sorted from
"calm" to "it's 3 a.m. and the fans sound like a jet":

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
  boot skips the server once, like nothing happened, and you can fix the
  profile with your dignity mostly intact.

Out of memory? See [Where the memory goes](#where-the-memory-goes).

### GPU errors, crashes, wrong output

1. **Read the report:** `moraine-gpu-report`, or *GPU report* in both menus.
   One page with settings, GPU errors, heat, the last reading before a freeze,
   and what stands out. The log behind it survives a crash.
2. **Run the test:** `moraine-gputest -t 600`, or *Test the GPU* in
   `moraine-setup`. It needs the GPU to itself, so stop the server first (the
   menus do that for you).
3. **Go back to 24 CUs** and the default clocks. If that fixes it, look for
   the bad unit and mask it.
4. **Still odd?** [Open an issue](https://github.com/hojnikb/moraine/issues)
   and paste the report. There is nothing private in it.

## Good to know

Short, important, mildly stern.

- **Default credentials** (`moraine` / `moraine`) exist so you can log in the
  first time. Change them. The internet is mostly made of people who didn't.
- **API keys are per profile.** llama.cpp and PreonStar take one; QuarkStar
  has none, so anyone on your network can use such a profile's API. Swap mode
  adds keys for all of them, but every profile's key opens every profile.
- **Memory estimates are estimates.** They're usually close. The server log
  has the real numbers and no sense of humour. For QuarkStar and PreonStar the
  estimates are rougher: look for the "context buffers" line.
- **NVMe mode wants the NVMe drive.** NemoChonk-Nano and Flash Next read
  experts for every token. Give them the M.2 slot; from a USB stick alone they
  are a lot slower. A second copy on a USB drive helps (put it in a `models`
  folder there; it is read alongside the main one).
- **SSD streaming wants an SSD.** The same goes for Qwen4, which reads its
  n-gram table for every token, and for QuarkStar's streamed models. From an
  NVMe drive that is "modest"; from a USB stick it is geological. Keep the
  parts of a split model together.
- **Swap mode switches by loading.** Asking for another profile unloads the
  running one and loads the new one: seconds for a small model on NVMe,
  minutes for a big one from USB. Clients with short timeouts may give up
  during a switch.
- **QuarkStar and PreonStar are alpha software** and deliberately narrow: they
  load their projects' release files of a few models, and other quants of the
  same models may be turned away at the door. If a profile misbehaves, try the
  same model on llama.cpp.
- **Pruned vocabularies are for the scripts they kept.** A model pruned to
  "english" can still read and write other characters byte by byte, but it was
  never trained to, and output quality there drops. Nobody has published
  benchmark numbers for pruned models yet; compare the original and the pruned
  file on your own prompts before deleting anything.
- **Other people's disks stay read-only** until you allow writing. Mounting an
  ext4 or NTFS disk that wasn't shut down cleanly can still replay its
  journal; *Unmount* on the Drives page leaves a disk alone for good.
- **Updates are young.** They have worked on a real BC-250, but whether a
  given firmware honours UEFI `BootNext` ("boot this once") is exactly the kind
  of thing only a board can say. If yours doesn't, Moraine replaces the default
  boot file and keeps the old one, which needs a hand at the firmware's boot
  menu if the new system doesn't start.

## What's new

**1.1.** The engines got their own bus and stopped waiting for Moraine's.

- **[Newer engines between releases](#newer-engines-between-releases).**
  GitHub builds the latest llama.cpp, QuarkStar and PreonStar every night. You
  install them with one click, and go back with another.
- **[Network settings](#network)** in `moraine-setup`: a fixed address, or
  anything `setup-interfaces` can do. A change that locks you out undoes itself.
- **`su` works.** It said "must be suid to work properly", and it was right.
- Newer llama.cpp, QuarkStar and PreonStar.

Coming from 0.9.4 or older? Then you are also getting
[0.9.5](CHANGELOG.md), the security release, and you want it.

The full story, and every release before it, is in the
[changelog](CHANGELOG.md).

## What's inside

| Component | Version / source |
|---|---|
| Base system | Alpine Linux 3.25.1 (musl, busybox, OpenRC, dropbear) |
| Kernel | Alpine `linux-lts` 7.3.11 + `amdgpu` rebuilt with Moraine's rebase of the [BC-250 40 CU unlock](https://github.com/duggasco/bc250-40cu-unlock) (WGP masks, checks and logging added) |
| GPU driver | Mesa 26.3.3, RADV only, built without LLVM |
| llama.cpp | [b13866](https://github.com/ggml-org/llama.cpp) (mainline), Vulkan: `llama-server`, `llama-bench` |
| llama.cpp-bc250 | [rev 42](https://github.com/hojnikb/llama.cpp-bc250) (llama.cpp b13666 + BC-250 patches: NVMe mode, fused Inkling ops): `llama-server-bc250`, `llama-bench-bc250` |
| QuarkStar | Commit [`b71aee3`](https://github.com/Ninnix/q36): `q36-server`, `q36-bench` |
| PreonStar | Commit [`199ad80`](https://github.com/Trecto34/PreonStar), AGPL-3.0-only: `p36-server`, `p36-bench` |
| Model swapping | [llama-swap](https://github.com/mostlygeek/llama-swap) v287 (upstream release binary) |
| Vocabulary pruning | `moraine-prune-vocab`, a C port of [ASCII-Condensed-prune-tools](https://github.com/bsaleh03/ASCII-Condensed-prune-tools) |
| GPU governor | [cyan-skillfish-governor](https://github.com/filippor/cyan-skillfish-governor/tree/smu), `smu` branch, commit `34cea69` + 3 patches |
| Monitoring | [amdgpu_top](https://github.com/Umio-Yasuno/amdgpu_top) (from Alpine edge/testing) |
| Firmware | `linux-firmware-amdgpu`, `linux-firmware-rtl_nic`, and absolutely nothing else |

Moraine's own parts are regular Alpine packages, built with `abuild` and
signed. The image carries their repository, so `apk` works like it does
anywhere else. Alpine edge/testing is enabled as a *tagged* repo
(`apk add foo@testing`): the shiny packages are within reach, but they only
come in when you invite them by name, like vampires.

**The disk**, from the front: the boot partition (`MORAINE`, FAT), system slot
`moraine-a`, the data partition `moraine-data` (`/data`: models, `/home`,
engine state, downloads) and, at the end, system slot `moraine-b`, made on the
first boot if the disk has room for it.

## Building from source

Any x86_64 Linux host with root (or a privileged container) can build the
image. All the work happens inside an Alpine builder chroot under `work/`,
so your host only needs `sh`, `curl`, `tar`, `mount` and `chroot`, and stays
as tidy as it was before. Tidier, probably, than your desk.

```sh
git clone https://github.com/hojnikb/moraine.git
cd moraine
$EDITOR config.env          # optional: hostname, password, keys, defaults
sudo ./build.sh             # work/out/moraine.img, moraine-root.img
sudo ./build.sh release     # work/out/release: both as .xz, and SHA256SUMS
```

To update the engines first: `./engines/bump llama` (or `bc250`, `q36`, `p36`)
points the recipe at the latest version.

Individual stages: `./build.sh packages [pkg...]`, `rootfs`, `image`,
`shell` (enter the builder chroot), `clean`. Mesa, llama.cpp and the `amdgpu`
module are the slow builds. Now is a good time to make coffee. Possibly
dinner. llama.cpp generates its Vulkan shaders one by one and would like you
to meet each of them personally.

Personal settings go into `config.local`: it is read after `config.env` and
ignored by git.

<details>
<summary><b>What is where in this repository</b></summary>

```
config.env                      build settings (config.local overrides)
build.sh                        builder / packages / rootfs / image
engines/                        engine packs: what to build, publishing, signing
.github/workflows/engines.yml   builds them every night
overlay/                        static files copied into the rootfs
packages/
  moraine-base/                 GTT sizing, first-boot disk layout, boot-partition import,
                                llama-server service, load progress, UKI tooling, status,
                                moraine-update (A/B system updates), moraine-drives
                                (other disks), GPU log and report
  moraine-setup/                menu-driven setup tool, downloader, model search,
                                GGUF metadata reader, vocabulary pruner
  moraine-admin/                web admin page (busybox httpd CGI, ui.css with the themes)
  moraine-gputest/              GPU correctness test (Vulkan compute)
  bc250-amdgpu-40cu/            patched amdgpu.ko, pinned to the linux-lts version
  cyan-skillfish-governor-smu/  GPU governor + service + config
  mesa-radv-minimal/            RADV-only Mesa
  llama-cpp-vulkan/             llama.cpp (mainline), the default engine
  llama-cpp-bc250/              llama.cpp-bc250 (upstream llama.cpp + the fork's patches)
  quarkstar/, preonstar/        the two small engines
  llama-swap/                   llama-swap (release binary), for swap mode
```

</details>

<details>
<summary><b>Pinned versions and checksums</b></summary>

The kernel module package is pinned to an exact `linux-lts` version, so
`apk upgrade` can't swap the kernel out from under the patched `amdgpu` and
quietly demote you back to 24 CUs. `build.sh` refuses to build if the pin
doesn't match Alpine's current kernel, and tells you exactly which number to
bump, like a very specific parrot.

Packages built from GitHub source archives (llama.cpp, llama.cpp-bc250 and
Shaderc, QuarkStar, PreonStar, the governor) ship with empty `sha512sums`: the
first build computes them and writes them back into `packages/*/APKBUILD`, so
review and commit them if you want later builds pinned. The kernel, Mesa and
llama-swap tarballs are pinned to checksums verified against their upstream
releases.

`EXTRA_CA_BUNDLE` in `config.local` adds a CA certificate for builds behind a
TLS-inspecting proxy.

</details>

<details>
<summary><b>Publishing your own (signed) releases</b></summary>

A release that boards can install carries three files: `moraine.img.xz` (new
installs), `moraine-root.img.xz` (the system slot, what updates write) and
`SHA256SUMS` covering both. `./build.sh release` makes all three. Set
`UPDATE_REPO` in your configuration to the repository your boards should look
at.

To sign them, set `RELEASE_SIGNING_KEY` (an RSA or EC private key in PEM, best
in `config.local`, never in the repository) and build. The image then carries
the public key and installs only updates whose `SHA256SUMS` comes with a valid
`SHA256SUMS.sig`, which `./build.sh release` writes. Keep the key safe: boards
built with it will refuse releases signed by anything else.

</details>

## Acknowledgements

Moraine is mostly other people's excellent work, arranged with enthusiasm:

**The system**
- [Alpine Linux](https://alpinelinux.org), the base system and build tooling
- [Mesa](https://mesa3d.org), the Vulkan driver
- [Umio-Yasuno/amdgpu_top](https://github.com/Umio-Yasuno/amdgpu_top)

**The engines**
- [llama.cpp](https://github.com/ggml-org/llama.cpp)
- [hojnikb/llama.cpp-bc250](https://github.com/hojnikb/llama.cpp-bc250), the BC-250 patches (NVMe mode, fused Inkling ops)
- [Ninnix/q36](https://github.com/Ninnix/q36) (QuarkStar), itself a port of
  antirez's [DwarfStar](https://github.com/antirez/ds4)
- Based on PreonStar by Trecto (Adan de Oliveira):
  https://github.com/Trecto34/PreonStar. BCQ quant format and quantizer by
  Trecto (Adan de Oliveira): https://github.com/Trecto34/bcq-quant
- [mostlygeek/llama-swap](https://github.com/mostlygeek/llama-swap)

**The BC-250 community**
- [filippor/cyan-skillfish-governor](https://github.com/filippor/cyan-skillfish-governor/tree/smu), the SMU-based GPU governor
- [duggasco/bc250-40cu-unlock](https://github.com/duggasco/bc250-40cu-unlock), the 40 CU `amdgpu` patch
- [WinnieLV/bc250-cu-live-manager](https://github.com/WinnieLV/bc250-cu-live-manager), the live CU/WGP routing research
- [MastaG/linux-cachyos-bc250](https://github.com/MastaG/linux-cachyos-bc250) and ForceConstant, WGP masks in all three registers
- [GonzaloLombardi/bc250-hub](https://github.com/GonzaloLombardi/bc250-hub), measurements of masking and undervolting
- The community documentation, e.g.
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

Moraine's build system, packages, scripts, setup tool, logo and this README
are the work of **Claude**, an AI model made by
[Anthropic](https://www.anthropic.com), in conversation with the project's
maintainer. The human decided what to build, tested the images on a real
BC-250, reported what broke, and asked for fixes until it stopped breaking.
The AI wrote the code and the jokes, so you know exactly who to blame for the
jokes.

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
