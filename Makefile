BLOOD ?= $(HOME)/.blood/bin/blood
PREFIX ?= $(HOME)/.local/bin
XDG_DATA_HOME ?= $(HOME)/.local/share
UNAME_S := $(shell uname -s)

ifeq ($(UNAME_S),Linux)
GUI_ENV := BLOOD_CC=$(CURDIR)/scripts/blood-cc-linux.sh
else
GUI_ENV :=
endif

.PHONY: check typecheck lint test test-vm test-release build build-gui build-all install clean

typecheck:
	$(BLOOD) check --all-errors

lint:
	$(BLOOD) lint

test-vm:
	$(BLOOD) test --engine vm

test-release:
	$(GUI_ENV) $(BLOOD) test --release

test: test-vm test-release

check: typecheck lint test-release

build:
	$(BLOOD) build --release --opt 3 --lto thin cradle.main -o cradle

build-gui:
	$(GUI_ENV) $(BLOOD) build --release --opt 3 --lto thin cradle_gui.main -o cradle-gui

build-all: build build-gui

install: build-all
	mkdir -p "$(PREFIX)"
	install -m 755 cradle "$(PREFIX)/cradle"
	install -m 755 cradle-gui "$(PREFIX)/cradle-gui"
ifeq ($(UNAME_S),Linux)
	mkdir -p "$(XDG_DATA_HOME)/icons/hicolor/scalable/apps" "$(XDG_DATA_HOME)/applications"
	install -m 644 docs/assets/icon.svg "$(XDG_DATA_HOME)/icons/hicolor/scalable/apps/cradle-gui.svg"
	exec_bin="$(PREFIX)/cradle-gui"; \
	exec_bin_esc=$$(printf '%s' "$$exec_bin" | sed 's/\\/\\\\\\\\/g; s/"/\\\\"/g; s/\$$/\\\\$$/g; s/`/\\\\`/g; s/%/%%/g'); \
	printf '%s\n' \
		'[Desktop Entry]' \
		'Type=Application' \
		'Name=Cradle' \
		'Comment=Native mobile device launcher for Android, iOS, and emulators' \
		'Exec=/bin/sh -c "if [ -n \\"\\$${DISPLAY:-}\\" ]; then unset WAYLAND_DISPLAY; fi; exec \\"\\$$1\\"" sh "'"$$exec_bin_esc"'"' \
		'Icon=cradle-gui' \
		'Terminal=false' \
		'Categories=Development;Utility;' \
		'Keywords=android;ios;hydraulics;scrcpy;adb;mobile;emulator;simulator;cradle;' \
		'StartupWMClass=cradle' \
		'StartupNotify=false' \
		> "$(XDG_DATA_HOME)/applications/cradle-gui.desktop"
	chmod 644 "$(XDG_DATA_HOME)/applications/cradle-gui.desktop"
	-gtk-update-icon-cache -f -t "$(XDG_DATA_HOME)/icons/hicolor" 2>/dev/null || true
	-update-desktop-database "$(XDG_DATA_HOME)/applications" 2>/dev/null || true
endif

clean:
	rm -f cradle cradle-gui
