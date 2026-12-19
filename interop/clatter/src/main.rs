//! A PQNoise peer built on the Rust crate `clatter`, used to check the post-quantum patterns of
//! the AXL Python reference against an independent implementation (python/tests/test_pq_interop.py).
//!
//! Usage: axl-pq-interop <pqNN|pqXX|pqIK|pqKK> <initiator|responder>
//! Lines on stdin/stdout, values in hex:
//!   out  S <static public key or ->      in   RS <peer static public key or ->
//!   M <handshake message>, in turn; after reading one, out  P <payload>
//!   out  H <handshake hash>   out  T <transport message>   in  T <transport message>   out  P <plaintext>
//!
//! AXL was conceived by Stijn Mollemans. See NOTICE.
use std::io::{self, BufRead, Write};

use clatter::bytearray::ByteArray;
use clatter::crypto::cipher::ChaChaPoly;
use clatter::crypto::hash::Blake2s;
use clatter::crypto::kem::rust_crypto_ml_kem::MlKem1024;
use clatter::handshakepattern::{noise_pqik, noise_pqkk, noise_pqnn, noise_pqxx};
use clatter::traits::{Handshaker, Kem};
use clatter::PqHandshake;

type Hs = PqHandshake<MlKem1024, MlKem1024, ChaChaPoly, Blake2s>;

fn read_line(tag: &str) -> Vec<u8> {
    let mut line = String::new();
    io::stdin().lock().read_line(&mut line).expect("stdin");
    let line = line.trim();
    let (t, v) = line.split_once(' ').expect("line must be '<tag> <hex>'");
    assert_eq!(t, tag, "unexpected line {line}");
    if v == "-" { Vec::new() } else { hex::decode(v).expect("hex") }
}

fn out(tag: &str, data: &[u8]) {
    let v = if data.is_empty() { "-".to_string() } else { hex::encode(data) };
    println!("{tag} {v}");
    io::stdout().flush().unwrap();
}

fn main() {
    let args: Vec<String> = std::env::args().collect();
    let (name, initiator) = (args[1].as_str(), args[2] == "initiator");
    let pattern = match name {
        "pqNN" => noise_pqnn(),
        "pqXX" => noise_pqxx(),
        "pqIK" => noise_pqik(),
        "pqKK" => noise_pqkk(),
        _ => panic!("unknown pattern"),
    };
    let s = if name == "pqNN" { None } else { Some(MlKem1024::genkey().unwrap()) };
    out("S", s.as_ref().map(|k| k.public.as_slice()).unwrap_or(&[]));
    let peer = read_line("RS");
    // the peer's static key is known beforehand only where the pattern says so
    let known = match (name, initiator) {
        ("pqIK", true) | ("pqKK", _) => true,
        _ => false,
    };
    let rs = if known { Some(<MlKem1024 as Kem>::PubKey::from_slice(&peer)) } else { None };
    let mut hs = Hs::new(pattern, b"AXL/1", initiator, s, None, rs, None).unwrap();
    let mut buf = vec![0u8; 65535];
    let mut pay = vec![0u8; 65535];
    let mut n = 0;
    while !hs.is_finished() {
        if hs.is_write_turn() {
            let len = hs.write_message(format!("rust-{n}").as_bytes(), &mut buf).unwrap();
            out("M", &buf[..len]);
        } else {
            let msg = read_line("M");
            let len = hs.read_message(&msg, &mut pay).unwrap();
            out("P", &pay[..len]);
        }
        n += 1;
    }
    let mut t = hs.finalize().unwrap();
    out("H", t.get_handshake_hash().as_slice());
    let len = t.send(b"from-rust", &mut buf).unwrap();
    out("T", &buf[..len]);
    let msg = read_line("T");
    let len = t.receive(&msg, &mut pay).unwrap();
    out("P", &pay[..len]);
}
