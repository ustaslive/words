.DEFAULT_GOAL := help

.PHONY: help control check build install all uninstall test release pair connect list play-login play-auth-status play-status play-upload-draft play-publish-internal release-prepare release-server release-publish release-status

IN_DEV_CONTAINER := $(shell if [ -f /.dockerenv ] || [ -f /run/.containerenv ]; then printf 1; else printf 0; fi)

ifeq ($(IN_DEV_CONTAINER),1)

_ADB_HOST_OVERRIDE := $(ADB_HOST)
_ADB_PORT_OVERRIDE := $(ADB_PORT)
ADB_ENV_FILE ?= .env
-include $(ADB_ENV_FILE)
ifneq ($(_ADB_HOST_OVERRIDE),)
ADB_HOST := $(_ADB_HOST_OVERRIDE)
endif
ifneq ($(_ADB_PORT_OVERRIDE),)
ADB_PORT := $(_ADB_PORT_OVERRIDE)
endif

ADB ?= adb
ADB_SERIAL ?=
ADB_IP_FILE ?= .adb-device-ip
ifeq ($(strip $(ADB_HOST)),)
ADB_HOST := $(shell if [ -f "$(ADB_IP_FILE)" ]; then head -n 1 "$(ADB_IP_FILE)"; fi)
endif
export ADB ADB_HOST ADB_PORT ADB_SERIAL ADB_ENV_FILE

DEBUG_APK := app/build/outputs/apk/debug/app-debug.apk
RELEASE_AAB := app/build/outputs/bundle/release/app-release.aab
PLAY_PACKAGE := com.familiarapps.words
PLAY_TRACK := internal
PLAY_CLOUD_SCOPE := https://www.googleapis.com/auth/cloud-platform
PLAY_PUBLISHER_SCOPE := https://www.googleapis.com/auth/androidpublisher

define RESOLVE_ADB_SERIAL_SH
devices="$$( $(ADB) devices | awk 'NR>1 && $$2=="device" {print $$1}' )"; \
serial=""; \
if [ -n "$$ADB_SERIAL" ]; then \
	serial="$$ADB_SERIAL"; \
	if ! printf '%s\n' "$$devices" | grep -Fx -- "$$serial" >/dev/null; then \
		echo "ADB_SERIAL '$$serial' is not connected."; \
		exit 1; \
	fi; \
elif [ -n "$$ADB_HOST" ]; then \
	host="$$ADB_HOST"; \
	case "$$host" in *:*) host="[$$host]" ;; esac; \
	host_matches="$$(printf '%s\n' "$$devices" | awk -v prefix="$$host:" 'index($$0, prefix)==1 {print $$0}')"; \
	host_count="$$(printf '%s\n' "$$host_matches" | awk 'NF {count++} END {print count+0}')"; \
	if [ "$$host_count" -eq 1 ]; then \
		serial="$$host_matches"; \
	elif [ "$$host_count" -eq 0 ]; then \
		echo "No connected phone at $$ADB_HOST. Run make connect."; \
		exit 1; \
	else \
		echo "Multiple ADB connections match the phone address. Set ADB_SERIAL to one of:"; \
		printf '%s\n' "$$host_matches" | sed 's/^/  - /'; \
		exit 1; \
	fi; \
else \
	echo "No saved ADB address. Run make connect or set ADB_SERIAL."; \
	exit 1; \
fi
endef

help:
	@echo "Inside the Words development container (/words)"
	@echo ""
	@echo "Targets:"
	@echo "  help       Show this help"
	@echo "  build      Build the debug APK"
	@echo "  install    Install the current APK on the selected phone; build only if missing"
	@echo "  all        Build and install the debug APK"
	@echo "  check      Verify the selected phone connection"
	@echo "  uninstall  Uninstall the debug app"
	@echo "  test       Run debug unit tests"
	@echo "  release    Build the release app bundle"
	@echo "  pair       Pair the phone; remember its IP, not the pairing port or code"
	@echo "  connect    Connect using the saved IP and connection port as defaults"
	@echo "  list       List adb devices"
	@echo "  play-login Authorize Google Play API access in a browser"
	@echo "  play-auth-status Check Google Play API credentials"
	@echo "  play-status Show Google Play internal-testing releases"
	@echo "  play-upload-draft Upload the release bundle as an internal draft"
	@echo "  play-publish-internal Publish the current internal draft"
	@echo "  release-prepare Prepare and upload a release draft (requires VERSION=x.y.z)"
	@echo "  release-server Update and verify the Plex server"
	@echo "  release-publish Publish, tag, synchronize Git, and return to develop"
	@echo "  release-status Show the current release state"
	@echo ""
	@echo "Type exit or press Ctrl+D to leave the control shell."

control:
	@echo "You are already inside the development container. Use make help." >&2
	@exit 1

check:
	@$(RESOLVE_ADB_SERIAL_SH); \
	echo "Phone ADB device connected: $$serial"

build:
	./gradlew assembleDebug

install:
	@$(RESOLVE_ADB_SERIAL_SH); \
	echo "Installing to phone: $$serial"; \
	if [ ! -f "$(DEBUG_APK)" ]; then \
		$(MAKE) --no-print-directory build || exit $$?; \
	fi; \
	$(ADB) -s "$$serial" install -r "$(DEBUG_APK)"

all:
	$(MAKE) build
	$(MAKE) install

uninstall:
	@$(RESOLVE_ADB_SERIAL_SH); \
	echo "Uninstalling from phone: $$serial"; \
	$(ADB) -s "$$serial" uninstall com.familiarapps.words.debug

test:
	./gradlew :app:testDebugUnitTest --rerun-tasks

release:
	./gradlew bundleRelease

pair connect:
	@python3 tools/adb_wireless.py $@

list:
	$(ADB) devices

play-login:
	gcloud auth application-default login \
		--no-launch-browser \
		--scopes="$(PLAY_CLOUD_SCOPE),$(PLAY_PUBLISHER_SCOPE)"

play-auth-status:
	@gcloud auth application-default print-access-token >/dev/null
	@echo "Google Play API credentials are available."

play-status:
	python3 tools/google_play.py status \
		--package "$(PLAY_PACKAGE)" \
		--track "$(PLAY_TRACK)"

play-upload-draft:
	python3 tools/google_play.py upload-draft \
		--package "$(PLAY_PACKAGE)" \
		--track "$(PLAY_TRACK)" \
		--aab "$(RELEASE_AAB)"

play-publish-internal:
	python3 tools/google_play.py publish \
		--package "$(PLAY_PACKAGE)" \
		--track "$(PLAY_TRACK)"

release-prepare:
	@if [ -z "$(VERSION)" ]; then \
		echo "Usage: make release-prepare VERSION=x.y.z"; \
		exit 1; \
	fi
	python3 tools/release.py prepare "$(VERSION)"

release-server:
	python3 tools/release.py server

release-publish:
	python3 tools/release.py publish

release-status:
	python3 tools/release.py status

# All unit tests (debug + release)
# ./gradlew :app:test

# All unit tests (debug + release), forced re-run
# ./gradlew :app:test --rerun-tasks

else

help:
	@printf '%s\n' \
		"On the host:" \
		"  make control  Open the Words development shell." \
		"" \
		"Inside that shell, run make help for build and device commands." \
		"Exit stops the container only if this session started it."

control:
	@bash tools/control.sh

check build install all uninstall test release pair connect list play-login play-auth-status play-status play-upload-draft play-publish-internal release-prepare release-server release-publish release-status:
	@echo "Run make control first, then make $@ inside the development shell." >&2
	@exit 1

endif
