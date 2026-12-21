// The seed only needs to translate the trusted compiler source.
// Stage 1 parses user input. Both rely on the C compiler for name checks.
use std::{
    io::{self, Read},
    process,
};
fn fail(i: usize, msg: &str) -> ! {
    eprintln!("E001 byte {i}: {msg}");
    process::exit(1)
}
fn main() {
    let mut src = String::new();
    io::stdin().read_to_string(&mut src).unwrap();
    let mut i = 0;
    let mut out = String::new();
    while i < src.len() {
        let rest = &src[i..];
        let b = rest.as_bytes()[0];
        if rest.starts_with("//") {
            i += rest.find('\n').unwrap_or(rest.len());
            continue;
        }
        if b.is_ascii_whitespace() {
            i += 1;
            continue;
        }
        if b == b'"' {
            let len = rest[1..]
                .find('"')
                .unwrap_or_else(|| fail(i, "unterminated text"))
                + 2;
            if rest[..len].contains('\\') {
                fail(i, "escapes unsupported")
            }
            out.push_str(&rest[..len]);
            i += len;
        } else if b.is_ascii_alphabetic() || b == b'_' {
            let n = rest
                .bytes()
                .take_while(|b| b.is_ascii_alphanumeric() || *b == b'_')
                .count();
            let word = &rest[..n];
            i += n;
            match word {
                "fn" | "var" => out.push_str("I"),
                "let" => out.push_str("const I"),
                "if" | "else" | "while" | "return" => out.push_str(word),
                _ => {
                    if src[i..].trim_start().starts_with(':') {
                        out.push_str("I ")
                    }
                    out.push_str("n_");
                    out.push_str(word)
                }
            }
        } else if rest.starts_with("->") || b == b':' {
            i += if b == b':' { 1 } else { 2 };
            i = src.len() - src[i..].trim_start().len();
            if !src[i..].starts_with("i64") {
                fail(i, "expected i64")
            }
            i += 3;
        } else if b.is_ascii_digit() {
            let n = rest.bytes().take_while(u8::is_ascii_digit).count();
            out.push_str(&rest[..n]);
            out.push_str("LL");
            i += n;
        } else if let Some(op) = ["==", "!=", "<=", ">=", "&&", "||"]
            .iter()
            .find(|s| rest.starts_with(**s))
        {
            out.push_str(op);
            i += 2;
        } else if b"(){};,=+-*<>!".contains(&b) {
            out.push(b as char);
            i += 1
        } else {
            fail(i, "unknown token")
        }
        out.push(if b == b';' || b == b'{' || b == b'}' {
            '\n'
        } else {
            ' '
        });
    }
    print!("{out}");
}
