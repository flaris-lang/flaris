# Flaris standard libraries

The standard libraries, developer tools, examples, documentation and benchmarks for
**[Flaris](https://www.flaris-lang.org)** — an embeddable, fiber-based async
scripting language that compiles to portable bytecode and runs on a compact C11 VM.

Everything here is MIT licensed and written in Flaris itself, so the libraries
double as a decent read if you want to see what the language looks like in
anger.

> The Flaris VM (`flarisvm`) is a separate, proprietary component distributed as
> a binary from [flaris-lang.org](https://www.flaris-lang.org). See
> [LICENSE](LICENSE) for what these terms do and do not cover.

## Getting started

Install the VM:

```bash
curl -fsSL https://www.flaris-lang.org/install.sh | sh
```

Then import a library by name — no path, no build step:

```js
import { CSV } from library("CSV", "1.0");

fn Main() {
    let rows = CSV.Parse("name,age\nada,36\nalan,41");
    Console.WriteLine(rows[0].name);   // ada
    return 0;
}
```

Libraries resolve from your per-user library folder (`~/.flaris/libs`, or
`%USERPROFILE%\.flaris\libs` on Windows), which the installer populates.

## Working on a library

The installer puts pre-built libraries in your per-user folder, so you only need
to rebuild one you have actually changed:

```bash
flarisvm --compile libs/CSV.fls ~/.flaris/libs/CSV.flx
flarisvm ./tests/test_csv.fls
```

Or keep your build local and point the VM at it, leaving the installed copies
untouched:

```bash
flarisvm --compile libs/CSV.fls ./CSV.flx
flarisvm --libs=. ./tests/test_csv.fls
```

`.flx` files are build artifacts and are not committed. Official releases are
Ed25519-signed; a locally compiled library is unsigned, which the VM accepts
unless it is run with `--require-signed`.

## Running the tests

Each library has a test in `tests/`, and every test file ends with a benchmark
section.

```bash
flarisvm ./tests/test_csv.fls
```

Three libraries bind native code through FFI and need the unsafe flag —
`SQLite`, `Postgres` and `Redis`. Every other library runs in the default
sandbox:

```bash
flarisvm ./tests/test_sqlite.fls --unsafe
```

## The libraries

84 libraries, all pure Flaris unless noted:

**Data & formats** — `CSV`, `XML`, `BinaryIO`, `BitConverter`, `Config`,
`Template`, `Lexer`, `Protobuf` (proto3 wire codec and `.proto` reader), `Cbor`
(RFC 8949 binary encoding, deterministic encoder and diagnostic notation),
`MsgPack` (MessagePack, shaped like `Cbor`, with ext types and timestamps),
`Diff` (minimal line diffs, `diff -u` output and a patch applier), `Markdown`
(CommonMark 0.31.2 to HTML, safe by default, optional GFM tables and task lists)

**Compression & archives** — `Deflate`, `Zip`, `Tar` (ustar/pax, plain or gzip),
`Zstd` (Zstandard decompression, RFC 8878), `Lz4` (LZ4 frames and raw blocks,
both ways)

**Numbers** — `BigInt`, `Decimal`, `Complex`, `Numerics`, `Control` (PID, Kalman
filter, IMU orientation), `Math3D` (vectors, quaternions, 4×4 transforms)

**Collections & structure** — `Linq`, `Graph`, `Treemap`, `Cache`,
`StringBuilder`

**Web & network** — `Http`, `Https`, `HttpServer`, `HttpUtil`, `Router`,
`OpenApi`, `WebSocket`, `Jwt`, `Ssh`, `Connect` (Connect RPC over HTTP/1.1),
`Mqtt` (MQTT 3.1.1 and 5.0 client), `Smtp` (send mail, STARTTLS, DKIM),
`Metrics` (Prometheus counters, gauges and histograms, served at `/metrics`)

**Security** — `CryptoKit` (HKDF, PBKDF2, TOTP/HOTP, Argon2id password hashing,
sealed blobs, streaming MD5/SHA-1/SHA-256/SHA-384/SHA-512/SHA-3/Keccak-256/SHAKE),
`OAuth` (OAuth 2.0 and OpenID Connect client: discovery, authorization code
with PKCE, client credentials, refresh, ID token validation), `X509`
(certificates and chains to trusted roots, host names, PEM, and RSA, RSA-PSS,
ECDSA P-256/P-384 and Ed25519 signature verification)

**Data stores** — `SQLite`, `Postgres`, `Redis` (through FFI), and `PgWire`
and `Resp`, pure-Flaris PostgreSQL and Redis clients that speak the wire
protocol directly and need no plugin, and `S3` (Amazon S3 and S3-compatible
object storage, with AWS Signature V4 signing for any AWS service)

**System & tooling** — `Argparse`, `Process`, `Logger`, `Profiler`, `Datetime`,
`Promise`, `Signals`, `Sync` (Mutex/Semaphore/RWLock/Channel for fibers),
`Ntp` (SNTP client: clock offset and round-trip over UDP), `Cron` (cron
expressions: next fire times and scheduled callbacks), `ConsoleMenu`,
`Test`, `Util`

**Serial & cellular** — `Modem` (AT transport plus 3GPP 27.007/27.005: SIM and
PIN, signal, registration, operator scan, SMS in PDU mode, data contexts, USSD
and call control), `GPS` (NMEA 0183 parser and serial receiver: GGA/RMC/GSA/
GSV/VTG/GLL/ZDA with checksum verification, decimal-degree conversion and fix
tracking over `Stream.OpenSerial`)

**Hardware** — `I2c`, `Spi` (chips on Linux I2C and SPI buses, through i2c-tools
and spi-tools), `Gpio` (GPIO lines on Linux: read, drive and watch for edges, through
libgpiod's tools), `RaspberryPi` (the board: model, temperature, throttling,
fan, the 40-pin header and a setup check, Pi 3 to Pi 5), `Modbus` (client and
server, TCP and RTU over serial), `Crc` (any CRC by name from the reveng
catalogue's 112, or by its parameters), `Framing` (COBS and SLIP packet
framing, one-shot or a streaming decoder for serial reads), `HexFile` (Intel HEX
and S-record firmware images, read and write)

**Media** — `Graphics`, `Audio`, `QRCode`, `Png`, `Tiff`, `Pdf`, `Jpeg` (baseline
and progressive JPEG decoder, pixel-exact with libjpeg-turbo)

**AI** — `AI` (Ollama client), `ML` (train and run neural networks; k-means, PCA,
k-nearest neighbours), `Onnx` (run models trained in PyTorch or Keras), `Mcp`
(Model Context Protocol server over stdio: expose tools, resources and prompts
to an LLM client)

Only `SQLite`, `Postgres` and `Redis` require `--unsafe`, because they bind
their C client libraries through FFI. Every other library, `BinaryIO`,
`WebSocket`, `PgWire` and `Resp` included, runs in the default sandbox.

## Native plugins (FFI)

`SQLite`, `Postgres` and `Redis` bind to their C client libraries through a
small shim, and `ffi/` holds the source for all three plus the plugin ABI
header:

```bash
gcc -shared -fPIC -I ffi -o sqlite_ffi.so ffi/sqlite_ffi.c -lsqlite3
```

Or use the helper script:

```bash
# system sqlite (default)
./ffi/build_sqlite_ffi.sh --system

# vendored sqlite amalgamation (no -lsqlite3 dependency)
./ffi/build_sqlite_ffi.sh --vendored --sqlite-dir third_party/sqlite
```

For vendored mode, place `sqlite3.c` and `sqlite3.h` from the open source
SQLite project (GitHub mirror or sqlite.org amalgamation release) in
`third_party/sqlite/`.

`ffi/ffi_object.h` is the only header a plugin needs to include - see the
[FFI guide](doc/ffi.md) for the marshalling rules and for writing your own.

## Performance

`bench/` holds a reproducible cross-language benchmark suite. Run `./run_bench.sh`
there; every language other than Flaris itself is optional and simply omitted if
it is not installed.

Flaris starts every function in its bytecode interpreter and, on ARM64 and
x86-64, compiles the ones that run hot to native code. The JIT is on by default;
`--jit-disable` keeps everything in the interpreter. On integer kernels (fib,
sieve, collatz), averaged against C on an Apple M5, VM 1.3.0.0
([2026-12-18 snapshot](bench/results/2026-12-18-apple-m5-arm64.md), a subset
of its runtimes):

| Runtime | avg ×C |
| ------- | -----: |
| C (clang -O2) | 1.0x |
| Zig (ReleaseFast) | 1.1x |
| Rust (rustc -O) | 1.1x |
| Java (HotSpot) | 1.4x |
| C# (.NET, RyuJIT) | 1.5x |
| Go | 1.5x |
| Swift (swiftc -O) | 1.9x |
| Nim | 2.0x |
| Bun (JavaScriptCore) | 2.2x |
| **Flaris** (JIT, the default) | **2.3x** |
| LuaJIT | 4.5x |
| Node/V8 | 5.8x |
| **Flaris** (interpreter, `--jit-disable`) | **8.3x** |
| Lua | 14.8x |
| Luau | 18.4x |
| QuickJS | 27.0x |
| Python 3 | 39.9x |
| Rhai | 316.7x |

Node/V8's average is dragged down almost entirely by collatz, where
JavaScript's doubles cost it 12×. Rust, C and C# take part in the integer
kernels and the file I/O tests only. The scenarios and standard benchmarks in
[bench/README.md](bench/README.md) cover ordinary object-heavy code (allocation
churn, arrays of objects, method calls).

On workloads that spend their time in the C builtins the picture shifts up a
tier: parsing an 18 MB JSON document, Flaris is behind Bun, Node/V8 and Zig and
ahead of Go, CPython, QuickJS, Nim and Swift; scanning 9.8 MB for dates with a
regex it is third, behind the two JavaScript engines and ahead of Java, CPython,
QuickJS, Nim, Go and Swift. Peak memory is measured too: 20 MB for the string
build against Node's 144 MB, 16 MB for the 10 M-element sieve against Lua's
239 MB, and 115 MB parsing that JSON document, against Go's 105 MB and Node's
179 MB.

Full numbers, methodology and the caveats that matter are in
[bench/README.md](bench/README.md), with dated snapshots in
[bench/results/](bench/results/).

## Documentation

- [Language guide](doc/guide.md) — tutorial: syntax, types, classes, fibers,
  async, modules, debugging
- [Reference](doc/reference.md) — CLI flags, type system, builtins, stdlib API,
  VM limits
- [FFI guide](doc/ffi.md) — calling C, writing native plugins
- [Embedding guide](doc/embedding.md) — linking `libflaris` into a C
  application as its scripting layer
- [Bytecode specification](doc/bytecode.md) — the `.flx` container and the
  instruction set

`examples/` holds numbered example programs, from hello-world through fibers,
FFI and an OpenAPI server to an ONNX predictive-maintenance model.

## Tools

The developer tools are Flaris programs too, in `tools/`:

- `flarisfmt.fls` — the canonical formatter (`--write` in place, `--check` as a
  CI gate)
- `flarisdbg.fls` — the `(fdb)` console debugger, a client of the VM's Debug
  Adapter Protocol
- `flarisls.fls` — a language server (LSP over stdio) for any editor
- `flarislibs.fls` — builds the package index and library pages from each
  library's header comment

## Contributing

Bug reports and library contributions are welcome. Good first contributions are
new libraries, tests and documentation for existing ones, or a benchmark result
from hardware we do not have.

Note that `doc/` is **published from the upstream repository**, not authored
here - it is overwritten on each release, so documentation fixes are best raised
as an issue or on Discord rather than as a pull request against those files.
Everything else in this repo takes PRs normally.

- Chat: [Discord](https://discord.gg/TxZK9eXn2c)
- A bug report is most useful with the output of `flarisvm --version`, your OS,
  and a minimal `.fls` script that reproduces it

## Licence

MIT — see [LICENSE](LICENSE). The Flaris VM itself is proprietary and licensed
separately.
