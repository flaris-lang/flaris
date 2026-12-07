# Flaris Libraries Changelog

New features and fixed bugs in the libraries of this repository, newest release
first. The language and the VM have their own
[changelog](https://flaris-lang.org/changelog.md).

## 1.3.0.0 - unreleased

### Added

- **New library: `Mcp`**, a Model Context Protocol server over stdio for tools
  written in Flaris. It speaks the current stateless revision of the protocol
  only.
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
- **HttpServer checks its certificate at `Listen`.** A missing file, a wrong
  password or a bundle the platform cannot read (on Linux, a `.p12` exported
  with the old RC2 encryption) stops `Listen` with the reason, so a server
  never comes up only to fail every handshake.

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
  `SecurityHeadersMiddleware` refuses an `hsts` option with a message that
  says where it went, rather than drop it silently. Over TLS the session
  cookie's default name is now `__Host-session`; a `cookie` name given in the
  options is kept.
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

### Fixed

- **OpenApi**: a type word in a parameter's object form (`{ type: "int32",
  minimum: 1 }`) gives its OpenAPI schema (`"type": "integer", "format":
  "int32"`) instead of an invalid `"type": "int32"`. The usage examples in the
  Graphics, Lexer, Test, Graph, Promise and Smtp headers are corrected.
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
