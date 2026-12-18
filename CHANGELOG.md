# Flaris Libraries Changelog

New features and fixed bugs in the libraries of this repository, newest release
first. The language and the VM have their own
[changelog](https://flaris-lang.org/changelog.md).

## 1.3.0.0 - 2026-12-18

### Added

- **New library: `Mcp`**, a Model Context Protocol server over stdio for tools
  written in Flaris. It speaks the current stateless revision of the protocol
  only.
- **New library: `Control`**, for code that reads sensors and drives
  actuators:
  - `Pid` is a PID controller with output limits, anti-windup and a filtered
    derivative. Its derivative acts on the measurement, so a setpoint change
    gives no kick.
  - `Kalman` is a linear Kalman filter of any size, with control inputs.
  - `Ahrs` fuses gyroscope, accelerometer and magnetometer readings into
    roll, pitch and heading.
- **New library: `Math3D`**, for 3-D vectors, quaternions and 4×4 transform
  matrices:
  - Rotations can be composed, inverted and interpolated with slerp, and
    converted between Euler angles, quaternions and matrices.
  - `Mat4` builds look-at, perspective and orthographic matrices, inverts
    any 4×4 matrix, and transforms a flat array of points in one call.
  - Values are plain float arrays, and the quaternion layout is the one
    `Ahrs.Quaternion()` returns.
- **New library: `ML`**, for small models on small devices:
  - `Network` trains and runs fully connected networks with softmax, sigmoid
    or linear outputs, using SGD or Adam. A network can be saved as JSON and
    loaded again. Training speed matches a hand-written loop.
  - `KMeans`, `PCA` and `Knn` cover clustering, dimensionality reduction and
    nearest-neighbour classification.
  - `Scaler` normalizes features.
- **New library: `Onnx`** runs models trained elsewhere, such as PyTorch or
  Keras, from their `.onnx` files:
  - Covers multilayer perceptrons and small 1-D and 2-D convolutional
    networks: 45 operators, opsets 7 to 21.
  - Results match onnxruntime to float32 precision.
  - A model it can't run is refused at load, with every missing operator
    named. Recurrent and transformer layers, float16 weights and weights in
    external files are not supported.
- **New library: `Cron`** reads cron expressions and runs jobs on them:
  - `Parse` takes the standard 5 fields, or 6 with seconds first, plus names
    (`MON-FRI`, `JAN`) and the `@daily`-style macros. It uses Vixie cron's
    day rule.
  - `Next`, `NextN` and `Matches` work in UTC or at a fixed UTC offset.
    Results match a separate brute-force search on 1,283 cases.
  - `Schedule` calls a function at every fire time, in a fiber, until
    `Cancel`.
- **New library: `Cbor`** encodes and decodes CBOR (RFC 8949), the binary
  format of CoAP, COSE, WebAuthn and SenML:
  - It writes the shortest form, and `EncodeCanonical` writes the
    deterministic one, with map keys sorted.
  - It reads indefinite lengths and tags, and `Diagnostic` prints the
    RFC's diagnostic notation.
  - Decoding has limits on depth, item count and size. Every row of RFC
    Appendix A is checked.
- **New library: `MsgPack`** encodes and decodes MessagePack, the binary
  format of Fluent Bit and Fluentd's forward protocol, Neovim RPC and
  SignalR:
  - It has the same entry points, value mapping and limits as `Cbor`, and
    writes the shortest form.
  - Ext types are `{ ext, data }` objects. `Timestamp` and `TimestampOf`
    handle the timestamp extension in all three of its sizes.
  - Every encoding in msgpack-test-suite is checked.
- **New library: `Diff`** compares texts and arrays:
  - `Lines` and `Seq` return a minimal edit script (Myers, linear space).
  - `Unified` writes the hunks `diff -u` writes; `Apply` applies a unified
    diff from `diff -u` or `git diff`, or returns `nil` if it doesn't fit.
  - Checked against a reference minimum on 286 cases, and against
    `patch(1)` and the system `diff`.
- **New library: `Crc`** computes any CRC of width 1 to 64:
  - By name from the reveng catalogue (112 algorithms, aliases included,
    such as `CRC-16/MODBUS`, `CRC-32C` and `CRC-8/MAXIM`), or from the six
    Rocksoft parameters.
  - One call or incremental (`New`, `Update`, `Value`). Table-driven:
    about 2-3 ms per MiB with the JIT.
  - Every catalogue check value is tested, plus random inputs against a
    bit-by-bit reference.
- **New library: `Zstd`** decompresses Zstandard (RFC 8878), the format of
  `Content-Encoding: zstd` and `.tar.zst`:
  - `Decompress(data, maxBytes)` decodes every frame and skips skippable
    ones. It returns `nil` for corrupt, truncated or over-limit input, a
    checksum mismatch, or a dictionary frame (dictionaries are not supported).
  - The output cap is 256 MiB by default, as for `Inflate`.
  - About 300 MB/s with the JIT. Decoding only: there is no encoder.
  - Checked against frames from the `zstd` CLI at every level and the zstd
    repository's golden files.
- **New library: `Lz4`** compresses and decompresses LZ4:
  - `Compress`/`Decompress` use the frame format. `Decompress` also reads
    linked blocks, block checksums and the legacy frames the Linux kernel
    writes.
  - `CompressBlock`/`DecompressBlock` use the raw block format that
    protocols embed.
  - About 750 MB/s to compress and 1.3 GB/s to decompress with the JIT. The
    output is 0-4% larger than `lz4 -1`'s, and every frame `Compress` writes
    decodes with `lz4 -d`.
- **New library: `Framing`** splits a serial byte stream into packets with
  COBS or SLIP (RFC 1055):
  - `CobsEncode`/`CobsDecode` and `SlipEncode`/`SlipDecode` work on one
    frame; `NewDecoder("cobs" | "slip")` takes chunks as they arrive and
    returns the finished frames.
  - A bad or oversize frame is dropped and counted, and the next one still
    decodes. `maxFrame` (default 64 KiB) bounds memory on garbage input.
  - Checked against Wikipedia's COBS examples and an independent Python
    encoder and decoder.
- **New library: `HexFile`** reads and writes the firmware images that
  microcontroller toolchains emit, Intel HEX and Motorola S-record:
  - `Parse` detects the format and returns address-sorted segments and the
    start address. Bad checksums, overlapping data and every other malformed
    record give nil.
  - `ToIntelHex` and `ToSrec` write objcopy's layout. `Flatten` fills the
    gaps (0xFF for erased flash) and `FromBlock` places bytes at an address.
  - Checked against llvm-objcopy, reading and writing.
- **New library: `Markdown`** turns CommonMark 0.31.2 into HTML:
  - `ToHtml(text, opts)`. All 652 spec examples give the spec's HTML.
  - Safe by default: raw HTML is shown as text, and links other than http,
    https, mailto, relative and data images get an empty `href`.
    `{html: true}` passes HTML through, for trusted input only.
  - `{gfm: true}` adds tables, strikethrough and task lists.
  - Returns `nil` past 4 MiB or 32 levels of nesting. Pathological inputs
    stay linear: about 10 ms at most for 20 KB.
- **Png decodes Adam7-interlaced images**, which 1.2.0.0 refused with `nil`.
- **`HttpUtil.ParseDate`**: an HTTP-date as Unix seconds, in any of the three
  forms RFC 9110 has recipients read (IMF-fixdate, RFC 850 and asctime).
  `HttpServer` uses it for `If-Modified-Since`, and `Http.RetryAfterMs` for
  `Retry-After`.
- **Router registration calls chain**: `Get`, `Post`, `Put`, `Delete`, `Patch`,
  `Head`, `Use` and `NotFound`, on a router or a group, return it, as `Static`
  and `OnAccess` did.
- **HttpServer knows when its clients use TLS, and sends HSTS.** The
  `tlsProxy` option says every client comes through a proxy that terminates
  TLS, so `req.secure` is true and cookies default to Secure there too. The
  `hsts` option (`true` for a year, or `{ maxAge, includeSubDomains, preload }`)
  sends Strict-Transport-Security on every response when clients use TLS,
  the server's own 400, 413, 431 and 500 included. Both pass through
  `app.Listen` for a Router. **SessionMiddleware** names its cookie
  `__Host-session` whenever it goes out Secure (`__Secure-session` with a
  domain or another path), a name only a Secure cookie from this host can
  take.
- **X509 checks name constraints.** `X509.Verify` holds every certificate
  under a CA, the root's included, to the CA's permitted and excluded subtrees
  of DNS names, IP addresses, email addresses, URI hosts and subject names, as
  RFC 5280 and OpenSSL do, so a chain under a constrained CA such as the
  HARICA 2011 root verifies when its names fit. A wildcard counts as every
  name it covers against an excluded subtree. Checked against OpenSSL 3.6 on
  460 chains.
- **SecurityHeadersMiddleware sends Cross-Origin-Resource-Policy:
  same-origin**, so another site cannot load an app's pages, images or JSON
  into its own. `crossOriginResource: "cross-origin"` opens files meant for
  other sites, and `nil` leaves the header out. The new `crossOriginEmbedder`
  option sets Cross-Origin-Embedder-Policy, off unless given.
- **Ssh is protected from the Terrapin attack (CVE-2023-48795)** with every
  server that offers strict key exchange, OpenSSH 9.6 and later among them:
  the client offers it too, restarts its packet counters at each key change,
  and ends a first key exchange that carries any other message.
- **Jwt checks the token type, and JwtMiddleware the audience.** Every
  verifier that checks claims takes a `typ` option, so an access token cannot
  stand in for an ID or logout token signed with the same key (RFC 8725
  3.11), and `Encode*` take `typ` to mint one. JwtMiddleware takes `aud`,
  `iss` and `typ`, so a token minted for another service sharing the secret
  is refused.
- **Http lets the caller stop or check every redirect.** The new `follow`
  request option takes `false`, which returns a 3xx as the response, or a
  function that gets the absolute URL of each hop and follows it when that
  returns true, so a URL allowlist covers every host a redirect leads to:
  `{ follow: fn(next) { return allowed(next); } }`. Left out, redirects are
  followed as before.
- **Http pins a server's certificate.** The new `pin` request option takes
  the SHA-256 fingerprint of the certificate an https server must present, or
  a list of them to cover a renewal, so an internal service with a self-signed
  certificate is reached securely, without trusting it system-wide or turning
  verification off.
- **WebSocket takes TLS options for wss://.** `WebSocket.Connect`'s `secure`
  argument takes `Stream.ConnectTls` options as well as `true`, such as
  `{ sni: "..." }`, or `{ insecure: true }` for a test server with a
  self-signed certificate.
- **HttpServer checks its certificate at `Listen`.** A missing file, a wrong
  password or a bundle the platform cannot read (on Linux, a `.p12` exported
  with the old RC2 encryption) stops `Listen` with the reason, so a server
  never comes up only to fail every handshake.
- **Numerics solves ODEs, fits curves and decomposes matrices.**
  - `OdeRk4` integrates y' = f(t, y) in fixed steps.
  - `OdeRk45` integrates it with adaptive Dormand-Prince steps, in either
    direction.
  - `Spline` and `SplineAt` interpolate with a natural cubic spline.
  - `PolyFit` fits a least-squares polynomial.
  - `CurveFit` fits any model to data by Levenberg-Marquardt.
  - `NelderMead` minimizes a function of several variables without
    derivatives.
  - `LinAlg` gains `QR`, `LeastSquares`, `EigenSym` (symmetric
    eigenvalues and eigenvectors) and `SVD`.

  Each is checked against a closed-form answer or an identity such as
  Q·R = A or U·Σ·Vᵀ = A.

### Changed

- **HTTP header values come without surrounding whitespace** (RFC 9110 5.5)
  from the Http client, HttpServer and `HttpUtil.ParseHeaders`, so a value
  compares equal however the peer spaced it, and code that trimmed values
  itself can drop that step.
- **HttpServer and Router share one file-type table**, so a static file gets
  the same Content-Type from either: a `.md` file is `text/markdown`, a `.json`
  file `application/json` (JSON defines no charset), and Router knows `.bmp`,
  fonts, audio and video for HttpServer too. `X-Content-Type-Options: nosniff`
  now comes from HttpServer on every response, so `SecurityHeadersMiddleware`
  has no `contentTypeOptions` option.
- **HSTS is an HttpServer option** (`app.Listen(443, { tls: ..., hsts: true })`),
  so it reaches the server's own error responses, which no middleware sees.
  `SecurityHeadersMiddleware` refuses an `hsts` option rather than drop it
  silently. Over TLS the session cookie's default name is now
  `__Host-session`; a `cookie` name given in the options is kept.
- **Router's middlewares refuse an option they do not take.**
  `CorsMiddleware`, `JwtMiddleware`, `RateLimitMiddleware`,
  `SecurityHeadersMiddleware`, `SessionMiddleware` and `CsrfMiddleware` raise
  `InvalidArguments` naming the key, so a misspelt option, such as
  `contentSecurityPolicy` for `csp`, can no longer leave a header or a check
  off without a word. Code that passes one options object to several of them
  splits it.
- **A session ends a week after it began**, however active: SessionMiddleware's
  `lifetime` option (seconds, default 604800) bounds it, while `maxAge` stays the
  idle limit, so a copied session cookie cannot be kept alive by using it. A
  cookie sealed before 1.3.0.0 carries no start time and is not read: users sign
  in once more after the upgrade.
- **Logging out ends a session for every copy of its cookie.** When the app
  ends a session (`req.session = nil`, or emptied), SessionMiddleware records
  its id and refuses that cookie from then on, wherever a copy of it turns up,
  for as long as the copy could otherwise be used. The ids are kept in memory,
  the newest 100,000; the new `revocations` option takes a store, such as one
  over Redis, that several instances and restarts share.
- **`Ws.Accept` refuses a handshake another site's page started** with 403,
  so that page cannot reach the server with the visitor's cookies (RFC 6455
  10.2). CsrfMiddleware's rule decides, now public as
  `HttpUtil.CrossSite(headers, trusted?)`: a client that is no web page sends
  no Origin and connects as before. A page served from another origin connects
  once it is listed: `Ws.Accept(sock, req.headers, ["https://app.example.com"])`.
- **HMAC secrets are as long as their hash.** Jwt signs and verifies HS256
  only with a secret of at least 32 bytes and HS512 with at least 64, as RFC
  7518 asks, since a shorter one can be guessed from any token it signed.
  `JwtSign` returns nil and `JwtMiddleware` throws when it is made with a
  shorter secret, so the cause shows at start-up; `openssl rand -hex 32`
  makes a good one.
- **Nine libraries are faster** with the same results. Time on the
  `bench/libs` workloads, on the same VM, as a share of the time before:
  - QRCode 35%: the mask penalty's patterns are built once, not per call.
  - Tiff 36%: LZW decoding runs as native code.
  - Metrics 46%: a series is found through its label values, so updating
    one builds no string.
  - Jpeg 47%.
  - S3 59% and HttpUtil 69%: URL encoding copies text that needs no escaping.
  - BitConverter 62%, Router 65%.
  - Util 80%: `VersionSatisfies` no longer uses regular expressions.

### Fixed

- **`Png` and `Audio` read files correctly on a big-endian host.** A PNG with
  8-bit RGBA pixels decoded with every pixel's bytes reversed, and a 16- or
  32-bit PCM WAV file read its samples byte-swapped. Both assumed a
  little-endian machine; the other libraries already read in an explicit
  byte order.
- **`Jwt` refuses a signature not in canonical base64url, and splits a token
  into at most four parts.** Decode split the whole token on every dot first,
  so 8 MB of `a.` built 4.2 million strings and reached the VM's live-value
  cap. A padded signature, or
  one with its spare bits set, verified as a second spelling of the same
  token.
- **`Protobuf`'s .proto reader** refuses import paths with `.` or `..` parts,
  a leading `/`, `\` or `:`, as protoc does. Two files importing `./b.proto`
  and `../sub/b.proto` doubled the import set on every hop (OutOfMemory
  after 7 s), and `../../etc/hosts` read any file. Messages nest at most 32
  deep (a clear error, not a frame overflow) and a dotted name has at most 32
  parts (a 30,000-part package took 98 s in type lookup). Dotted names are
  joined once, not re-copied per part (2 MB: 21.9 s before). A fractional or
  out-of-range field number or enum value is an error rather than truncated
  or read as 0, and a field named `_unknown` no longer collides with the
  retained unknown fields. ToJson finds an enum name through a map (20,000
  values, 100,000 elements: 8.6 s to 11 ms).
- **`Inflate` grows its output buffer in place and is 2.4x faster.** It
  restarted the whole decode in a 4x larger buffer whenever the guess was
  short, sized from the whole remaining input for every gzip member (1M empty
  members: about 6 minutes), and held up to 902 MB decoding a
  256 MiB bomb (now 367 MB). The 9-bit lookup tables `_buildFast` makes, which
  nothing called, are now used; back-to-back fixed blocks no longer rebuild
  their tables (800k empty ones: 1.56 s to 33 ms).
- **`Zip`** decodes an entry declaring Size 0 only as far as one byte: such
  entries pointing at one bomb got past maxBytes (10 of them: 4.4 s and
  903 MB). ExtractAll's maxBytes counts each entry's stored size too. Read and
  Extract find an entry through a map, not a scan (reading all of 65,535
  entries: 22 s to 48 ms).
- **`Zip` and `Tar` skip a name or link target over 4096 bytes.** A 1 MiB
  name in a 1 KB .tgz took 9.3 s in the symlink check, and a 10 MiB one ended
  the process.
- **`Tar`** keeps only the pax keys it reads (8M unknown keys ended the
  process), and ExtractTo skips a hard link or symlink that would pass
  through a symlink already in the destination.
- **`XML.Parse` is linear on text split by comments or processing
  instructions.** Each run was appended to the element's text by copying it
  again, so 9.6 MB of text broken by PIs took 35 s; the runs are now joined
  once (88 ms).
- **`CSV` file reading is linear on an unterminated quote.** An open record
  was rescanned from its start after every 64 KB chunk, so 64 MB took 2.5 s;
  the read size now doubles while a record stays open (46 ms).
- **`X509.Verify` tries at most 100 issuers per call**, as Go's crypto/x509
  does. Eight same-named CAs that sign one another were tried in every order
  (10.6 s, growing factorially); Verify now fails with "signature check limit
  reached" in 19 ms.
- **`Config.LoadEnv` and `Interpolate` cap expansion** at max(input, 1 MiB)
  of substituted text. A 244-byte .env of values that repeat earlier ones grew
  to 307 MB (1.9 GB peak memory); past the cap the value, and every later one
  that holds a reference, is nil.
- **`Config` saves whatever it loads.** Dotted keys, `[a.b.c]` headers and
  YAML indentation nested without limit, and from about 65 levels `ToString`
  and `Save` ran out of call frames (a 160-byte file was enough). Containers
  nested past 32 levels now load as nil, as values past `MAX_NEST` already did.
- **`HttpServer` and `ModbusServer` survive running out of fibers.** The VM
  holds 256 fibers unless `--fibers` says more, and HttpServer's default
  `maxConnections` is 512, so about 255 idle connections made `Fiber.Run`
  raise in the accept loop and the process exited. A connection that finds no
  free fiber is now refused like one past the cap (503 from HttpServer), and
  the server serves again once fibers free up. The header's "(1024)" fiber
  limit is corrected to 256.
- **`Tiff` decodes Deflate strips over 256 MiB.** It passed the strip size to
  `Inflate.Zlib` as `expected` only, so the 256 MiB default cap still applied
  and a page that `maxPixels` allows read as corrupt.
- **`HttpServer` survives a chunked body of many tiny chunks.** Each chunk
  was kept as its own block until the end, so 36 MB of one-byte chunks (6M
  chunks, under the 8 MiB body cap) filled the VM's object pool and killed the
  process; chunks now go into one growing buffer (200 in 1.5 s).
- **`OpenApi` lists at most 100 validation errors**, then one entry "too many
  errors, validation stopped". 2 MB of bad items produced a million errors and
  a 66 MB 400 response, and 3 MB ran out of memory.
- **`Inflate` no longer raises when `maxBytes` allows more than 1 GiB.** A
  larger output asked for a block the VM refuses, or a CRC-32 or Adler-32 over
  more than the 1 GiB the hash builtins take. `maxBytes` now counts as 1 GiB
  at most, so such a stream returns `nil` like any other over-limit input.
  `Zstd` and `Lz4` apply the same cap.
- **The `Http` client fails cleanly on hostile responses.**
  - Without `maxBodyBytes`, a streamed line or SSE event is capped at 64 MiB
    and fails the stream as "too large". Both are now read in linear time. A
    64 MiB line took 7.6 s and 4 GB; it now fails in 13 ms and 75 MB.
  - A response head is capped at 1 MiB. Folded header lines are joined once:
    990 headers folded 16,384 times took 1.5 s and 1 GB.
  - A request is refused before connecting when its method is not an RFC 9110
    token, or its content type holds CR or LF. Both let a caller's value
    inject headers.
  - A chunk size of 16 or more hex digits is malformed. Before, it wrapped:
    `10000000000000005` read as 5.
- **`Smtp`**:
  - A lone CR in a message ends a line, as a lone LF already did. Before, it
    could smuggle a second message past the server.
  - A reply is capped at 1,000 lines. A malformed reply to EHLO fails the
    session instead of falling back to HELO.
  - DKIM verification is linear (17.8 s to 0.26 s on a header block built to
    stall it) and checks at most 5 signatures.
- **`PgWire`**:
  - SCRAM refuses AuthenticationOk before the server has proven it knows the
    password.
  - A cleartext password is sent only over TLS or under `sslmode=disable`.
    Under the default `prefer`, a server that turned TLS down could ask for it
    in the clear.
  - `connectTimeoutMs` bounds the whole connect. A server sending a byte every
    20 ms kept it open indefinitely.
  - A json value that does not parse, or an array of more than 6 dimensions,
    comes back as text instead of raising.
- **`Mqtt`**'s connect timeout bounds the whole connect, CONNACK included.
- **`Resp`** replies nest at most 32 deep, attribute prefixes included.
  Deeper ones are a protocol error, not a frame overflow.
- **`Mcp`**: a request line past `Json.Parse`'s size cap is a parse error
  (-32700). Before, it ended the server.
- **`Onnx`**:
  - `Run` frees each intermediate tensor after its last reader: 2.29 GB to
    278 MB peak.
  - At most 67,108,864 values may be live at once.
  - A shape of more than 2,147,483,647 values is refused rather than
    overflowing.
- **`Inflate`** counts each gzip member as at least 4 KiB against `maxBytes`.
  A stream of tiny members stops at the cap: 13.4 s to 0.4 s.
- **`S3`** parses at most 2 MiB of a List page or an error body; past that,
  List is `ok: false` and an error keeps only its status. A truncated List
  page with no new continuation token is `ok: false`, rather than a loop that
  fetches the same page again. Before, a 6 MB page raised OutOfMemory.
- **`OAuth`** reads at most 1 MiB of a discovery, token, JWKS or UserInfo
  reply. Past that, the reply is a `network_error`.
- **`Decimal.Parse`** refuses a value of more than 10,000 integer digits:
  `1e100000` expanded to 12,500 limbs (8,000 such values: 1 GB). The cost of
  `Mul` and `Div` on large values is documented.
- **`Datetime`**:
  - `DateTime.Parse` returns nil for a malformed offset (`+2:00`, `+24:00`),
    text after the date-time, a fraction without digits, and a day its month
    does not have. Before, it dropped the offset, which put the instant off by
    hours, and moved Feb 29 of a common year to Mar 1. `DateTime.Of` still
    rolls days 29-31 over, as documented.
  - `Duration.Parse` and `TimeSpan.Parse` read digits only. `--1:00:00` was
    +1 hour, and a 17-digit hour wrapped negative.
  - The zone cache holds at most 1,024 zones (128k names: 204 MB to 5.4 MB).
- **`BigInt.Shr`** by at least the bit length returns at once. 8M bits took
  1.25 s.
- **`Audio.ReadWav`** returns nil for more than 16,777,216 samples, instead
  of raising.
- **`GPS`**:
  - `Poll` returns the sentences it dispatched. It returned 0, so the
    documented `while (g.Poll(100) > 0)` loop stopped after one call.
  - `ParseCoord` refuses NaN, infinity, latitudes above 90 and longitudes
    above 180.
  - A time of day or a date with a sign in it is nil.
- **`Ntp`** fills the transmit timestamp below the millisecond with 22 random
  bits, so an off-path reply cannot guess it. 1,000 requests in one
  millisecond carried one timestamp; now each carries its own.
- **OpenApi**: a type word in a parameter's object form (`{ type: "int32",
  minimum: 1 }`) gives its OpenAPI schema (`"type": "integer", "format":
  "int32"`) instead of an invalid `"type": "int32"`. The usage examples in the
  Graphics, Lexer, Test, Graph, Promise, ML and Smtp headers and flarisdbg's
  usage line are corrected.
- **Libraries now agree with reference implementations** (Python,
  libjpeg-turbo, libtiff, expat), checked by fuzzing the decoders against them.
  `Datetime.Parse` keeps the milliseconds of a fraction; `Decimal` keeps the
  sign of `"-1e8"`; `Complex.Sqrt(-1)` is exact; `HttpUtil.ParseUrl` reads a URL
  in the query of a URL without a scheme as part of that query; Config keeps
  the quotes before the end of a TOML multi-line string; `CSV.Stringify` keeps
  a leading U+FEFF; XML ends a comment opened with `<!-->` at the next `-->`,
  reads line ends as `\n` and tabs and newlines typed in attribute values as
  spaces, as the XML specification says, and `Build` keeps the whitespace at
  the ends of an element's text; `Stats.StudentTCdf` is exact near 0, so
  `StudentTQuantile(0.5)` is 0; and Jpeg decodes progressive images of more
  than 16 M pixels. Each fixes behaviour present in 1.2.0.0.
- **YAML, mail and HTTP follow their standards more closely**, checked against
  libyaml, Python's email parser and the RFCs. Config's YAML reads a value
  written over several lines (a plain or quoted scalar, or a flow collection),
  a value on the lines under its key or under an empty `-` item, and a
  document that is one flow mapping, so a JSON file loads too. Smtp keeps every space when it folds a
  long header. The Http client joins a header line continued by obsolete line
  folding with a space, as RFC 9112 asks. HttpServer reads `If-Modified-Since`
  in all three date forms, so a client sending an older form gets its 304 too.
  Each fixes behaviour present in 1.2.0.0.
- **X509 verifies like OpenSSL**, checked against OpenSSL 3.6 on 836 real
  certificates (system roots, the NIST PKITS suite, Go's and Python's test
  certificates), chains built to break one rule each, host names, signatures
  and 50,000 damaged certificates. `X509.Verify` holds a trusted root to the
  rules of every issuer: its path length, key usage, extended key usage,
  critical extensions and name constraints count, and a version 1 root is
  still a CA, as in OpenSSL. `X509.Parse` reads a certificate whatever an
  extension it does not use holds, as RFC 5280 asks, and refuses an impossible
  date, a serial with a redundant leading byte, a malformed key usage or public
  key, and unique identifiers out of place. Each fixes behaviour present in
  1.2.0.0.
- **An https request stays on TLS.** Http, Https and `Http.Curl` follow a
  redirect from `https://` only to `https://`, so a request body, cookie or
  header meant for TLS never goes out in clear text: a redirect down to
  `http://` ends the request with nil, as any redirect Http does not follow
  (`Http.Curl` returns the 3xx). OAuth's plain-http allowance for this machine,
  and Http's environment-proxy bypass, cover `localhost` and loopback
  addresses (`127.0.0.0/8`, `::1`), not a host name that starts with `127.`.
  This fixes behaviour present in 1.2.0.0.
- **HttpUtil reads a URL as a browser does.** In an http, https, ws, wss, ftp
  or file URL a `\` before the query counts as `/`, so `ParseUrl` and
  `ResolveUrl` name the host a browser would go to: `https://a.example\@b.example`
  is host `a.example`, and the link `/\b.example` leads to `b.example`. A check
  of a redirect target or an allowed host made with them now sees the real
  destination. This fixes behaviour present in 1.2.0.0.
- **Static files stay inside their root.** With symlinks refused, the default,
  HttpServer ignores a `.gz` sidecar that is a symlink and sends the file
  itself, and Router checks the index file a directory URL serves like any other
  file. HttpServer opens a large file once and sends every part of it from that
  file, so replacing its name while a slow client downloads changes nothing that
  client gets. This fixes behaviour present in 1.2.0.0.
- **Every web response names its character set and forbids type sniffing.**
  Router's `Response.Text` and `Response.Html`, and static `.svg` and `.xml`
  files, now send `charset=utf-8`, so a browser never guesses the encoding.
  HttpServer sends `X-Content-Type-Options: nosniff` on every response,
  including its own 400, 413, 431 and 500 and a handler's thrown error, which
  no middleware sees. This fixes behaviour present in 1.2.0.0.
- **Libraries: hostile input is refused cleanly** instead of raising,
  overflowing the stack, taking quadratic time or reading past the data:
  Template nesting, Resp counts, X509 key sizes, PgWire lengths, Modem PDUs,
  `CryptoKit.Password.Verify`, `HttpUtil.UrlDecode` escapes and chunk sizes,
  and Jpeg scan data cut short by a marker.
