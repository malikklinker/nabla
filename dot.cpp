// Independent exact reference for SPEC.md.
#include <algorithm>
#include <charconv>
#include <cstdint>
#include <iostream>
#include <string>
#include <string_view>
#include <vector>

using Vector = std::vector<std::int32_t>;

bool parse(std::string_view input, Vector& out) {
    if (input.empty()) return true;
    while (!input.empty()) {
        const auto comma = input.find(',');
        const auto token = input.substr(0, comma);
        if (token.empty() || out.size() == 16) return false;
        std::int32_t x;
        const auto end = token.data() + token.size();
        auto result = std::from_chars(token.data(), end, x);
        if (result.ec != std::errc{} || result.ptr != end) return false;
        out.push_back(x);
        if (comma == input.npos) return true;
        input.remove_prefix(comma + 1);
    }
    return false; // trailing comma
}

std::string decimal(__int128 value) {
    const bool negative = value < 0;
    if (negative) value = -value; // magnitude bounded by 2^66
    std::string digits;
    do {
        digits.push_back('0' + value % 10);
        value /= 10;
    } while (value);
    if (negative) digits.push_back('-');
    std::reverse(digits.begin(), digits.end());
    return digits;
}

int main(int argc, char** argv) {
    Vector a, b;
    if (argc != 3 || !parse(argv[1], a) || !parse(argv[2], b)) {
        std::cerr << "invalid input\n";
        return 2;
    }
    if (a.size() != b.size()) {
        std::cerr << "shape mismatch\n";
        return 3;
    }
    __int128 sum = 0;
    for (std::size_t i = 0; i < a.size(); ++i)
        sum += static_cast<__int128>(a[i]) * b[i];
    std::cout << decimal(sum) << '\n';
}
