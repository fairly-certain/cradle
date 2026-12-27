SHELL := /usr/bin/env bash
.SHELLFLAGS := -euo pipefail -c

BLOOD ?= $(HOME)/.blood/bin/blood
BLOOD_OPT ?= 2
BLOOD_LTO ?= off
.DEFAULT_GOAL := typecheck
PREFIX ?= $(HOME)/.local/bin
XDG_DATA_HOME ?= $(HOME)/.local/share
UNAME_S := $(shell uname -s)

.PHONY: check pre-push fast smoke hygiene typecheck lint test test-dev test-vm test-release test-scripts daemon-start daemon-stop daemon-status build-dev build-gui-dev build-all-dev build build-gui build-all build-dist build-gui-dist build-all-dist install clean

hygiene:
	python3 scripts/check-dev-hygiene.py

fast:
	@BLOOD="$(BLOOD)" $(if $(BASE),BASE="$(BASE)",) $(if $(PLAN),PLAN="$(PLAN)",) $(if $(CRADLE_SKIP_GUI_TESTS),CRADLE_SKIP_GUI_TESTS="$(CRADLE_SKIP_GUI_TESTS)",) bash scripts/check-tier.sh fast

smoke:
	@BLOOD="$(BLOOD)" $(if $(BASE),BASE="$(BASE)",) $(if $(PLAN),PLAN="$(PLAN)",) $(if $(CRADLE_SKIP_GUI_TESTS),CRADLE_SKIP_GUI_TESTS="$(CRADLE_SKIP_GUI_TESTS)",) bash scripts/check-tier.sh smoke

typecheck:
	"$(BLOOD)" check --all-errors

lint:
	"$(BLOOD)" lint

daemon-start:
	"$(BLOOD)" daemon start

daemon-stop:
	"$(BLOOD)" daemon stop

daemon-status:
	"$(BLOOD)" daemon status

test-dev:
	"$(BLOOD)" test

test-scripts:
	bash scripts/test-check-tier.sh
	python3 scripts/check-dev-hygiene.py --self-test

test-vm:
	"$(BLOOD)" test --engine vm

test-release:
	"$(BLOOD)" test --release

# Default `test` uses cached --dev verdicts; run `test-release`, `test-vm`, or `pre-push` for full verification.
test: test-dev

check: hygiene typecheck lint test-scripts test-dev

pre-push: hygiene typecheck lint test-scripts test-release build-all-dist

build-dev:
	"$(BLOOD)" build --dev cradle.main -o cradle

build-gui-dev:
	"$(BLOOD)" build --dev cradle_gui.main -o cradle-gui

build-all-dev: build-dev build-gui-dev

build:
	"$(BLOOD)" build --release --opt $(BLOOD_OPT) --lto $(BLOOD_LTO) cradle.main -o cradle

build-gui:
	"$(BLOOD)" build --release --opt $(BLOOD_OPT) --lto $(BLOOD_LTO) cradle_gui.main -o cradle-gui

build-all: build build-gui

build-dist:
	"$(BLOOD)" build --release --opt 3 --lto thin cradle.main -o cradle

build-gui-dist:
	"$(BLOOD)" build --release --opt 3 --lto thin cradle_gui.main -o cradle-gui

build-all-dist: build-dist build-gui-dist

install: build-all-dist
	mkdir -p "$(PREFIX)"
	install -m 755 cradle "$(PREFIX)/cradle"
	install -m 755 cradle-gui "$(PREFIX)/cradle-gui"
ifeq ($(UNAME_S),Linux)
	mkdir -p "$(XDG_DATA_HOME)/icons/hicolor/scalable/apps" "$(XDG_DATA_HOME)/applications"
	install -m 644 docs/assets/icon.svg "$(XDG_DATA_HOME)/icons/hicolor/scalable/apps/cradle-gui.svg"
	# Blood 0.0.25 pkg/ui uses zxdg_decoration_manager_v1 (SSD) on native Wayland and lacks
	# libdecor / xdg_toplevel_{move,resize,set_minimized,set_maximized} CSD primitives.
	# Run natively on Wayland on compositors with xdg-decoration (KDE, Sway, Hyprland, etc.);
	# fall back to XWayland on GNOME/Mutter unless CRADLE_WAYLAND=1 so window controls,
	# drag-move, edge-resize, and taskbar icon stay intact.
	# Desktop ID `cradle.desktop` matches pkg/ui's Wayland app_id ("cradle"), and
	# `StartupWMClass=cradle-gui` matches pkg/ui's X11 WM_CLASS ("cradle-gui").
	set -euo pipefail; \
	exec_bin="$(PREFIX)/cradle-gui"; \
	exec_bin_esc=$$(printf '%s' "$$exec_bin" | sed 's/\\/\\\\\\\\/g; s/"/\\\\"/g; s/\$$/\\\\$$/g; s/`/\\\\`/g; s/%/%%/g'); \
	rm -f "$(XDG_DATA_HOME)/applications/cradle-gui.desktop"; \
	printf '%s\n' \
		'[Desktop Entry]' \
		'Type=Application' \
		'Name=Cradle' \
		'Comment=Native mobile device launcher for Android, iOS, and emulators' \
		'Exec=/bin/sh -c "if [ \\"\\$${CRADLE_WAYLAND:-}\\" != \\"1\\" ] && [ -n \\"\\$${DISPLAY:-}\\" ]; then case \\":\\$${XDG_CURRENT_DESKTOP:-}:\\$${DESKTOP_SESSION:-}:\\" in *[Gg][Nn][Oo][Mm][Ee]*|*[Mm][Uu][Tt][Tt][Ee][Rr]*) unset WAYLAND_DISPLAY ;; esac; fi; exec \\"\\$$@\\"" cradle-gui "'"$$exec_bin_esc"'" %U' \
		'Icon=cradle-gui' \
		'Terminal=false' \
		'Categories=Development;' \
		'Keywords=android;ios;hydraulics;scrcpy;adb;mobile;emulator;simulator;cradle;' \
		'StartupWMClass=cradle-gui' \
		'StartupNotify=false' \
		> "$(XDG_DATA_HOME)/applications/cradle.desktop"
	chmod 644 "$(XDG_DATA_HOME)/applications/cradle.desktop"
	-gtk-update-icon-cache -f -t "$(XDG_DATA_HOME)/icons/hicolor" 2>/dev/null || true
	-update-desktop-database "$(XDG_DATA_HOME)/applications" 2>/dev/null || true
endif

clean:
	rm -f cradle cradle-gui
