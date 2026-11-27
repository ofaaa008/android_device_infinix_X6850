#include <string>
#include <string_view>
#include <android-base/file.h>
#include <android-base/strings.h>
#include <android-base/unique_fd.h>

namespace android {
namespace base {
// Signature lama: std::string Trim(const std::string&)
std::string Trim(const std::string& s) {
    return Trim(std::string_view(s));
}
// Signature lama: bool WriteStringToFd(const std::string&, borrowed_fd)
bool WriteStringToFd(const std::string& content, borrowed_fd fd) {
    return WriteStringToFd(std::string_view(content), fd);
    
bool WriteStringToFd(const std::string& content, borrowed_fd fd) {
  return WriteStringToFd(std::string_view(content), fd);
}
}  // namespace base
}  // namespace android
