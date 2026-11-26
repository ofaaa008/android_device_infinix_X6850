# X6850 private policy

Empty on purpose. `BoardConfig.mk` points `SYSTEM_EXT_PRIVATE_SEPOLICY_DIRS`
here, and the build fails if the directory is missing, so it is kept in git.

Rules go here only when a stock-only type has to be hidden from the public
policy. Everything device specific belongs in `vendor/file_contexts` until the
first boot produces real AVC denials.
