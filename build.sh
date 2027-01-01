#!/bin/sh
# Moraine: build a minimal Alpine-based LLM inference image for the AMD BC-250.
#
#   ./build.sh [all|builder|packages|rootfs|image|release|engine|shell|clean]
#
# Runs on any x86_64 Linux host as root (it uses chroot and bind mounts).
# Everything happens inside an Alpine builder chroot under ./work, so the host
# only needs sh, curl, tar, mount and chroot.
set -eu

HERE=${HERE:-$(cd "$(dirname "$0")" && pwd)}
. "$HERE/config.env"
# Optional local overrides (not tracked): same variables as config.env.
[ -f "$HERE/config.local" ] && . "$HERE/config.local"

WORK=${WORK:-$HERE/work}
B=$WORK/builder          # Alpine builder chroot
T=$B/target              # target rootfs (/target inside the builder)
OUT=$WORK/out

# Build order matters: nothing depends on another local package at build
# time, but keep the cheap ones first so failures show up early.
PKG_ORDER="moraine-base cyan-skillfish-governor-smu mesa-radv-minimal llama-cpp-vulkan llama-cpp-bc250 quarkstar preonstar llama-swap bc250-amdgpu-40cu moraine-gputest moraine-setup moraine-admin"

TARGET_PKGS="
	alpine-baselayout alpine-keys alpine-release apk-tools musl-utils
	busybox busybox-openrc busybox-mdev-openrc openrc kmod
	linux-lts linux-firmware-amdgpu linux-firmware-rtl_nic
	e2fsprogs dropbear dropbear-openrc ca-certificates-bundle efibootmgr jq
	moraine-base cyan-skillfish-governor-smu mesa-radv-minimal
	llama-cpp-vulkan llama-cpp-bc250 quarkstar preonstar llama-swap bc250-amdgpu-40cu moraine-gputest moraine-setup moraine-admin
	amdgpu_top@testing nano busybox-suid alpine-conf
	$EXTRA_PACKAGES
"

log() { printf '\n\033[1;32m==>\033[0m %s\n' "$*"; }
die() { printf 'build.sh: %s\n' "$*" >&2; exit 1; }

MOUNTS=""
bind_mount() { mkdir -p "$2"; mount --bind "$1" "$2"; MOUNTS="$2 $MOUNTS"; }
proc_mount() { mkdir -p "$1"; mount -t proc proc "$1"; MOUNTS="$1 $MOUNTS"; }
umount_all() {
	for m in $MOUNTS; do umount -l "$m" 2>/dev/null || :; done
	MOUNTS=""
}
trap umount_all EXIT INT TERM

# Run a command inside the target rootfs.
tchroot() {
	chroot "$T" /usr/bin/env -i HOME=/root TERM="${TERM:-dumb}" \
		PATH=/usr/sbin:/usr/bin:/sbin:/bin /bin/sh -c "$*"
}

# Run a command inside the builder with a clean environment.
bchroot() {
	chroot "$B" /usr/bin/env -i HOME=/root TERM="${TERM:-dumb}" \
		PATH=/usr/sbin:/usr/bin:/sbin:/bin JOBS="${JOBS:-$(nproc)}" \
		PACKAGER="moraine <moraine@localhost>" \
		/bin/sh -c "$*"
}

builder_mounts() {
	grep -qs " $B/proc " /proc/mounts || proc_mount "$B/proc"
	grep -qs " $B/dev " /proc/mounts || bind_mount /dev "$B/dev"
	grep -qs " $B/sys " /proc/mounts || bind_mount /sys "$B/sys"
	cp -L /etc/resolv.conf "$B/etc/resolv.conf"
}

# --------------------------------------------------------------------------
stage_builder() {
	log "Builder chroot ($ALPINE_BRANCH)"
	local base="$ALPINE_MIRROR/$ALPINE_BRANCH/releases/$ARCH"
	if [ ! -x "$B/sbin/apk" ]; then
		mkdir -p "$B"
		local rel
		rel=$(curl -fsSL "$base/latest-releases.yaml" |
			awk '/file: alpine-minirootfs-/ { print $2; exit }')
		[ -n "$rel" ] || die "could not find minirootfs in $base"
		curl -fsSL "$base/$rel" | tar -xz -C "$B"
		if [ -n "$EXTRA_CA_BUNDLE" ]; then
			cat "$EXTRA_CA_BUNDLE" >> "$B/etc/ssl/certs/ca-certificates.crt"
		fi
	fi
	printf '%s/%s/main\n%s/%s/community\n' \
		"$ALPINE_MIRROR" "$ALPINE_BRANCH" "$ALPINE_MIRROR" "$ALPINE_BRANCH" \
		> "$B/etc/apk/repositories"
	builder_mounts
	bchroot "apk update -q && apk upgrade -q && apk add -q alpine-sdk e2fsprogs dosfstools mtools sfdisk"
	# abuild keeps its key in ~/.abuild (Alpine <= 3.24) or ~/.config/abuild
	# (3.25 and later).
	if [ ! -f "$B/root/.abuild/abuild.conf" ] && [ ! -f "$B/root/.config/abuild/abuild.conf" ]; then
		rm -rf "$B/root/.abuild" "$B/root/.config/abuild"
		bchroot "abuild-keygen -a -n"
	fi
	bchroot "cp /root/.abuild/*.rsa.pub /root/.config/abuild/*.rsa.pub /etc/apk/keys/ 2>/dev/null; ls /etc/apk/keys/*moraine* >/dev/null"
	mkdir -p "$B/repo" "$B/build"
}

# --------------------------------------------------------------------------
check_kernel_pin() {
	local ab="$HERE/packages/bc250-amdgpu-40cu/APKBUILD" want have
	want="$(sed -n 's/^_kver=//p' "$ab")-r$(sed -n 's/^_krel=//p' "$ab")"
	have=$(bchroot "apk search -e -v linux-lts" | awk 'NR==1 { sub(/^linux-lts-/, "", $1); print $1 }')
	[ "$have" = "$want" ] || die "linux-lts in $ALPINE_BRANCH is '$have' but \
bc250-amdgpu-40cu targets '$want'. Bump _kver/_krel in $ab (and reset pkgrel)."
}

stage_packages() {
	builder_mounts
	local p src list="${*:-$PKG_ORDER}"
	case " $list " in *" bc250-amdgpu-40cu "*) check_kernel_pin ;; esac
	for p in $list; do
		[ -d "$HERE/packages/$p" ] || die "no such package: $p"
		log "Package: $p"
		src="$HERE/packages/$p"
		rm -rf "$B/build/$p"
		cp -r "$src" "$B/build/$p"
		# Local-only packages are re-summed every time. For packages with
		# downloads, the first build pins checksums back into the tree
		# (trust on first use) and later builds verify against them.
		if ! awk '/^source="/ { s = 1 } s { print } s && /"[[:space:]]*$/ && !/^source="$/ { exit }' \
				"$src/APKBUILD" | grep -q '://'; then
			bchroot "cd /build/$p && abuild -F checksum"
		elif grep -q '^sha512sums=""' "$src/APKBUILD"; then
			bchroot "cd /build/$p && abuild -F checksum"
			cp "$B/build/$p/APKBUILD" "$src/APKBUILD"
		fi
		bchroot "cd /build/$p && REPODEST=/repo abuild -F -r"
		# drop older versions: the repository goes into the image
		bchroot "cd /build/$p && REPODEST=/repo abuild -F cleanoldpkg" >/dev/null
	done
	ls -1 "$B/repo/build/$ARCH/"*.apk "$B/repo/build/noarch/"*.apk 2>/dev/null || :
}

# --------------------------------------------------------------------------
write_generated_config() {
	local kr

	# Branding (Alpine stays visible as the base).
	local alp
	alp=$(cat "$T/etc/alpine-release" 2>/dev/null)
	cat > "$T/etc/os-release" <<-EOF
		NAME="Moraine"
		ID=moraine
		ID_LIKE=alpine
		VERSION_ID=$MORAINE_VERSION
		PRETTY_NAME="Moraine $MORAINE_VERSION (Alpine Linux $alp)"
		HOME_URL="$MORAINE_URL"
	EOF
	printf '\nMoraine %s - LLM inference for the AMD BC-250 (Alpine Linux %s)\nKernel \\r on \\m (\\l)\n\n' \
		"$MORAINE_VERSION" "$alp" > "$T/etc/issue"
	cp "$T/etc/issue" "$T/etc/issue.net"   # replaced at boot by moraine-issue
	printf '\n  Moraine %s\n\n' \
		"$MORAINE_VERSION" > "$T/etc/motd"

	echo "$HOSTNAME" > "$T/etc/hostname"
	mkdir -p "$T/srv/models"   # abuild policy forbids packages owning /srv
	chmod 0777 "$T/srv/models"  # any user may read and write models
	[ -e "$T/models" ] || ln -s srv/models "$T/models"   # short path, same place
	printf '127.0.0.1\t%s localhost\n::1\t\tlocalhost\n' "$HOSTNAME" > "$T/etc/hosts"

	# Root and boot partitions are found by filesystem UUID, fresh for every
	# build: a label would match ANY Moraine disk in the box (a USB stick
	# booted with Moraine also on the NVMe drive would mount the NVMe root).
	# Two disks written from the same image still share them; the
	# moraine-diskid service sorts that out on the first boot.
	mkdir -p "$T/etc/moraine"
	ROOT_UUID=$(cat /proc/sys/kernel/random/uuid)
	ESP_VOLID=$(od -An -tx1 -N4 /dev/urandom | tr -d ' \n' | tr a-f A-F)
	ESP_UUID="$(echo "$ESP_VOLID" | cut -c1-4)-$(echo "$ESP_VOLID" | cut -c5-8)"
	DATA_UUID=$(cat /proc/sys/kernel/random/uuid)
	printf 'ROOT_UUID=%s\nESP_VOLID=%s\nESP_UUID=%s\nDATA_UUID=%s\nLAYOUT=ab\nVERSION=%s\n' \
		"$ROOT_UUID" "$ESP_VOLID" "$ESP_UUID" "$DATA_UUID" "$MORAINE_VERSION" > "$T/etc/moraine/image-ids"
	# /data: models and engine state, kept across system updates (the
	# moraine-data service binds its folders over /srv/models and
	# /var/lib/llama)
	mkdir -p "$T/data"
	cat > "$T/etc/fstab" <<-EOF
		UUID=$ROOT_UUID  /          ext4  rw,noatime,commit=60  0 1
		UUID=$DATA_UUID  /data      ext4  rw,noatime,commit=60  0 2
		UUID=$ESP_UUID  /boot/efi  vfat  noauto,umask=0077,utf8  0 2
	EOF
	printf 'UPDATE_REPO=%s\n' "${UPDATE_REPO:-hojnikb/moraine}" > "$T/etc/moraine/update.conf"
	# which engines this system comes with (moraine-engine compares)
	local e
	mkdir -p "$T/usr/share/moraine/engines"
	for e in llama bc250 q36 p36; do
		engine_info "$e" > "$T/usr/share/moraine/engines/$e.info" || die "no version for engine $e"
	done
	[ -f "$HERE/engines/key.pub.pem" ] && install -m644 "$HERE/engines/key.pub.pem" "$T/usr/share/moraine/engine-key.pem"
	# USB drives plugged in while running: mounted by moraine-drives
	sed -i 's#^\(sd\[a-z\].*\)\*/lib/mdev/persistent-storage#\1*/lib/mdev/moraine-storage#' "$T/etc/mdev.conf"
	grep -q '^sd.*moraine-storage' "$T/etc/mdev.conf" || die "/etc/mdev.conf: no sd line to hook"
	if [ -n "${RELEASE_SIGNING_KEY:-}" ]; then
		# releases are signed: the image only installs signed updates
		openssl pkey -in "$RELEASE_SIGNING_KEY" -pubout -out "$T/etc/moraine/update-key.pem" ||
			die "cannot read RELEASE_SIGNING_KEY"
	fi

	mkdir -p "$T/etc/kernel"
	# panic=30: a crashed kernel restarts by itself (after a failed trial
	# start of an update that means: back to the previous system)
	echo "root=UUID=$ROOT_UUID rootfstype=ext4 modules=ext4 rw quiet loglevel=0 nowatchdog panic=30 $( [ "${MEM_SAVE:-yes}" = yes ] && echo "$MEM_SAVE_ARGS") $CMDLINE_EXTRA" \
		| sed 's/ *$//' > "$T/etc/kernel/cmdline"

	cat > "$T/etc/conf.d/moraine-gtt" <<-EOF
		GTT_RESERVE_MB="$GTT_RESERVE_MB"
		GTT_MB="$GTT_MB"
	EOF

	sed -i "s/^options amdgpu bc250_cc_write_mode=.*/options amdgpu bc250_cc_write_mode=$CU_UNLOCK_MODE/" \
		"$T/etc/modprobe.d/bc250-40cu.conf"
	if [ -n "$AMDGPU_DISABLE_CU" ]; then
		echo "options amdgpu disable_cu=$AMDGPU_DISABLE_CU" > "$T/etc/modprobe.d/bc250-disable-cu.conf"
	fi

	cat > "$T/etc/conf.d/llama-server" <<-EOF
		# Generated by build.sh from config.env. Option notes: README.md,
		# "Where the memory goes". Apply changes: rc-service llama-server restart
		# LLAMA_ENGINE: llama (llama.cpp), bc250 (llama.cpp-bc250, NVMe mode
		# for big MoE models), q36 (QuarkStar) or p36 (PreonStar);
		# for q36/p36 LLAMA_ARGS takes q36-server / p36-server flags.
		# moraine-setup's "swap" server mode (llama-swap, all profiles on one
		# port) writes LLAMA_MODE="swap" and LLAMA_SWAP_CONFIG here.
		LLAMA_ENGINE="llama"
		LLAMA_MODEL="$LLAMA_MODEL"
		LLAMA_HOST="$LLAMA_HOST"
		LLAMA_PORT="$LLAMA_PORT"
		LLAMA_CTX="$LLAMA_CTX"
		LLAMA_ARGS="$LLAMA_ARGS"
		LLAMA_API_KEY="$LLAMA_API_KEY"
		LLAMA_BOOT_PROGRESS="yes"
		LLAMA_LOAD_TIMEOUT="900"
		LLAMA_LOG_MAX_KB="10240"
	EOF
	chmod 600 "$T/etc/conf.d/llama-server"

	# Templates placed on the FAT boot partition (see moraine-espimport).
	local esp="$T/usr/share/moraine/esp"
	mkdir -p "$esp"
	cp "$T/etc/conf.d/llama-server" "$esp/llama-server.conf.example"
	cat > "$esp/README.txt" <<-'EOF'
		Moraine - boot partition settings
		====================================================

		Files in this folder are applied on every boot:

		  authorized_keys     SSH public keys, one per line, for the users
		                      moraine and root, in addition to password login.
		  password            One line, the new password (moraine and root).
		                      Applied once and then deleted from this partition.
		  llama-server.conf   Replaces /etc/conf.d/llama-server. Start from
		                      llama-server.conf.example (rename it).
		  skip-llama          Empty file: don't start the LLM server on the
		                      next boot (safe mode after a bad setting).
		                      Removed after use.

		Default login (console, SSH and admin page):  moraine / moraine
		You are asked to change it. You can also set it here with the file
		"password", and add SSH keys with authorized_keys. "moraine" is a
		normal user; "doas COMMAND" runs a command as root.

		Models go on the Linux partition, default path:
		  /models   (or any other drive: they are mounted and searched for models)
		e.g.  scp model.gguf moraine@moraine:/models/
		Then log in and pick it in moraine-setup; the LLM server stays off
		until a model is chosen.

		API:    http://<box>:8080/v1   (OpenAI compatible)
		Admin:  http://<box>:8081/     (the same login)
		Status: ssh moraine@<box> moraine-status
	EOF

	# The account to log in with: a normal user in the group wheel (doas).
	# Its uid is below 1000, out of the way of accounts carried over by an
	# update. It is shipped locked; at boot moraine-accounts gives it root's
	# password, whichever that is by then.
	chroot "$T" /usr/sbin/addgroup -g 900 moraine
	chroot "$T" /usr/sbin/adduser -D -H -u 900 -G moraine -g "Moraine" -h /home/moraine -s /bin/ash moraine
	local g
	for g in wheel video; do chroot "$T" /usr/sbin/addgroup moraine $g; done
	sed -i 's/^moraine:[^:]*:/moraine:!:/' "$T/etc/shadow"

	# Root access: SSH keys and/or password.
	mkdir -p "$T/root/.ssh" && chmod 700 "$T/root/.ssh"
	if [ -s "$HERE/$SSH_AUTHORIZED_KEYS" ] || [ -s "$SSH_AUTHORIZED_KEYS" ]; then
		kr="$SSH_AUTHORIZED_KEYS"; [ -s "$kr" ] || kr="$HERE/$SSH_AUTHORIZED_KEYS"
		install -m600 "$kr" "$T/root/.ssh/authorized_keys"
	fi
	# SSH password login is always enabled; keys work in addition.
	echo 'DROPBEAR_OPTS="-b /etc/issue.net"' > "$T/etc/conf.d/dropbear"
	if [ -n "$ROOT_PASSWORD" ]; then
		printf 'root:%s\n' "$ROOT_PASSWORD" | chroot "$T" /usr/sbin/chpasswd -c sha512
		# moraine-setup nags until the shipped default is changed.
		if [ "$ROOT_PASSWORD" = moraine ]; then : > "$T/etc/moraine/default-password"; fi
	else
		# '*' = no valid password (key login only)
		sed -i 's/^root:[^:]*:/root:*:/' "$T/etc/shadow"
		[ -s "$T/root/.ssh/authorized_keys" ] ||
			printf '\n\033[1;33mWARNING:\033[0m no ROOT_PASSWORD and no SSH keys baked in; add them via the ESP (moraine/README.txt).\n'
	fi

}

enable_services() {
	local rl svc
	add() { rl=$1; shift; mkdir -p "$T/etc/runlevels/$rl"
		for svc; do
			[ -e "$T/etc/init.d/$svc" ] || die "service $svc not installed"
			ln -sf "/etc/init.d/$svc" "$T/etc/runlevels/$rl/$svc"
		done; }
	rm -rf "$T/etc/runlevels"
	add sysinit  devfs dmesg moraine-gtt mdev hwdrivers
	add boot     modules sysctl hostname bootmisc syslog root fsck localmount \
	             seedrng networking moraine-diskid moraine-growroot moraine-data moraine-accounts moraine-espimport
	add default  ntpd dropbear cyan-skillfish-governor-smu moraine-gpulog moraine-admin moraine-issue moraine-automount moraine-update-boot
	# llama-server only starts at boot once a model is configured
	# (moraine-setup enables it when you save a model).
	[ -n "$LLAMA_MODEL" ] && add default llama-server
	add shutdown killprocs mount-ro savecache
	:
	mkdir -p "$T/etc/runlevels/nonetwork"
}

stage_rootfs() {
	builder_mounts
	[ -f "$B/repo/build/$ARCH/APKINDEX.tar.gz" ] || die "no local packages; run ./build.sh packages"
	log "Target rootfs"

	grep -qs " $T/" /proc/mounts && die "something is still mounted under $T"
	rm -rf "$T"
	mkdir -p "$T/etc/apk/keys" "$T/var/lib/moraine" "$T/etc/moraine"
	cp "$B"/etc/apk/keys/* "$T/etc/apk/keys/"
	: > "$T/etc/moraine/image-build"

	# Local repo lives in the image too, so `apk fix`/reinstalls work on-device.
	cp -a "$B/repo" "$T/var/lib/moraine/repo"

	# edge/testing is tagged: its packages are only used when asked for
	# explicitly (apk add foo@testing), so it never upgrades stable ones.
	printf '%s/%s/main\n%s/%s/community\n/var/lib/moraine/repo/build\n@testing %s/edge/testing\n' \
		"$ALPINE_MIRROR" "$ALPINE_BRANCH" "$ALPINE_MIRROR" "$ALPINE_BRANCH" "$ALPINE_MIRROR" \
		> "$T/etc/apk/repositories"

	# Phase 1: bootstrap just enough of a root to run apk inside it.
	# `apk --root` runs package scripts in a new namespace, which fails in
	# some containers; anything that failed here is re-run in phase 2.
	bchroot "apk add --root /target --initdb --arch $ARCH --no-cache \
		-X $ALPINE_MIRROR/$ALPINE_BRANCH/main \
		alpine-baselayout alpine-keys busybox busybox-binsh apk-tools" || :
	chroot "$T" /bin/busybox --install -s

	# Phase 2: everything else, with apk running inside the target, so
	# scripts and triggers execute natively.
	proc_mount "$T/proc"
	bind_mount /dev "$T/dev"
	bind_mount /sys "$T/sys"
	cp -L /etc/resolv.conf "$T/etc/resolv.conf"
	local cabundle="$T/etc/ssl/certs/ca-certificates.crt"
	if [ -n "$EXTRA_CA_BUNDLE" ] && [ -f "$cabundle" ]; then
		cp "$cabundle" "$cabundle.moraine-orig"
		cat "$EXTRA_CA_BUNDLE" >> "$cabundle"
	fi
	tchroot "apk fix -q --no-cache"
	# shellcheck disable=SC2086
	tchroot "apk add --no-cache $(echo $TARGET_PKGS)"

	log "Configure"
	cp -a "$HERE/overlay/." "$T/"
	# from alpine-conf we want setup-interfaces, setup-dns and the like, not
	# the ones that install Alpine over a disk or replace Moraine's own setup
	local n
	for n in alpine apkcache apkrepos bootable desktop devd disk fstab lbu sshd user wayland-base xen-dom0 xorg-base; do
		rm -f "$T/usr/sbin/setup-$n"
	done
	# su and passwd need the setuid helper; without it only root could use them
	[ -u "$T/bin/bbsuid" ] && [ "$(readlink "$T/bin/su")" = /bin/bbsuid ] || die "su is not setuid in the image"
	write_generated_config
	enable_services

	log "Initramfs + UKI"
	local kr
	kr=$(cat "$T/usr/share/kernel/lts/kernel.release")
	chroot "$T" /sbin/depmod -a "$kr"
	chroot "$T" /usr/sbin/moraine-mkuki -o /boot/BOOTX64.EFI "$kr"
	umount_all
	builder_mounts

	[ -f "$cabundle.moraine-orig" ] && mv -f "$cabundle.moraine-orig" "$cabundle"
	rm -f "$T/etc/moraine/image-build"
	rm -rf "$T/var/cache/apk/"* "$T/etc/resolv.conf"
	log "Rootfs size: $(du -sh "$T" | cut -f1)"
}

# --------------------------------------------------------------------------
stage_image() {
	[ -f "$T/boot/BOOTX64.EFI" ] || die "no UKI in target; run ./build.sh rootfs"
	grep -qs " $T/" /proc/mounts && die "something is still mounted under $T"
	builder_mounts
	log "Disk image"
	mkdir -p "$B/out" "$OUT"

	local used root_mb esp_mb data_mb uid
	esp_mb=$ESP_SIZE_MB
	used=$(du -sm "$T" | cut -f1)
	root_mb=${SLOT_SIZE_MB:-2048}
	data_mb=${DATA_SIZE_MB:-256}
	[ $((used + 256)) -le "$root_mb" ] || die "the system ($used MiB) does not fit a $root_mb MiB slot (SLOT_SIZE_MB)"
	uid=$(awk -F: '$1 == "llama" { print $3 ":" $4 }' "$T/etc/passwd")
	[ -n "$uid" ] || die "no llama user in the target"

	# filesystem IDs chosen in write_generated_config (UKI cmdline + fstab)
	[ -f "$T/etc/moraine/image-ids" ] || die "no image IDs in target; run ./build.sh rootfs"
	. "$T/etc/moraine/image-ids"

	mv "$T/boot/BOOTX64.EFI" "$B/out/BOOTX64.EFI"
	bchroot "
		set -e
		cd /out
		rm -f esp.img root.img disk.img
		mkfs.vfat -C -F 32 -s 1 -n MORAINE -i $ESP_VOLID esp.img $((esp_mb * 1024)) >/dev/null
		mmd -i esp.img ::/EFI ::/EFI/BOOT ::/moraine
		mcopy -i esp.img BOOTX64.EFI ::/EFI/BOOT/BOOTX64.EFI
		mcopy -i esp.img /target/usr/share/moraine/esp/* ::/moraine/

		truncate -s ${root_mb}M root.img
		# metadata_csum_seed: the UUID can be changed while mounted (moraine-diskid)
		mkfs.ext4 -q -F -L moraine-root -U $ROOT_UUID -O metadata_csum_seed -m 1 -d /target root.img

		# the data partition starts small and fills the disk on the first boot
		rm -rf /out/data.d && mkdir -p /out/data.d/models /out/data.d/llama /out/data.d/home /out/data.d/.update
		chmod 0777 /out/data.d/models; chown $uid /out/data.d/llama; chmod 0750 /out/data.d/llama
		truncate -s ${data_mb}M data.img
		mkfs.ext4 -q -F -L moraine-data -U $DATA_UUID -O metadata_csum_seed -m 0 -d /out/data.d data.img
		rm -rf /out/data.d

		truncate -s $((1 + esp_mb + root_mb + data_mb + 1))M disk.img
		sfdisk -q disk.img <<-EOF
			label: gpt
			start=2048, size=$((esp_mb * 2048)), type=U, name=\"ESP\"
			start=$(((1 + esp_mb) * 2048)), size=$((root_mb * 2048)), type=L, name=\"moraine-a\"
			start=$(((1 + esp_mb + root_mb) * 2048)), size=$((data_mb * 2048)), type=L, name=\"moraine-data\"
		EOF
		dd if=esp.img  of=disk.img bs=1M seek=1 conv=notrunc status=none
		dd if=root.img of=disk.img bs=1M seek=$((1 + esp_mb)) conv=notrunc status=none
		dd if=data.img of=disk.img bs=1M seek=$((1 + esp_mb + root_mb)) conv=notrunc status=none
		rm -f esp.img data.img
	"
	mv "$B/out/disk.img" "$OUT/$IMAGE_NAME"
	# the system slot alone, for updates of installed boards (moraine-update)
	mv "$B/out/root.img" "$OUT/moraine-root.img"
	cp "$B/out/BOOTX64.EFI" "$OUT/BOOTX64.EFI"
	log "Done: $OUT/$IMAGE_NAME ($(du -h "$OUT/$IMAGE_NAME" | cut -f1))"
	echo "    Write it with:  dd if=$OUT/$IMAGE_NAME of=/dev/<disk> bs=4M conv=fsync status=progress"
	echo "    Release assets:  ./build.sh release  (moraine.img.xz, moraine-root.img.xz, SHA256SUMS)"
}

# --------------------------------------------------------------------------
# GitHub release files: the full image (new installs), the system slot
# (moraine-update on installed boards) and their checksums, signed with
# RELEASE_SIGNING_KEY (an RSA or EC private key, PEM) if it is set.
stage_release() {
	[ -f "$OUT/$IMAGE_NAME" ] && [ -f "$OUT/moraine-root.img" ] || die "no image; run ./build.sh image"
	log "Release files"
	local d="$OUT/release"
	mkdir -p "$d"
	xz -T0 -9 -c "$OUT/$IMAGE_NAME" > "$d/$IMAGE_NAME.xz"
	xz -T0 -9 -c "$OUT/moraine-root.img" > "$d/moraine-root.img.xz"
	( cd "$d" && sha256sum "$IMAGE_NAME.xz" moraine-root.img.xz > SHA256SUMS )
	if [ -n "${RELEASE_SIGNING_KEY:-}" ]; then
		openssl dgst -sha256 -sign "$RELEASE_SIGNING_KEY" -out "$d/SHA256SUMS.sig" "$d/SHA256SUMS" ||
			die "signing failed"
	fi
	ls -l "$d"
}

# --------------------------------------------------------------------------
# An engine pack: one engine on its own, for boards that want a newer one
# than their Moraine came with (moraine-engine). It holds the files of the
# engine's package under their usual paths, plus engine.info. Written to
# work/out/engines/ with its line for the index (engines/index). Usually run
# by .github/workflows/engines.yml.
engine_info() {   # engine -> the lines of engine.info (without ALPINE)
	( set -- "$1"; . "$HERE/engines/lib.sh"; TOP=$HERE
	  set -- "$1" $(engine_pinned "$1")
	  [ $# = 4 ] || exit 1
	  printf 'ENGINE=%s\nVERSION=%s\nEPOCH=%s\nCOMMIT=%s\n' "$@" )
}
stage_engine() {   # engine
	local e=${1:-} pkg info ver epoch commit alp d f out="$OUT/engines"
	info=$(engine_info "$e") || die "unknown engine: $e"
	pkg=$(. "$HERE/engines/lib.sh"; engine_pkg "$e")
	stage_packages "$pkg"
	log "Engine pack: $e"
	ver=$(printf '%s\n' "$info" | sed -n 's/^VERSION=//p')
	epoch=$(printf '%s\n' "$info" | sed -n 's/^EPOCH=//p')
	commit=$(printf '%s\n' "$info" | sed -n 's/^COMMIT=//p')
	alp=$(cut -d. -f1,2 "$B/etc/alpine-release")
	d=/build/pack-$e
	rm -rf "$B/build/pack-$e"; mkdir -p "$B/build/pack-$e/root" "$out"
	bchroot "apk extract --allow-untrusted --destination $d/root \$(ls -t /repo/build/$ARCH/$pkg-[0-9]*.apk | head -n1)" >/dev/null
	rm -rf "$B/build/pack-$e/root/etc"      # settings belong to the system
	printf '%s\nALPINE=%s\n' "$info" "$alp" > "$B/build/pack-$e/root/engine.info"
	# does it start, and does it know Moraine's options? As nobody: this is
	# the first time the new version runs
	cp "$HERE/packages/moraine-base/engine-check" "$HERE/packages/moraine-base/$e.options" "$B/build/pack-$e/"
	bchroot "apk add -q vulkan-loader libssl3 libcrypto3 libstdc++ su-exec && chmod 755 $d/engine-check && HOME=/tmp su-exec nobody sh $d/engine-check $d/root $e $d/$e.options" ||
		die "$e $ver does not pass the check"
	f="$e-$ver.tar.xz"
	tar -C "$B/build/pack-$e/root" --sort=name --owner=0 --group=0 --numeric-owner --mtime="@$epoch" \
		-cf - . | xz -9 -T0 > "$out/$f"
	printf '%s|%s|%s|%s|%s|%s|%s|%s\n' "$e" "$ver" "$epoch" "$alp" "$(stat -c %s "$out/$f")" \
		"$(sha256sum "$out/$f" | cut -d' ' -f1)" "$f" "$commit" > "$out/$e-$ver.idx"
	rm -rf "$B/build/pack-$e"
	cat "$out/$e-$ver.idx"
}

# --------------------------------------------------------------------------
[ -n "${BC250_SOURCE_ONLY:-}" ] && return 0 2>/dev/null
[ "$(id -u)" = 0 ] || die "must run as root (chroot + bind mounts)"

case "${1:-all}" in
	builder)  stage_builder ;;
	packages) shift; stage_builder; stage_packages "$@" ;;
	rootfs)   stage_builder; stage_rootfs ;;
	image)    stage_image ;;
	release)  stage_release ;;
	engine)   shift; stage_builder; stage_engine "$@" ;;
	all)      stage_builder; stage_packages; stage_rootfs; umount_all; stage_image ;;
	shell)    builder_mounts; chroot "$B" /bin/sh -l ;;
	clean)    umount_all; rm -rf "$WORK" ;;
	*)        die "usage: $0 [all|builder|packages|rootfs|image|release|engine NAME|shell|clean]" ;;
esac
