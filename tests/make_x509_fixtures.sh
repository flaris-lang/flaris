#!/bin/sh
# Generates tests/x509/ for tests/test_x509.fls: a small PKI (RSA, RSA-PSS,
# P-256, P-384, Ed25519) with one chain per rule a verifier must apply, three
# chains captured from public servers, signatures over a message, and
# expected.json - what OpenSSL itself reads from each certificate and decides
# about each chain. Needs OpenSSL 3.4 or later (-not_before) and python3:
#
#   docker run --rm -v "$PWD/tests:/t" alpine:3.22 \
#     sh -c 'apk add -q openssl python3 && sh /t/make_x509_fixtures.sh'
set -eu
OUT=/t/x509
rm -rf "$OUT" && mkdir -p "$OUT" && cd "$OUT"
W=$(mktemp -d)
NB=20250101000000Z
NA=20350101000000Z

cat > "$W/ext.cnf" <<'EOF'
[req]
distinguished_name = dn
[dn]
[root]
basicConstraints = critical,CA:true
keyUsage = critical,keyCertSign,cRLSign
subjectKeyIdentifier = hash
[inter]
basicConstraints = critical,CA:true,pathlen:0
keyUsage = critical,keyCertSign,cRLSign,digitalSignature
extendedKeyUsage = serverAuth,clientAuth
subjectKeyIdentifier = hash
authorityKeyIdentifier = keyid:always
[ca]
basicConstraints = critical,CA:true
keyUsage = critical,keyCertSign,cRLSign
subjectKeyIdentifier = hash
authorityKeyIdentifier = keyid:always
[notca]
basicConstraints = critical,CA:false
keyUsage = critical,keyCertSign,digitalSignature
subjectKeyIdentifier = hash
authorityKeyIdentifier = keyid:always
[noks]
basicConstraints = critical,CA:true
keyUsage = critical,digitalSignature
subjectKeyIdentifier = hash
authorityKeyIdentifier = keyid:always
[nc]
basicConstraints = critical,CA:true
keyUsage = critical,keyCertSign
nameConstraints = critical,permitted;DNS:.example.test
subjectKeyIdentifier = hash
authorityKeyIdentifier = keyid:always
[leaf]
basicConstraints = critical,CA:false
keyUsage = critical,digitalSignature
extendedKeyUsage = serverAuth
subjectAltName = DNS:www.example.test,DNS:*.api.example.test,IP:192.0.2.7,IP:2001:db8::1,email:ops@example.test,URI:https://example.test/id
subjectKeyIdentifier = hash
authorityKeyIdentifier = keyid:always
[client]
basicConstraints = critical,CA:false
keyUsage = critical,digitalSignature
extendedKeyUsage = clientAuth
subjectAltName = DNS:www.example.test
authorityKeyIdentifier = keyid:always
[crit]
basicConstraints = critical,CA:false
subjectAltName = DNS:www.example.test
1.3.6.1.4.1.55555.1 = critical,ASN1:UTF8String:hello
authorityKeyIdentifier = keyid:always
EOF

key() {   # key NAME ALG [OPTS...]
    n=$1; a=$2; shift 2
    openssl genpkey -quiet -algorithm "$a" "$@" -out "$W/$n.key"
    openssl pkey -in "$W/$n.key" -pubout -out "$n.pub.pem"
}
selfsign() {   # selfsign NAME SUBJECT EXT [DIGEST]
    openssl req -x509 -new -utf8 -key "$W/$1.key" -subj "$2" -config "$W/ext.cnf" -extensions "$3" \
        -not_before $NB -not_after $NA -set_serial 0x01 ${4:+-$4} -out "$1.pem"
}
issue() {   # issue NAME SUBJECT EXT ISSUER SERIAL NOTBEFORE NOTAFTER [x509 options...]
    n=$1; s=$2; e=$3; i=$4; sn=$5; nb=$6; na=$7; shift 7
    openssl req -new -utf8 -key "$W/$n.key" -subj "$s" -config "$W/ext.cnf" -out "$W/$n.csr"
    openssl x509 -req -in "$W/$n.csr" -CA "$i.pem" -CAkey "$W/$i.key" -set_serial "$sn" \
        -not_before "$nb" -not_after "$na" -extfile "$W/ext.cnf" -extensions "$e" "$@" -out "$n.pem"
}

key root-rsa RSA -pkeyopt rsa_keygen_bits:4096
key root-evil RSA -pkeyopt rsa_keygen_bits:2048
key inter-ec EC -pkeyopt ec_paramgen_curve:P-384
key inter-pss RSA -pkeyopt rsa_keygen_bits:2048
key leaf-ec EC -pkeyopt ec_paramgen_curve:P-256
key leaf-pss RSA -pkeyopt rsa_keygen_bits:2048
key root-ed ED25519
key leaf-ed ED25519
for n in leaf-ec256 leaf-expired leaf-future leaf-client leaf-crit leaf-pss-max sub-ca leaf-sub; do
    key $n EC -pkeyopt ec_paramgen_curve:P-256
done
for n in inter-notca inter-noks inter-nc; do key $n EC -pkeyopt ec_paramgen_curve:P-384; done
for n in leaf-notca leaf-noks leaf-nc; do key $n EC -pkeyopt ec_paramgen_curve:P-256; done

ROOT="/C=SE/O=Flaris Test/CN=Flaris Test Root R1"
selfsign root-rsa "$ROOT" root sha256
selfsign root-evil "$ROOT" root sha256
selfsign root-ed "/C=SE/O=Flaris Test/CN=Flaris Test Root Ed1" root
issue inter-ec "/C=SE/O=Flaris Test/CN=Flaris Test ECC E1" inter root-rsa 0x1001 $NB $NA -sha384
issue inter-pss "/C=SE/O=Flaris Test/CN=Flaris Test PSS P1" inter root-rsa 0x1002 $NB $NA -sha256 \
    -sigopt rsa_padding_mode:pss -sigopt rsa_pss_saltlen:digest
L=20250601000000Z
LE=20270601000000Z
issue leaf-ec "/C=SE/O=Ex, ample \"Q\"/OU=Åsa;<x>/CN=www.example.test" leaf inter-ec 0x00a1b2c3d4e5f60718 $L $LE -sha384
issue leaf-ec256 "/CN=www.example.test" leaf inter-ec 0x2002 $L $LE -sha256
issue leaf-expired "/CN=www.example.test" leaf inter-ec 0x2003 20200101000000Z 20210101000000Z -sha384
issue leaf-future "/CN=www.example.test" leaf inter-ec 0x2004 20340101000000Z $NA -sha384
issue leaf-client "/CN=client+UID=42" client inter-ec 0x2005 $L $LE -sha384
issue leaf-crit "/CN=www.example.test" crit inter-ec 0x2006 $L $LE -sha384
issue leaf-pss "/CN=www.example.test" leaf inter-pss 0x2007 $L $LE -sha384 \
    -sigopt rsa_padding_mode:pss -sigopt rsa_pss_saltlen:digest
issue leaf-pss-max "/CN=www.example.test" leaf inter-pss 0x2008 $L $LE -sha256 \
    -sigopt rsa_padding_mode:pss -sigopt rsa_pss_saltlen:max
issue leaf-ed "/CN=www.example.test" leaf root-ed 0x2009 $L $LE
issue sub-ca "/CN=Flaris Test Sub CA" ca inter-ec 0x200a $NB $NA -sha384
issue leaf-sub "/CN=www.example.test" leaf sub-ca 0x200b $L $LE -sha256
issue inter-notca "/CN=Flaris Test Not A CA" notca root-rsa 0x1003 $NB $NA -sha256
issue leaf-notca "/CN=www.example.test" leaf inter-notca 0x200c $L $LE -sha384
issue inter-noks "/CN=Flaris Test No KeyCertSign" noks root-rsa 0x1004 $NB $NA -sha256
issue leaf-noks "/CN=www.example.test" leaf inter-noks 0x200d $L $LE -sha384
issue inter-nc "/CN=Flaris Test Name Constrained" nc root-rsa 0x1005 $NB $NA -sha256
issue leaf-nc "/CN=www.example.test" leaf inter-nc 0x200e $L $LE -sha384

# Signatures over one message, for PublicKey.Verify.
printf 'The quick brown fox jumps over the lazy dog' > "$W/msg"
sig() {   # sig NAME KEY [dgst options...]
    n=$1; k=$2; shift 2
    openssl dgst "$@" -sign "$W/$k.key" -out "$W/$n.sig" "$W/msg" 2>/dev/null ||
        openssl pkeyutl -sign -inkey "$W/$k.key" -rawin -in "$W/msg" -out "$W/$n.sig"
}
sig pkcs1-sha256 leaf-pss -sha256
sig pkcs1-sha512 leaf-pss -sha512
sig pss-sha256 leaf-pss -sha256 -sigopt rsa_padding_mode:pss -sigopt rsa_pss_saltlen:digest
sig pss-sha384-max leaf-pss -sha384 -sigopt rsa_padding_mode:pss -sigopt rsa_pss_saltlen:max
sig ecdsa-p256-sha256 leaf-ec -sha256
sig ecdsa-p384-sha384 inter-ec -sha384
sig ecdsa-p384-sha256 inter-ec -sha256
sig ecdsa-p256-sha512 leaf-ec -sha512
openssl pkeyutl -sign -inkey "$W/leaf-ed.key" -rawin -in "$W/msg" -out "$W/ed25519.sig"
for s in "$W"/*.sig; do base64 -w0 "$s" > "$(basename "$s").b64"; done

# Chains served by public sites, with the bundle's root that anchors each.
for h in github.com www.google.com letsencrypt.org; do
    echo | openssl s_client -connect $h:443 -servername $h -showcerts 2>/dev/null |
        awk '/BEGIN CERT/,/END CERT/' > "real-$h.pem" || true
done

python3 - "$W" <<'EOF'
import json, os, re, subprocess, sys, time, glob, ipaddress
W = sys.argv[1]
def ossl(*a, inp=None):
    r = subprocess.run(["openssl", *a], input=inp, capture_output=True, text=True)
    return r.returncode, r.stdout + r.stderr
def field(pem, opt, *extra):
    return ossl("x509", "-in", pem, "-noout", opt, *extra)[1].strip().split("=", 1)[1]
def when(pem, opt):
    s = field(pem, opt, "-dateopt", "iso_8601")
    return int(time.mktime(time.strptime(s, "%Y-%m-%d %H:%M:%SZ")) - time.timezone)
def ext(text, title):
    m = re.search(r"X509v3 " + title + r":.*\n\s+(.*)\n", text)
    return m.group(1).strip() if m else None
def describe(pem):
    text = ossl("x509", "-in", pem, "-noout", "-text")[1]
    san = {"dns": [], "ip": [], "email": [], "uri": []}
    for part in (ext(text, "Subject Alternative Name") or "").split(", "):
        k, _, v = part.partition(":")
        if k == "DNS": san["dns"].append(v)
        elif k == "IP Address": san["ip"].append(str(ipaddress.ip_address(v)))
        elif k == "email": san["email"].append(v)
        elif k == "URI": san["uri"].append(v)
    hexid = lambda s: None if s is None else s.replace(":", "").lower()
    return {
        "subject": field(pem, "-subject", "-nameopt", "RFC2253,-esc_msb"),
        "issuer": field(pem, "-issuer", "-nameopt", "RFC2253,-esc_msb"),
        "serial": field(pem, "-serial").lower(),
        "notBefore": when(pem, "-startdate"), "notAfter": when(pem, "-enddate"),
        "fingerprint": field(pem, "-fingerprint", "-sha256").replace(":", "").lower(),
        "sigAlg": re.search(r"Signature Algorithm: (\S+)", text).group(1),
        "san": san,
        "isCA": "CA:TRUE" in (ext(text, "Basic Constraints") or ""),
        "subjectKeyId": hexid(ext(text, "Subject Key Identifier")),
        "authorityKeyId": hexid(ext(text, "Authority Key Identifier")),
    }
certs = sorted(p for p in glob.glob("*.pem") if not p.endswith(".pub.pem") and not p.startswith("real-"))
T = 1767225600   # 2026-01-01T00:00:00Z
def verdict(leaf, inter, roots, host=None, purpose=None, at=T):
    a = ["verify", "-attime", str(at), "-x509_strict", "-CAfile", "/dev/stdin"]
    if inter: a += ["-untrusted", "/dev/fd/3"]
    if host: a += ["-verify_hostname", host]
    if purpose: a += ["-purpose", purpose]
    rbundle = "".join(open(r).read() for r in roots)
    ibundle = "".join(open(i).read() for i in inter)
    r, w = os.pipe()
    os.write(w, ibundle.encode()); os.close(w)
    p = subprocess.run(["openssl", *a, leaf], input=rbundle, capture_output=True, text=True, pass_fds=(r,) if inter else (),
                       preexec_fn=(lambda: os.dup2(r, 3)) if inter else None)
    os.close(r)
    return p.returncode == 0, (p.stdout + p.stderr).strip().splitlines()[-1]
S = "sslserver"
cases = [
    ("rsa root, P-384 intermediate, P-256 leaf", "leaf-ec.pem", ["inter-ec.pem"], ["root-rsa.pem"], "www.example.test", S),
    ("ecdsa-with-SHA256 by a P-384 key", "leaf-ec256.pem", ["inter-ec.pem"], ["root-rsa.pem"], "www.example.test", S),
    ("wildcard host", "leaf-ec.pem", ["inter-ec.pem"], ["root-rsa.pem"], "foo.api.example.test", S),
    ("wildcard covers one label only", "leaf-ec.pem", ["inter-ec.pem"], ["root-rsa.pem"], "a.b.api.example.test", S),
    ("wrong host", "leaf-ec.pem", ["inter-ec.pem"], ["root-rsa.pem"], "evil.test", S),
    ("no host check", "leaf-ec.pem", ["inter-ec.pem"], ["root-rsa.pem"], None, S),
    ("RSA-PSS sha256 and sha384", "leaf-pss.pem", ["inter-pss.pem"], ["root-rsa.pem"], "www.example.test", S),
    ("RSA-PSS maximum salt", "leaf-pss-max.pem", ["inter-pss.pem"], ["root-rsa.pem"], "www.example.test", S),
    ("Ed25519", "leaf-ed.pem", [], ["root-ed.pem"], "www.example.test", S),
    ("expired leaf", "leaf-expired.pem", ["inter-ec.pem"], ["root-rsa.pem"], None, S),
    ("leaf not valid yet", "leaf-future.pem", ["inter-ec.pem"], ["root-rsa.pem"], None, S),
    ("intermediate missing", "leaf-ec.pem", [], ["root-rsa.pem"], None, S),
    ("root of the same name, another key", "leaf-ec.pem", ["inter-ec.pem"], ["root-evil.pem"], None, S),
    ("intermediate is not a CA", "leaf-notca.pem", ["inter-notca.pem"], ["root-rsa.pem"], None, S),
    ("intermediate lacks keyCertSign", "leaf-noks.pem", ["inter-noks.pem"], ["root-rsa.pem"], None, S),
    ("path length 0 exceeded", "leaf-sub.pem", ["sub-ca.pem", "inter-ec.pem"], ["root-rsa.pem"], None, S),
    ("unknown critical extension", "leaf-crit.pem", ["inter-ec.pem"], ["root-rsa.pem"], None, S),
    ("clientAuth leaf for a server", "leaf-client.pem", ["inter-ec.pem"], ["root-rsa.pem"], None, S),
    ("clientAuth leaf for a client", "leaf-client.pem", ["inter-ec.pem"], ["root-rsa.pem"], None, "sslclient"),
    ("name constraints", "leaf-nc.pem", ["inter-nc.pem"], ["root-rsa.pem"], None, S),
    ("a root trusted as itself", "root-ed.pem", [], ["root-ed.pem"], None, None),
    ("the leaf among the intermediates", "leaf-ec.pem", ["leaf-ec.pem", "inter-ec.pem", "root-rsa.pem"], ["root-rsa.pem"], None, S),
]
chains = []
for name, leaf, inter, roots, host, purpose in cases:
    ok, why = verdict(leaf, inter, roots, host, purpose)
    chains.append({"name": name, "leaf": leaf, "intermediates": inter, "roots": roots, "hostname": host,
                   "purpose": {"sslserver": "serverAuth", "sslclient": "clientAuth"}.get(purpose), "openssl": ok, "why": why})
# Real chains: the bundle's root that anchors each, checked now.
now = int(time.time())
bundle = open("/etc/ssl/certs/ca-certificates.crt").read()
roots = re.findall(r"-----BEGIN CERTIFICATE-----.*?-----END CERTIFICATE-----\n", bundle, re.S)
real = []
for p in sorted(glob.glob("real-*.pem")):
    pems = re.findall(r"-----BEGIN CERTIFICATE-----.*?-----END CERTIFICATE-----\n", open(p).read(), re.S)
    if not pems: os.remove(p); continue
    last = ossl("x509", "-noout", "-issuer", "-nameopt", "RFC2253", inp=pems[-1])[1].strip()
    anchor = next((r for r in roots if ossl("x509", "-noout", "-subject", "-nameopt", "RFC2253", inp=r)[1].strip().replace("subject=", "issuer=", 1) == last), None)
    if anchor is None: os.remove(p); continue
    host = p[5:-4]
    rootfile = p.replace(".pem", ".root.pem")
    open(rootfile, "w").write(anchor)
    open(p, "w").write("".join(pems))
    leaf = p + ".leaf"
    open(leaf, "w").write(pems[0])
    ok, why = verdict(leaf, [p], [rootfile], host, "sslserver", now)
    os.remove(leaf)
    real.append({"file": p, "root": rootfile, "hostname": host, "time": now, "openssl": ok, "why": why, "leaf": describe(p)})
sigs = {os.path.basename(s)[:-8]: open(s).read() for s in glob.glob("*.sig.b64")}
json.dump({"time": T, "message": open(W + "/msg").read(), "certs": {c: describe(c) for c in certs},
           "chains": chains, "real": real, "signatures": sigs}, open("expected.json", "w"), indent=1)
print("certs", len(certs), "chains", len(chains), "real", len(real), "signatures", len(sigs))
EOF
for s in *.sig.b64; do mv "$s" "sig-${s%.sig.b64}.b64"; done
python3 -c "import json; d=json.load(open('expected.json')); d['signatures']={k: v for k, v in d['signatures'].items()}; json.dump(d, open('expected.json','w'), indent=1)"
rm -f sig-*.b64

# loop-pool.pem, outside expected.json: a leaf under CN=X, eight CAs named CN=X under one key (so each
# signs every other) and an unrelated root - path building once tried them in every order.
openssl genpkey -quiet -algorithm RSA -pkeyopt rsa_keygen_bits:2048 -out "$W/loop.key"
for i in 1 2 3 4 5 6 7 8; do
    openssl req -x509 -new -key "$W/loop.key" -subj /CN=X -config "$W/ext.cnf" -extensions root \
        -not_before $NB -not_after $NA -set_serial $i -out "$W/loop$i.pem"
done
openssl req -new -key "$W/leaf-ec.key" -subj /CN=www.example.test -config "$W/ext.cnf" -out "$W/loop.csr"
openssl x509 -req -in "$W/loop.csr" -CA "$W/loop1.pem" -CAkey "$W/loop.key" -set_serial 0x3001 \
    -not_before $L -not_after $LE -extfile "$W/ext.cnf" -extensions leaf -out "$W/loop-leaf.pem"
cat "$W/loop-leaf.pem" "$W"/loop[1-8].pem root-evil.pem > loop-pool.pem
rm -rf "$W"
