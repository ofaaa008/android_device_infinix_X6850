#include <map>
#include <string>
#include <string_view>

#include <android-base/file.h>
#include <android-base/strings.h>
#include <android-base/unique_fd.h>

namespace android {
namespace base {

// The prebuilt sensors multihal and usb@1.2 HALs were linked against libbase
// entry points that take a std::string. Current libbase only exports the
// std::string_view forms, so provide the older signatures for those blobs.

bool WriteStringToFd(const std::string& content, borrowed_fd fd) {
    return WriteStringToFd(std::string_view(content), fd);
}

std::string Trim(const std::string& s) {
    return std::string(Trim(std::string_view(s)));
}

}  // namespace base

namespace hardware {
namespace details {

// The silead fingerprint HAL registers its binder constructors here. The map
// itself is no longer exported by libhidlbase, so provide the storage; only
// the map header is shared between the blob and this library.
std::map<std::string, void*> gBnConstructorMap;

}  // namespace details
}  // namespace hardware
}  // namespace android
