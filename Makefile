# SPDX-License-Identifier: Apache-2.0
#
# LineageOS 23.2 bring-up for the Infinix Note 40 Pro 4G, device code X6850
# (MediaTek MT6789 / Helio G99 Ultimate).

VENDOR := infinix
DEVICE := X6850
DUMP ?= $(HOME)/firmware/x6850
TREE ?=
# Partitions to materialise under <dump>/<partition>/. Only the first four feed
# proprietary-files.txt; system/product are extracted for build.prop provenance
# and for later config work. Override to save time/disk: TREE_PARTS="vendor".
TREE_PARTS ?= system system_ext product vendor vendor_dlkm odm_dlkm
FW ?=
SUPER ?= logical
REPO ?= $(HOME)/X6850-Dumps
KERNEL ?= $(HOME)/android_device_infinix_$(DEVICE)-kernel

.PHONY: help symlinks manifests manifests-git stages blobs kernel tree dump fw dump-repo preflight server-build

help:
	@echo "make dump       - pull the firmware from a rooted device into \$$DUMP"
	@echo "make fw         - unpack an official firmware package into \$$DUMP"
	@echo "make dump-repo  - build a DumprX-style dump repo from \$$FW (PUSH=owner/repo to push)"
	@echo "make manifests  - regenerate proprietary-files.txt from an extracted super"
	@echo "                  (DUMP=<dump> TREE=<tree with vendor_a/, system_a/, ...>)"
	@echo "make manifests-git - same, from a git dump repo (needs git metadata)"
	@echo "make symlinks   - fold vendor/symlinks.json into proprietary-files.txt"
	@echo "make tree       - extract partition trees from \$$DUMP (TREE_PARTS=... to narrow)"
	@echo "make kernel     - fill \$$KERNEL from the dump (kernel, DT, DTBO, modules)"
	@echo "make blobs      - copy referenced blobs into \$$ROM/vendor/$(VENDOR)/$(DEVICE)"
	@echo "make stages     - show what the build expects before lunch"
	@echo "make preflight  - static checks that would otherwise fail on the build server"
	@echo "make server-build SERVER=user@host [TARGET=...] - rsync + build remotely"

dump:
	tools/dump-device.sh -o "$(DUMP)" --super "$(SUPER)"

fw:
	tools/extract-firmware.sh "$(FW)" "$(DUMP)"

dump-repo:
	python3 tools/make-dump-repo.py "$(FW)" "$(REPO)" --name $(DEVICE) --lfs $(if $(TREES),--trees "$(TREES)",) $(if $(PUSH),--push $(PUSH),)

manifests:
	python3 tools/manifest-from-tree.py "$(DUMP)" $(if $(TREE),--tree "$(TREE)",)

manifests-git:
	python3 tools/gen-proprietary-files.py "$(DUMP)"

# Extract the requested partitions into the canonical <dump>/<partition>/...
# layout, from either images/ or super_parts/.
tree:
	@set -e; for p in $(TREE_PARTS); do \
	  img=""; \
	  for cand in "$(DUMP)/images/$$p.img" "$(DUMP)/super_parts/$${p}_a.img" \
	              "$(DUMP)/super_parts/$$p.img"; do \
	    if [ -f "$$cand" ]; then img="$$cand"; break; fi; \
	  done; \
	  if [ -z "$$img" ]; then echo "skip $$p (no image in \$$DUMP)"; continue; fi; \
	  echo "== $$p <- $$img"; \
	  python3 tools/extract-partition.py "$$img" "$(DUMP)/$$p"; \
	done

symlinks:
	python3 tools/apply-symlinks.py proprietary-files.txt

kernel:
	tools/populate-kernel-tree.sh "$(DUMP)" "$(KERNEL)"

blobs:
	python3 tools/extract-dump.py "$(DUMP)" "$(ROM)"

stages:
	@echo "1. repo init -u https://github.com/LineageOS/android.git -b lineage-23.2"
	@echo "2. copy this tree to device/$(VENDOR)/$(DEVICE)"
	@echo "3. make manifests DUMP=<dump> TREE=<tree> && make symlinks"
	@echo "4. make blobs ROM=<lineage> (fills vendor/$(VENDOR)/$(DEVICE))"
	@echo "5. cd \$$ROM && . build/envsetup.sh && lunch lineage_$(DEVICE)-userdebug"
	@echo "6. make -j\$$(nproc) vendorimage systemimage bootimage vendor_bootimage dtboimage"

preflight:
	python3 tools/preflight.py "$(DUMP)"

server-build:
	tools/server-build.sh "$(SERVER)" $(if $(TARGET),"$(TARGET)",)
