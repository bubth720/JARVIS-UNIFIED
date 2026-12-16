#pragma once
// GENESIS 1.2 lot M: sealed model snapshot for the Linux tower profile.
//
// a02_snapshot.h (phone, 2 GiB cap) is pinned by the frozen V1 lock and stays byte-identical. This header adds
// the tower variant next to it: tower_sealed_snapshot() is the same function, statement for statement, with the
// tower cap (<= 24 GiB, Gemma 4 26B A4B Q4_K_M is ~17 GB) instead of the phone cap: same reserve-before-allocate
// budget, CLOEXEC memfd, copy-hash, F_SEAL_* seals, re-verification and second hash of the sealed bytes.
#include "a02_snapshot.h"

namespace jarvis_a02 {

constexpr std::int64_t kMaxTowerModelBytes = 24LL * 1024 * 1024 * 1024;

/** Reserve-before-allocate, tower cap. */
inline void require_tower_budget(std::int64_t size, std::int64_t budget) {
    if (size <= 0 || size > kMaxTowerModelBytes) throw std::runtime_error("A02_SIZE_REFUSED");
    if (budget < size + kBudgetMarginBytes) throw std::runtime_error("A02_MEMORY_BUDGET_REFUSED");
}

inline int tower_sealed_snapshot(const SnapshotRequest & r, const std::function<bool()> & stopped, SnapshotTrace * trace) {
    if (r.sourceFd < 0) throw std::runtime_error("A02_INVALID_FD");
    if (!is_lower_hex64(r.expectedSha256)) throw std::runtime_error("A02_DIGEST_FORMAT_REFUSED");
    require_tower_budget(r.exactSize, r.memoryBudgetBytes);
    struct stat source {};
    if (fstat(r.sourceFd, &source) != 0) throw std::runtime_error("A02_INVALID_FD");
    if (!S_ISREG(source.st_mode)) throw std::runtime_error("A02_SOURCE_TYPE_REFUSED");
    if (source.st_size != r.exactSize) throw std::runtime_error("A02_SIZE_REFUSED");
    if (stopped && stopped()) throw std::runtime_error("A02_CANCELLED");

    const int fd = create_memfd();
    bool fdOwned = true;
    try {
        if (ftruncate(fd, 0) != 0) throw std::runtime_error("A02_MEMFD_UNAVAILABLE");
        Sha256 copied;
        std::vector<unsigned char> block(1 << 20);
        std::int64_t offset = 0;
        for (;;) {
            if (stopped && stopped()) throw std::runtime_error("A02_CANCELLED");
            // pread: the caller's file offset is irrelevant and untouched.
            const ssize_t n = pread(r.sourceFd, block.data(), block.size(), offset);
            if (n < 0) { if (errno == EINTR) continue; throw std::runtime_error("A02_SOURCE_READ_REFUSED"); }
            if (n == 0) break;
            if (offset + n > r.exactSize) throw std::runtime_error("A02_SIZE_REFUSED");
            std::size_t written = 0;
            while (written < static_cast<std::size_t>(n)) {
                const ssize_t w = write(fd, block.data() + written, static_cast<std::size_t>(n) - written);
                if (w < 0) { if (errno == EINTR) continue; throw std::runtime_error("A02_SNAPSHOT_WRITE_REFUSED"); }
                if (w == 0) throw std::runtime_error("A02_SNAPSHOT_WRITE_REFUSED");
                written += static_cast<std::size_t>(w);
            }
            copied.update(block.data(), static_cast<std::size_t>(n));
            offset += n;
        }
        if (offset != r.exactSize) throw std::runtime_error("A02_SIZE_REFUSED");
        const std::string copiedHex = copied.hex();
        if (copiedHex != r.expectedSha256) throw std::runtime_error("A02_DIGEST_REFUSED");
        if (fcntl(fd, F_ADD_SEALS, kRequiredSeals) != 0) throw std::runtime_error("A02_SEALS_REFUSED");

        // Re-verify through the generic admission check, then hash the sealed bytes the loader will map.
        const int owned = duplicate_verified_fd(fd, r.exactSize);
        close(fd); fdOwned = false;
        try {
            Sha256 sealed;
            std::int64_t pos = 0;
            while (pos < r.exactSize) {
                if (stopped && stopped()) throw std::runtime_error("A02_CANCELLED");
                const std::size_t want = static_cast<std::size_t>(std::min<std::int64_t>(block.size(), r.exactSize - pos));
                const ssize_t n = pread(owned, block.data(), want, pos);
                if (n < 0 && errno == EINTR) continue;
                if (n <= 0) throw std::runtime_error("A02_SEALED_READ_REFUSED");
                sealed.update(block.data(), static_cast<std::size_t>(n));
                pos += n;
            }
            const std::string sealedHex = sealed.hex();
            if (sealedHex != r.expectedSha256) throw std::runtime_error("A02_SEALED_DIGEST_REFUSED");
            struct stat st {};
            if (fstat(owned, &st) != 0) throw std::runtime_error("A02_SEALED_READ_REFUSED");
            if (trace) {
                trace->size = r.exactSize; trace->copiedSha256 = copiedHex; trace->sealedSha256 = sealedHex;
                trace->seals = fcntl(owned, F_GET_SEALS);
                trace->inode = static_cast<unsigned long long>(st.st_ino);
                trace->device = static_cast<unsigned long long>(st.st_dev);
            }
            return owned;
        } catch (...) { close(owned); throw; }
    } catch (...) {
        if (fdOwned) close(fd);
        throw;
    }
}

}  // namespace jarvis_a02
