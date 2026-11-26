#
# SPDX-FileCopyrightText: The LineageOS Project
# SPDX-License-Identifier: Apache-2.0
#
# Infinix X6850 (Infinix Note 40 Pro 4G), MediaTek MT6789.
# Values are taken from the matching X6850-15.1.2.180SP05(BASE001PF001AZ)
# firmware (super image read with lpdump, sizes from the MTK scatter file)
# unless a TODO marks them as still unverified.

DEVICE_PATH := device/infinix/X6850
KERNEL_PATH := $(DEVICE_PATH)-kernel
CONFIGS_PATH := $(DEVICE_PATH)/configs

# The stock build ships 64-bit and 32-bit ABIs, with AArch64 as primary.
# Multi-ABI: the stock vendor image ships both lib/ and lib64/, so keep the
# 32-bit ABI (lineage_X6850.mk inherits core_64_bit.mk, not the 64-bit-only
# variant) and do not force a 64-bit-only zygote.

# Architecture (MT6789: Cortex-A76 + Cortex-A55, Armv8.2 with dotprod)
TARGET_ARCH := arm64
TARGET_ARCH_VARIANT := armv8-2a-dotprod
TARGET_CPU_ABI := arm64-v8a
TARGET_CPU_VARIANT := cortex-a76

TARGET_2ND_ARCH := arm
TARGET_2ND_ARCH_VARIANT := armv8-2a
TARGET_2ND_CPU_ABI := armeabi-v7a
TARGET_2ND_CPU_ABI2 := armeabi
TARGET_2ND_CPU_VARIANT := generic
TARGET_2ND_CPU_VARIANT_RUNTIME := cortex-a55

# ART
ifeq ($(TARGET_BUILD_VARIANT),user)
ART_BUILD_TARGET_NDEBUG := true
ART_BUILD_TARGET_DEBUG := false
ART_BUILD_HOST_NDEBUG := true
ART_BUILD_HOST_DEBUG := false
endif

# Audio
BOARD_USES_ALSA_AUDIO := true

# Boot image: stock boot.img is header v4 with 4 KiB pages.
BOARD_BOOT_HEADER_VERSION := 4
BOARD_USES_GENERIC_KERNEL_IMAGE := true
BOARD_RAMDISK_USE_LZ4 := true
BOARD_KERNEL_SEPARATED_DTBO := true
BOARD_KERNEL_CMDLINE += bootopt=64S3,32N2,64N2
BOARD_KERNEL_CMDLINE += androidboot.init_fatal_reboot_target=recovery
BOARD_KERNEL_CMDLINE += androidboot.serialconsole=0
BOARD_KERNEL_PAGESIZE := 4096
BOARD_KERNEL_BASE := 0x3fff8000
BOARD_KERNEL_OFFSET := 0x00008000
BOARD_RAMDISK_OFFSET := 0x26f08000
BOARD_KERNEL_TAGS_OFFSET := 0x07c88000
BOARD_DTB_OFFSET := 0x07c88000

BOARD_MKBOOTIMG_ARGS += --header_version $(BOARD_BOOT_HEADER_VERSION)
BOARD_MKBOOTIMG_ARGS += --kernel_offset $(BOARD_KERNEL_OFFSET)
BOARD_MKBOOTIMG_ARGS += --ramdisk_offset $(BOARD_RAMDISK_OFFSET)
BOARD_MKBOOTIMG_ARGS += --tags_offset $(BOARD_KERNEL_TAGS_OFFSET)
BOARD_MKBOOTIMG_ARGS += --dtb_offset $(BOARD_DTB_OFFSET)

# DTB / DTBO: the stock vendor_boot carries a single appended DT (208711 B)
# and dtbo.img holds one overlay entry. Both are seeded from the dump into
# $(KERNEL_PATH) by extract-files.py.
BOARD_PREBUILT_DTBIMAGE_DIR := $(KERNEL_PATH)/dtb
BOARD_PREBUILT_DTBOIMAGE := $(KERNEL_PATH)/dtbo.img

# Kernel: prebuilt, taken from the stock boot.img of the same package.
#
# There is no X6850 kernel source. The stock boot kernel reports
#   5.10.237-android12-9-00014-gf82f7360927e-ab14119954
# and its own embedded vermagic says exactly the same, while every stock module
# (vendor_boot ramdisk and vendor_dlkm) carries
#   5.10.237-android12-9-g9ffd77b13b98-dirty
# with CONFIG_MODVERSIONS=y and CONFIG_MODULE_FORCE_LOAD unset. The mismatch is
# inside the shipped package, not something this tree introduces, so the only
# safe move is to reproduce stock exactly: same kernel, same modules, same
# modules.load order. Never substitute a kernel from another firmware.
TARGET_PREBUILT_KERNEL := $(KERNEL_PATH)/Image.gz

BOARD_VENDOR_RAMDISK_KERNEL_MODULES_LOAD := $(strip $(shell cat $(KERNEL_PATH)/ramdisk/modules.load))
BOARD_VENDOR_RAMDISK_KERNEL_MODULES := $(addprefix $(KERNEL_PATH)/ramdisk/, $(BOARD_VENDOR_RAMDISK_KERNEL_MODULES_LOAD))

# Only the modules stock actually loads: vendor_dlkm ships 211 .ko files but
# modules.load lists 187; the remainder is dead weight in the image.
BOARD_VENDOR_KERNEL_MODULES_LOAD := $(strip $(shell cat $(KERNEL_PATH)/vendor_dlkm/modules.load))
BOARD_VENDOR_KERNEL_MODULES := $(addprefix $(KERNEL_PATH)/vendor_dlkm/, $(BOARD_VENDOR_KERNEL_MODULES_LOAD))

# Kernel headers. A prebuilt kernel has no headers tree; pointing this at a
# missing directory breaks the Soong generator, so it stays unset until a
# kernel source appears or headers are generated from the stock IKCONFIG blob.
# TARGET_KERNEL_SOURCE := $(KERNEL_PATH)/kernel-headers

# Display. The stock vendor build.prop sets ro.sf.lcd_density twice (480 then
# 440). init treats ro.* as write-once, so the first value (480) is the one
# that takes effect; 480 also matches the usual 360 dp width for a 1080 px
# panel. The existing X6850 recovery tree uses 440 — confirm on the device with
# `wm density` before shipping.
TARGET_SCREEN_DENSITY := 480

# Kernel source / headers. Left unset until a kernel decision is made: pointing
# this at a missing directory breaks the Soong generator. For the prebuilt path
# the kernel modules still need kernel-headers generated from the matching tree.
# TARGET_KERNEL_SOURCE := $(KERNEL_PATH)/kernel-headers

# Partitions (boot/vendor_boot/dtbo sizes match the stock images)
BOARD_FLASH_BLOCK_SIZE := 262144 # BOARD_KERNEL_PAGESIZE * 64
BOARD_BOOTIMAGE_PARTITION_SIZE := 67108864
BOARD_VENDOR_BOOTIMAGE_PARTITION_SIZE := 67108864
BOARD_DTBOIMG_PARTITION_SIZE := 8388608

# Super partition, read back from the stock `lpdump` output (super.raw.img of
# X6850-15.1.2.180SP05). The device uses the plain AOSP `main` group for both
# slots, not a vendor-named group, and there is no separate `odm` partition:
# odm files live under /vendor/odm. The tr_* Transsion logical partitions are
# not built by LineageOS; the stock fstab marks them `nofail`.
BOARD_SUPER_PARTITION_SIZE := 10175676416
BOARD_SUPER_PARTITION_GROUPS := main
# Real limit of the stock group, read back with `lpdump super.raw.img`: both
# main_a and main_b report 10173579264 bytes. Without this lpmake has no group
# budget and the build stops before it starts.
BOARD_SUPER_PARTITION_main_GROUP_SIZE := 10173579264
BOARD_MAIN_PARTITION_LIST := odm_dlkm product system system_ext vendor vendor_dlkm
BOARD_MAIN_SIZE := 10173579264

# The stock init_boot_a GPT entry is never written (file_name: NONE,
# is_download: false), so the kernel ramdisk stays in boot.img.
BOARD_USES_METADATA_PARTITION := true
BOARD_USES_ODM_DLKIMAGE := true
BOARD_USES_VENDOR_DLKMIMAGE := true

BOARD_EROFS_PCLUSTER_SIZE := 262144

ifneq ($(WITH_GMS),true)
BOARD_PRODUCTIMAGE_FILE_SYSTEM_TYPE := ext4
BOARD_PRODUCTIMAGE_EXTFS_INODE_COUNT := -1
BOARD_PRODUCTIMAGE_PARTITION_RESERVED_SIZE := 614400000

BOARD_SYSTEMIMAGE_FILE_SYSTEM_TYPE := ext4
BOARD_SYSTEMIMAGE_EXTFS_INODE_COUNT := -1
BOARD_SYSTEMIMAGE_PARTITION_RESERVED_SIZE := 906969088

BOARD_SYSTEM_EXTIMAGE_FILE_SYSTEM_TYPE := ext4
BOARD_SYSTEM_EXTIMAGE_EXTFS_INODE_COUNT := -1
BOARD_SYSTEM_EXTIMAGE_PARTITION_RESERVED_SIZE := 92160000
else
BOARD_PRODUCTIMAGE_FILE_SYSTEM_TYPE := erofs
BOARD_SYSTEMIMAGE_FILE_SYSTEM_TYPE := erofs
BOARD_SYSTEM_EXTIMAGE_FILE_SYSTEM_TYPE := erofs
endif
BOARD_ODM_DLKMIMAGE_FILE_SYSTEM_TYPE := ext4
BOARD_VENDORIMAGE_FILE_SYSTEM_TYPE := erofs
BOARD_VENDOR_DLKMIMAGE_FILE_SYSTEM_TYPE := erofs

TARGET_COPY_OUT_ODM_DLKM := odm_dlkm
TARGET_COPY_OUT_PRODUCT := product
TARGET_COPY_OUT_SYSTEM_EXT := system_ext
TARGET_COPY_OUT_VENDOR := vendor
TARGET_COPY_OUT_VENDOR_DLKM := vendor_dlkm

# Platform
TARGET_BOARD_PLATFORM := mt6789
TARGET_BOOTLOADER_BOARD_NAME := Infinix-X6850
TARGET_NO_BOOTLOADER := true

# Properties
TARGET_SYSTEM_PROP += $(DEVICE_PATH)/configs/properties/system.prop
TARGET_VENDOR_PROP += $(DEVICE_PATH)/configs/properties/vendor.prop

# Recovery
BOARD_MOVE_GSI_AVB_KEYS_TO_VENDOR_BOOT := true
BOARD_MOVE_RECOVERY_RESOURCES_TO_VENDOR_BOOT := true
TARGET_RECOVERY_FSTAB := $(DEVICE_PATH)/rootdir/etc/fstab.mt6789
TARGET_RECOVERY_PIXEL_FORMAT := RGBX_8888
TARGET_USERIMAGES_USE_EXT4 := true
TARGET_USERIMAGES_USE_F2FS := true
BOARD_INCLUDE_RECOVERY_RAMDISK_IN_VENDOR_BOOT := true

# RIL
ENABLE_VENDOR_RIL_SERVICE := true

# SEPolicy
SYSTEM_EXT_PRIVATE_SEPOLICY_DIRS += $(DEVICE_PATH)/sepolicy/private
SYSTEM_EXT_PUBLIC_SEPOLICY_DIRS += $(DEVICE_PATH)/sepolicy/public
BOARD_VENDOR_SEPOLICY_DIRS += $(DEVICE_PATH)/sepolicy/vendor

# OTA assert
TARGET_OTA_ASSERT_DEVICE := X6850,Infinix-X6850

# Vendor Security Patch
BOOT_SECURITY_PATCH := $(VENDOR_SECURITY_PATCH)
VENDOR_SECURITY_PATCH := $(PLATFORM_SECURITY_PATCH)

# Verified Boot: the stock images are signed with SHA256_RSA2048. `boot` reports
# rollback index 2 at location 0, so mirror that to avoid tripping the
# bootloader's anti-rollback when the ROM is flashed over the stock build.
# LineageOS signs with its own test key; the device must be unlocked with
# verification disabled for these images to boot.
BOARD_AVB_ENABLE := true
BOARD_AVB_ALGORITHM := SHA256_RSA2048
BOARD_AVB_KEY_PATH := external/avb/test/data/testkey_rsa2048.pem

BOARD_AVB_BOOT_KEY_PATH := external/avb/test/data/testkey_rsa2048.pem
BOARD_AVB_BOOT_ALGORITHM := SHA256_RSA2048
BOARD_AVB_BOOT_ROLLBACK_INDEX := 2
BOARD_AVB_BOOT_ROLLBACK_INDEX_LOCATION := 0

BOARD_AVB_VBMETA_SYSTEM := product system system_ext
BOARD_AVB_VBMETA_SYSTEM_KEY_PATH := external/avb/test/data/testkey_rsa2048.pem
BOARD_AVB_VBMETA_SYSTEM_ALGORITHM := SHA256_RSA2048
BOARD_AVB_VBMETA_SYSTEM_ROLLBACK_INDEX := 1
BOARD_AVB_VBMETA_SYSTEM_ROLLBACK_INDEX_LOCATION := 2

BOARD_AVB_VBMETA_VENDOR := vendor
BOARD_AVB_VBMETA_VENDOR_KEY_PATH := external/avb/test/data/testkey_rsa2048.pem
BOARD_AVB_VBMETA_VENDOR_ALGORITHM := SHA256_RSA2048
BOARD_AVB_VBMETA_VENDOR_ROLLBACK_INDEX := 1
BOARD_AVB_VBMETA_VENDOR_ROLLBACK_INDEX_LOCATION := 3

BOARD_AVB_ODM_DLKM_ADD_HASHTREE_FOOTER_ARGS += --hash_algorithm sha256
BOARD_AVB_PRODUCT_ADD_HASHTREE_FOOTER_ARGS += --hash_algorithm sha256
BOARD_AVB_SYSTEM_ADD_HASHTREE_FOOTER_ARGS += --hash_algorithm sha256
BOARD_AVB_SYSTEM_EXT_ADD_HASHTREE_FOOTER_ARGS += --hash_algorithm sha256
BOARD_AVB_VENDOR_ADD_HASHTREE_FOOTER_ARGS += --hash_algorithm sha256
BOARD_AVB_VENDOR_DLKM_ADD_HASHTREE_FOOTER_ARGS += --hash_algorithm sha256

# VINTF
# Only the MTK framework-side fragment is inherited: the stock system is what
# requires vendor HALs, and this ROM replaces it with LineageOS, which does not
# need the Transsion camera/TP HALs that a per-device framework matrix would
# otherwise declare as required.
DEVICE_FRAMEWORK_COMPATIBILITY_MATRIX_FILE += \
    hardware/mediatek/vintf/mediatek_framework_compatibility_matrix.xml

# Device manifest: the stock merged manifest (49 HAL entries, target-level 6),
# copied verbatim into configs/vintf/manifest.xml and installed from there. The
# blob entry for vendor/etc/vintf/manifest.xml is removed from
# proprietary-files.txt so the two do not collide on install.
DEVICE_MANIFEST_FILE += $(CONFIGS_PATH)/vintf/manifest.xml

# Device compatibility matrix: stock, minus the <vendor-ndk>31 and <system-sdk>31
# entries that would demand an Android 12 baseline from an Android 16 system.
DEVICE_MATRIX_FILE += $(CONFIGS_PATH)/vintf/compatibility_matrix.xml

# VNDK
BOARD_VNDK_VERSION := current

# Wi-Fi
WPA_SUPPLICANT_VERSION := VER_0_8_X
BOARD_WPA_SUPPLICANT_DRIVER := NL80211
BOARD_HOSTAPD_DRIVER := NL80211
WIFI_DRIVER_FW_PATH_PARAM := "/dev/wmtWifi"
WIFI_DRIVER_FW_PATH_STA := "STA"
WIFI_DRIVER_FW_PATH_AP := "AP"
WIFI_DRIVER_FW_PATH_P2P := "P2P"
WIFI_DRIVER_STATE_CTRL_PARAM := "/dev/wmtWifi"
WIFI_DRIVER_STATE_ON := "1"
WIFI_DRIVER_STATE_OFF := "0"
WIFI_HAL_INTERFACE_COMBINATIONS := {{{STA}, 2}}
WIFI_HAL_INTERFACE_COMBINATIONS += ,{{{AP_BRIDGED}, 1},}
WIFI_HAL_INTERFACE_COMBINATIONS += ,{{{STA}, 1}, {{AP}, 1}}
WIFI_HAL_INTERFACE_COMBINATIONS += ,{{{STA}, 1}, {{P2P}, 1}}
WIFI_HAL_INTERFACE_COMBINATIONS += ,{{{STA}, 1}, {{NAN}, 1}}
WIFI_HIDL_UNIFIED_SUPPLICANT_SERVICE_RC_ENTRY := true

# Inherit the proprietary files
include vendor/infinix/X6850/BoardConfigVendor.mk
