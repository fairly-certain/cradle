BLOOD ?= $(HOME)/.blood/bin/blood
PREFIX ?= $(HOME)/.local/bin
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
	$(BLOOD) build --release cradle.main -o cradle

build-gui:
	$(GUI_ENV) $(BLOOD) build --release cradle_gui.main -o cradle-gui

build-all: build build-gui

install: build-all
	mkdir -p $(PREFIX)
	install -m 755 cradle $(PREFIX)/cradle
	install -m 755 cradle-gui $(PREFIX)/cradle-gui

clean:
	rm -f cradle cradle-gui
