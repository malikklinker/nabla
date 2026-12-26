// One already validated dot per invocation. Signed inputs arrive as raw bits.
struct Inputs {
    n: u32,
    a: array<u32, 16>,
    b: array<u32, 16>,
}

@group(0) @binding(0) var<storage, read> cases: array<Inputs>;
@group(0) @binding(1) var<storage, read_write> results: array<vec4<u32>>;
override narrow_control: u32 = 0u;

const SIGN = 0x80000000u;
const MASK = 0xffffu;

fn magnitude(bits: u32) -> u32 {
    return select(bits, 0u - bits, (bits & SIGN) != 0u);
}

// Low word first. The middle word can wrap on either addition.
fn add96(a: vec3<u32>, b: vec3<u32>) -> vec3<u32> {
    let lo = a.x + b.x;
    let partial = a.y + b.y;
    let mid = partial + select(0u, 1u, lo < a.x);
    let carry = (partial < a.y) || (mid < partial);
    return vec3<u32>(lo, mid, a.z + b.z + select(0u, 1u, carry));
}

fn product(a: u32, b: u32) -> vec3<u32> {
    let x = magnitude(a);
    let y = magnitude(b);
    // Each base-65536 digit is already widened to u32 before multiplication.
    let ll = (x & MASK) * (y & MASK);
    let lh = (x & MASK) * (y >> 16u);
    let hl = (x >> 16u) * (y & MASK);
    let hh = (x >> 16u) * (y >> 16u);
    let middle = (ll >> 16u) + (lh & MASK) + (hl & MASK);
    let lo = (ll & MASK) | (middle << 16u);
    let hi = hh + (lh >> 16u) + (hl >> 16u) + (middle >> 16u);
    let value = vec3<u32>(lo, hi, 0u);
    if ((a ^ b) & SIGN) != 0u {
        return add96(~value, vec3<u32>(1u, 0u, 0u));
    }
    return value;
}

@compute @workgroup_size(1)
fn main(@builtin(global_invocation_id) id: vec3<u32>) {
    let k = id.x;
    var sum = vec3<u32>(0u);
    for (var i = 0u; i < cases[k].n; i++) {
        sum = add96(sum, product(cases[k].a[i], cases[k].b[i]));
        if narrow_control != 0u {
            // Deliberately wrong variant: keep only a signed 64-bit sum.
            sum.z = select(0u, 0xffffffffu, (sum.y & SIGN) != 0u);
        }
    }
    // The fourth word distinguishes a computed zero from an unwritten record.
    results[k] = vec4<u32>(sum, k + 1u);
}
