#
# SPDX-FileCopyrightText: The LineageOS Project
# SPDX-License-Identifier: Apache-2.0
#

# Inherit from those products. Most specific first.
$(call inherit-product, $(SRC_TARGET_DIR)/product/core_64_bit.mk)
$(call inherit-product, $(SRC_TARGET_DIR)/product/full_base_telephony.mk)

# Inherit some common Lineage stuff.
$(call inherit-product, vendor/lineage/config/common_full_phone.mk)

# Inherit from X6850 device
$(call inherit-product, device/infinix/X6850/device.mk)

PRODUCT_NAME := lineage_X6850
PRODUCT_DEVICE := X6850
PRODUCT_MANUFACTURER := INFINIX
PRODUCT_BRAND := Infinix
# Stock `ro.product.vendor.model`; keeping it identical avoids a Settings/OTA
# mismatch against the firmware this tree is built from.
PRODUCT_MODEL := Infinix X6850

# Stock identity of the matching X6850-15.1.2.180SP05(BASE001PF001AZ) firmware.
PRODUCT_GMS_CLIENTID_BASE := android-transsion
PRODUCT_SYSTEM_NAME := X6850-OP
PRODUCT_SYSTEM_DEVICE := Infinix-X6850

PRODUCT_BUILD_PROP_OVERRIDES += \
    BuildDesc="sys_tssi_64_armv82_infinix-user 15 AP3A.240905.015.A2 991860 dev-keys" \
    BuildFingerprint=Infinix/X6850-OP/Infinix-X6850:15/AP3A.240905.015.A2/180004:user/release-keys \
    DeviceName=$(PRODUCT_SYSTEM_DEVICE) \
    DeviceProduct=$(PRODUCT_SYSTEM_NAME)

# Time
LINEAGE_VERSION_APPEND_TIME_OF_DAY := true
