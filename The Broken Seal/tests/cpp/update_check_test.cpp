// Which release the launcher offers as an update and shows in What's New (launcher/launcher_online.h), from made-up answers of GitHub.
// Built twice, for a fork: as v1.0.0, which must never hear of a pre-release, and as v1.1.0-beta1, which hears of everything.
#include "../../../launcher/launcher_online.h"

namespace {

using namespace gsr_online;

int g_failed = 0;

struct Made { const char* tag; bool prerelease; };

// As GitHub lists them, the last published first.
std::string answer(const std::vector<Made>& releases) {
    std::string out = "[";
    for (const auto& r : releases) {
        const std::string tag = r.tag;
        if (out.size() > 1) out += ",";
        out += R"({"tag_name":")" + tag + R"(","name":"Release )" + tag + R"(","draft":false,"prerelease":)" + (r.prerelease ? "true" : "false") +
               R"(,"body":"notes of )" + tag + R"(","html_url":"page","assets":[)";
        const char* comma = "";
        for (const char* file : {"windows-x64.zip", "linux-x64.zip", "linux-arm64.zip", "macos-arm64.zip", "android.apk"}) {
            const std::string name = "GoldenSunRecompiled-" + std::string(file);
            out += comma + (R"({"name":")" + name) + R"(","size":5,"digest":"sha256:)" + std::string(64, 'a') +
                   R"(","browser_download_url":"https://github.com/fork/GSRecomp/releases/download/)" + tag + "/" + name + R"("})";
            comma = ",";
        }
        out += "]}";
    }
    return out + "]";
}

// `newest`: what What's New shows; `offered`: what is offered as an update. "" for nothing.
void check(const char* what, const std::vector<Made>& releases, const std::string& newest, const std::string& offered) {
    const std::string reply = answer(releases);
    Json root;
    Release notes;
    std::string error;
    const bool shown = read_newest_release(reply, &root, &notes, &error);
    if ((shown ? notes.tag : "") != newest || (shown && notes.notes != "notes of " + newest)) {
        ++g_failed;
        std::fprintf(stderr, "FAIL %s %s: What's New shows '%s', not '%s'\n", kReleaseVersion, what, notes.tag.c_str(), newest.c_str());
    }
    for (const auto platform : {ReleasePlatform::Windows, ReleasePlatform::Linux, ReleasePlatform::LinuxArm64, ReleasePlatform::MacOS,
                                ReleasePlatform::Android}) {
        Release release;
        const bool found = parse_newest_release(reply, platform, false, &release, &error) && is_newer_release(release);
        const std::string got = found ? release.tag : "";
        if (got == offered && (!found || automatic_asset(release))) continue;
        ++g_failed;
        std::fprintf(stderr, "FAIL %s %s, system %d: offers '%s', not '%s'\n", kReleaseVersion, what, static_cast<int>(platform), got.c_str(),
                     offered.c_str());
    }
}

}  // namespace

int main() {
    const bool beta = std::string_view(kReleaseVersion) != "v1.0.0";
    check("no releases", {}, "", "");
    check("only itself", {{"v1.0.0", false}}, "v1.0.0", "");
    check("a beta before the full release", {{"v1.1.0-beta2", true}, {"v1.0.0", false}}, beta ? "v1.1.0-beta2" : "v1.0.0",
          beta ? "v1.1.0-beta2" : "");
    check("two betas before a fix", {{"v1.2.0-beta1", true}, {"v1.1.0-beta2", true}, {"v1.0.1", false}, {"v1.0.0", false}},
          beta ? "v1.2.0-beta1" : "v1.0.1", beta ? "v1.2.0-beta1" : "v1.0.1");
    check("only betas", {{"v1.1.0-beta2", true}, {"v1.1.0-beta1", true}}, beta ? "v1.1.0-beta2" : "", beta ? "v1.1.0-beta2" : "");
    check("a beta not marked as pre-release", {{"v1.1.0-beta2", false}, {"v1.0.1", false}}, beta ? "v1.1.0-beta2" : "v1.0.1",
          beta ? "v1.1.0-beta2" : "v1.0.1");
    check("a fix after two betas", {{"v1.0.1", false}, {"v1.1.0-beta2", true}, {"v1.1.0-beta1", true}, {"v1.0.0", false}},
          beta ? "v1.1.0-beta2" : "v1.0.1", beta ? "v1.1.0-beta2" : "v1.0.1");
    check("a fix of the old version after the next one", {{"v1.0.2", false}, {"v1.1.0", false}, {"v1.0.0", false}}, "v1.1.0", "v1.1.0");
    check("a tag that is no version", {{"tools", false}, {"v1.1.0beta1", false}, {"v1.1.1", false}, {"v1.0.0", false}}, "v1.1.1", "v1.1.1");
    check("only a tag that is no version", {{"v1.1.0beta1", false}}, "", "");
    check("the beta's full release", {{"v1.1.0", false}, {"v1.1.0-beta1", true}, {"v1.0.0", false}}, "v1.1.0", "v1.1.0");

    if (std::string_view(kReleasesApiPath).ends_with("per_page=1")) {
        ++g_failed;
        std::fprintf(stderr, "FAIL only one release is asked for: a pre-release would hide the full one behind it\n");
    }
    if (!g_failed) std::printf("update_check %s: ok\n", kReleaseVersion);
    return g_failed != 0;
}
