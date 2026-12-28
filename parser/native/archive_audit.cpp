// Read-only bounded C++17 preflight. Usage: archive_audit <workers> < newline-delimited-paths.
#include <algorithm>
#include <array>
#include <atomic>
#include <cctype>
#include <cstdint>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <memory>
#include <mutex>
#include <openssl/evp.h>
#include <sstream>
#include <stdexcept>
#include <string>
#include <thread>
#include <unordered_set>
#include <vector>
#include <zlib.h>

namespace {
constexpr std::size_t MaxInflated = 128u * 1024u * 1024u;
const std::vector<std::string> Header = {"trip_id",
                                         "taxi_id",
                                         "trip_start_timestamp",
                                         "trip_end_timestamp",
                                         "trip_seconds",
                                         "trip_miles",
                                         "pickup_community_area",
                                         "dropoff_community_area",
                                         "fare",
                                         "tips",
                                         "tolls",
                                         "extras",
                                         "trip_total",
                                         "payment_type",
                                         "company"};
struct Result {
    std::string day, sha;
    std::size_t rows = 0, invalid = 0;
};

std::string checksum(const std::string &path) {
    std::ifstream in(path, std::ios::binary);
    if (!in)
        throw std::runtime_error("cannot read archive");
    std::unique_ptr<EVP_MD_CTX, decltype(&EVP_MD_CTX_free)> ctx(EVP_MD_CTX_new(), EVP_MD_CTX_free);
    if (!ctx || EVP_DigestInit_ex(ctx.get(), EVP_sha256(), nullptr) != 1)
        throw std::runtime_error("SHA initialization failed");
    std::array<char, 65536> buffer{};
    while (in) {
        in.read(buffer.data(), buffer.size());
        if (EVP_DigestUpdate(ctx.get(), buffer.data(), static_cast<std::size_t>(in.gcount())) != 1)
            throw std::runtime_error("SHA update failed");
    }
    if (!in.eof())
        throw std::runtime_error("read failed");
    unsigned char hash[EVP_MAX_MD_SIZE];
    unsigned int size = 0;
    if (EVP_DigestFinal_ex(ctx.get(), hash, &size) != 1 || size != 32)
        throw std::runtime_error("SHA finalization failed");
    std::ostringstream s;
    s << std::hex << std::setfill('0');
    for (unsigned int i = 0; i < size; ++i)
        s << std::setw(2) << static_cast<unsigned>(hash[i]);
    return s.str();
}

bool valid_utf8(const std::string &s) {
    for (std::size_t i = 0; i < s.size();) {
        unsigned char c = s[i++];
        unsigned n = 0, min = 0, value = 0;
        if (c < 128)
            continue;
        if ((c & 0xe0) == 0xc0) {
            n = 1;
            min = 0x80;
            value = c & 0x1f;
        } else if ((c & 0xf0) == 0xe0) {
            n = 2;
            min = 0x800;
            value = c & 0x0f;
        } else if ((c & 0xf8) == 0xf0) {
            n = 3;
            min = 0x10000;
            value = c & 7;
        } else
            return false;
        if (i + n > s.size())
            return false;
        while (n--) {
            unsigned char d = s[i++];
            if ((d & 0xc0) != 0x80)
                return false;
            value = (value << 6) | (d & 0x3f);
        }
        if (value < min || value > 0x10ffff || (value >= 0xd800 && value <= 0xdfff))
            return false;
    }
    return true;
}
std::string decompress(const std::string &path) {
    std::ifstream in(path, std::ios::binary | std::ios::ate);
    if (!in)
        throw std::runtime_error("gzip open failed");
    const auto length = in.tellg();
    if (length < 2 || static_cast<std::uintmax_t>(length) > MaxInflated)
        throw std::runtime_error("invalid compressed size");
    std::vector<unsigned char> bytes(static_cast<std::size_t>(length));
    in.seekg(0);
    if (!in.read(reinterpret_cast<char *>(bytes.data()), length) || bytes[0] != 0x1f || bytes[1] != 0x8b)
        throw std::runtime_error("invalid gzip signature");
    z_stream stream{};
    if (inflateInit2(&stream, 16 + MAX_WBITS) != Z_OK)
        throw std::runtime_error("gzip initialization failed");
    struct End {
        z_stream *stream;
        ~End() { inflateEnd(stream); }
    } guard{&stream};
    stream.next_in = bytes.data();
    stream.avail_in = static_cast<uInt>(bytes.size());
    std::array<unsigned char, 65536> buffer{};
    std::string text;
    for (;;) {
        stream.next_out = buffer.data();
        stream.avail_out = static_cast<uInt>(buffer.size());
        int status = inflate(&stream, Z_NO_FLUSH);
        std::size_t count = buffer.size() - stream.avail_out;
        if (text.size() + count > MaxInflated)
            throw std::runtime_error("inflate limit exceeded");
        text.append(reinterpret_cast<const char *>(buffer.data()), count);
        if (status == Z_STREAM_END) {
            // Python gzip permits zero padding and consecutive members, not trailing garbage.
            while (stream.avail_in > 0 && *stream.next_in == 0) {
                ++stream.next_in;
                --stream.avail_in;
            }
            if (stream.avail_in == 0)
                break;
            if (stream.avail_in < 2 || stream.next_in[0] != 0x1f || stream.next_in[1] != 0x8b)
                throw std::runtime_error("trailing garbage after gzip member");
            auto next = stream.next_in;
            auto remaining = stream.avail_in;
            if (inflateReset2(&stream, 16 + MAX_WBITS) != Z_OK)
                throw std::runtime_error("gzip reset failed");
            stream.next_in = next;
            stream.avail_in = remaining;
        } else if (status != Z_OK || (stream.avail_in == 0 && count == 0))
            throw std::runtime_error("gzip checksum or read failed");
    }
    if (!valid_utf8(text))
        throw std::runtime_error("invalid UTF-8");
    return text;
}

bool ascii_id(const std::string &s) {
    return !s.empty() && s.size() <= 16 &&
           std::all_of(s.begin(), s.end(), [](unsigned char c) { return c < 128; });
}
bool valid_day(const std::string &d) {
    if (d.size() != 10 || d[4] != '-' || d[7] != '-')
        return false;
    for (std::size_t i = 0; i < d.size(); ++i)
        if (i != 4 && i != 7 && !std::isdigit(static_cast<unsigned char>(d[i])))
            return false;
    int y = std::stoi(d.substr(0, 4)), m = std::stoi(d.substr(5, 2)), day = std::stoi(d.substr(8, 2));
    if (y < 1 || m < 1 || m > 12 || day < 1)
        return false;
    const int lengths[] = {31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31};
    return day <= lengths[m - 1] + (m == 2 && y % 4 == 0 && (y % 100 != 0 || y % 400 == 0));
}

Result audit(const std::string &path) {
    auto split = path.find_last_of("/\\");
    std::string name = path.substr(split == std::string::npos ? 0 : split + 1);
    if (name.size() != 17 || name.substr(10) != ".csv.gz" || !valid_day(name.substr(0, 10)))
        throw std::runtime_error("invalid archive name");
    Result r{name.substr(0, 10), checksum(path)};
    std::string text = decompress(path);
    std::unordered_set<std::string> seen;
    std::vector<std::string> fields;
    std::string field;
    bool quoted = false, closed = false, header = false;
    auto push = [&]() {
        if (fields.size() >= Header.size())
            throw std::runtime_error("too many columns");
        fields.push_back(std::move(field));
        field.clear();
        closed = false;
    };
    auto line = [&]() {
        if (fields.empty() && field.empty() && !closed)
            return; // blank record, as in csv.DictReader
        push();
        if (!header) {
            if (fields != Header)
                throw std::runtime_error("unexpected CSV header");
            header = true;
        } else {
            if (fields.size() != Header.size())
                throw std::runtime_error("wrong column count");
            if (!ascii_id(fields[0]) || !ascii_id(fields[1]))
                throw std::runtime_error("invalid ID");
            if (!seen.insert(fields[0]).second)
                throw std::runtime_error("duplicate trip ID");
            if (fields[2].substr(0, 10) != r.day)
                throw std::runtime_error("trip outside source day");
            if (!fields[3].empty() && fields[3] < fields[2])
                ++r.invalid;
            ++r.rows;
        }
        fields.clear();
    };
    for (std::size_t i = 0; i < text.size(); ++i) {
        if (field.size() > 1024u * 1024u)
            throw std::runtime_error("field size limit exceeded");
        char c = text[i];
        if (quoted) {
            if (c == '"') {
                if (i + 1 < text.size() && text[i + 1] == '"') {
                    field += '"';
                    ++i;
                } else {
                    quoted = false;
                    closed = true;
                }
            } else
                field += c;
            continue;
        }
        if (closed && c != ',' && c != '\r' && c != '\n')
            throw std::runtime_error("data after closing quote");
        if (c == ',') {
            push();
            continue;
        }
        if (c == '\n' || c == '\r') {
            if (c == '\r' && i + 1 < text.size() && text[i + 1] == '\n')
                ++i;
            line();
            continue;
        }
        if (c == '"' && field.empty() && !closed) {
            quoted = true;
            continue;
        }
        field += c;
    }
    if (quoted)
        throw std::runtime_error("unterminated CSV quote");
    if (!field.empty() || !fields.empty() || closed)
        line();
    if (!header || !r.rows)
        throw std::runtime_error("empty day");
    if (checksum(path) != r.sha)
        throw std::runtime_error("archive changed during preflight");
    return r;
}
} // namespace

int main(int argc, char **argv) {
    try {
        if (argc != 2)
            throw std::runtime_error("expected worker count");
        std::size_t used = 0;
        int workers = std::stoi(argv[1], &used);
        if (used != std::string(argv[1]).size() || workers < 1 || workers > 8)
            throw std::runtime_error("workers must be 1..8");
        std::vector<std::string> paths;
        std::string path;
        while (std::getline(std::cin, path)) {
            if (!path.empty() && path.back() == '\r')
                path.pop_back();
            if (path.empty())
                throw std::runtime_error("empty archive path");
            paths.push_back(path);
        }
        if (paths.empty())
            throw std::runtime_error("no archives");
        std::vector<Result> results(paths.size());
        std::atomic<std::size_t> next{0};
        std::atomic<bool> failed{false};
        std::mutex errors;
        std::string error;
        auto work = [&]() {
            while (!failed.load()) {
                auto index = next.fetch_add(1);
                if (index >= paths.size())
                    return;
                try {
                    results[index] = audit(paths[index]);
                } catch (const std::exception &e) {
                    std::lock_guard<std::mutex> guard(errors);
                    if (error.empty())
                        error = e.what();
                    failed.store(true);
                }
            }
        };
        std::vector<std::thread> pool;
        try {
            for (int j = 0; j < workers; ++j)
                pool.emplace_back(work);
        } catch (...) {
            failed = true;
            for (auto &t : pool)
                t.join();
            throw;
        }
        for (auto &t : pool)
            t.join();
        if (failed)
            throw std::runtime_error(error);
        std::unordered_set<std::string> days;
        for (const auto &r : results)
            if (!days.insert(r.day).second)
                throw std::runtime_error("duplicate archive day");
        for (const auto &r : results)
            std::cout << r.day << '\t' << r.sha << '\t' << r.rows << '\t' << r.invalid << '\n';
        return 0;
    } catch (const std::exception &e) {
        std::cerr << "Archive audit failed: " << e.what() << '\n';
        return 1;
    }
}
