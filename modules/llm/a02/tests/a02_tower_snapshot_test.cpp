// GENESIS 1.2 lot M: tower snapshot suite (Linux host). The tower cap admits what the phone cap refuses,
// never more than 24 GiB, and keeps every other check of the phone snapshot (budget, hash, seals).
#include "../native/a02_tower_snapshot.h"
#include <cstdio>
#include <cstdlib>
#include <string>
#include <vector>

static int failures = 0, passed = 0;
#define EXPECT(cond, name) do { if (cond) { ++passed; } else { ++failures; std::fprintf(stderr, "FAIL %s (%s:%d)\n", name, __FILE__, __LINE__); } } while (0)

static std::string sha(const std::string & s) { jarvis_a02::Sha256 h; h.update(s.data(), s.size()); return h.hex(); }
static std::string refusal(const jarvis_a02::SnapshotRequest & r, bool tower) {
    try { int fd = tower ? jarvis_a02::tower_sealed_snapshot(r, {}, nullptr) : jarvis_a02::sealed_snapshot(r, {}, nullptr);
          close(fd); return "ADMITTED"; }
    catch (const std::exception & e) { return e.what(); }
}

int main() {
    const std::string content(2 * 1024 * 1024 + 5, 'T');
    const char * dir = std::getenv("A02_TMPDIR");
    std::string pattern = std::string(dir ? dir : "/tmp") + "/a02-tower-XXXXXX";
    std::vector<char> name(pattern.begin(), pattern.end()); name.push_back('\0');
    int fd = mkstemp(name.data());
    if (fd < 0 || write(fd, content.data(), content.size()) != static_cast<ssize_t>(content.size())) return 2;
    close(fd);
    int src = open(name.data(), O_RDONLY | O_CLOEXEC);
    jarvis_a02::SnapshotRequest ok; ok.sourceFd = src; ok.exactSize = static_cast<std::int64_t>(content.size());
    ok.expectedSha256 = sha(content); ok.memoryBudgetBytes = 512LL * 1024 * 1024;

    jarvis_a02::SnapshotTrace trace;
    int sealed = jarvis_a02::tower_sealed_snapshot(ok, {}, &trace);
    EXPECT(trace.copiedSha256 == ok.expectedSha256 && trace.sealedSha256 == ok.expectedSha256, "tower-trace-digests");
    EXPECT((trace.seals & jarvis_a02::kRequiredSeals) == jarvis_a02::kRequiredSeals, "tower-seals");
    EXPECT(pwrite(sealed, "X", 1, 0) == -1, "tower-sealed-write-refused");
    close(sealed);

    jarvis_a02::SnapshotRequest big = ok; big.exactSize = jarvis_a02::kMaxModelBytes + 1;
    EXPECT(refusal(big, false) == "A02_SIZE_REFUSED", "phone-cap-unchanged");
    EXPECT(refusal(big, true) == "A02_MEMORY_BUDGET_REFUSED", "tower-cap-admits-size-then-budget-decides");
    big.memoryBudgetBytes = 2 * jarvis_a02::kMaxTowerModelBytes;
    EXPECT(refusal(big, true) == "A02_SIZE_REFUSED", "tower-size-checked-against-file");
    big.exactSize = jarvis_a02::kMaxTowerModelBytes + 1;
    EXPECT(refusal(big, true) == "A02_SIZE_REFUSED", "size-over-tower-max");
    jarvis_a02::SnapshotRequest bad = ok; bad.expectedSha256[0] = bad.expectedSha256[0] == 'a' ? 'b' : 'a';
    EXPECT(refusal(bad, true) == "A02_DIGEST_REFUSED", "tower-digest-refused");
    bad = ok; bad.memoryBudgetBytes = ok.exactSize;
    EXPECT(refusal(bad, true) == "A02_MEMORY_BUDGET_REFUSED", "tower-budget-margin");
    bad = ok; bad.sourceFd = -1;
    EXPECT(refusal(bad, true) == "A02_INVALID_FD", "tower-invalid-fd");
    close(src); unlink(name.data());
    std::printf("{\"suite\":\"a02-tower-snapshot\",\"passed\":%d,\"failed\":%d}\n", passed, failures);
    return failures == 0 ? 0 : 1;
}
