// Generates tests/oauth/fixtures.json for tests/test_oauth.fls: signing keys,
// their JWK Sets and ID tokens, one per way an ID token must pass or fail.
// Flaris cannot sign RS256/ES256 itself, so node's crypto signs them here.
// The claims use a fixed clock (NOW); the test passes the same clock in.
//
//   node tests/make_oauth_fixtures.mjs
import { generateKeyPairSync, createSign, createHmac } from "node:crypto";
import { writeFileSync, mkdirSync } from "node:fs";

const ISS = "https://id.example.test", CLIENT = "flaris-app", NONCE = "n-0S6_WzA2Mj", NOW = 1700001000;
const b64u = (b) => Buffer.from(b).toString("base64url");
const k1 = generateKeyPairSync("rsa", { modulusLength: 2048 });
const k2 = generateKeyPairSync("rsa", { modulusLength: 2048 });
const e1 = generateKeyPairSync("ec", { namedCurve: "P-256" });
const jwk = (kp, kid, alg) => ({ ...kp.publicKey.export({ format: "jwk" }), kid, alg, use: "sig" });

function sign(header, payload, kp) {
    const input = b64u(JSON.stringify(header)) + "." + b64u(JSON.stringify(payload));
    if (header.alg === "none") return input + ".";
    if (header.alg === "HS256") return input + "." + b64u(createHmac("sha256", kp).update(input).digest());
    const s = createSign("SHA256").update(input);
    const sig = header.alg === "ES256"
        ? s.sign({ key: kp.privateKey, dsaEncoding: "ieee-p1363" })
        : s.sign(kp.privateKey);
    return input + "." + b64u(sig);
}

const base = { iss: ISS, sub: "user-42", aud: CLIENT, nonce: NONCE, iat: NOW - 100, exp: NOW + 3500, name: "Ada" };
const rs = (kid) => ({ alg: "RS256", typ: "JWT", kid });
const without = (o, k) => { const c = { ...o }; delete c[k]; return c; };
const good = sign(rs("k1"), base, k1);
// Corrupt the signature mid-way: changing the last character may only touch padding bits.
const sigAt = good.lastIndexOf(".") + 20;
const badSig = good.slice(0, sigAt) + (good[sigAt] === "A" ? "B" : "A") + good.slice(sigAt + 1);

const tokens = {
    good,
    goodEs256:      sign({ alg: "ES256", typ: "JWT", kid: "e1" }, base, e1),
    wrongAud:       sign(rs("k1"), { ...base, aud: "someone-else" }, k1),
    wrongIss:       sign(rs("k1"), { ...base, iss: "https://evil.example.test" }, k1),
    expired:        sign(rs("k1"), { ...base, iat: NOW - 4000, exp: NOW - 200 }, k1),
    noExp:          sign(rs("k1"), without(base, "exp"), k1),
    noIat:          sign(rs("k1"), without(base, "iat"), k1),
    noSub:          sign(rs("k1"), without(base, "sub"), k1),
    wrongNonce:     sign(rs("k1"), { ...base, nonce: "n-other" }, k1),
    noNonce:        sign(rs("k1"), without(base, "nonce"), k1),
    multiAudNoAzp:  sign(rs("k1"), { ...base, aud: [CLIENT, "api"] }, k1),
    multiAudAzp:    sign(rs("k1"), { ...base, aud: [CLIENT, "api"], azp: CLIENT }, k1),
    azpOther:       sign(rs("k1"), { ...base, azp: "other-app" }, k1),
    badSig,
    rotated:        sign(rs("k2"), base, k2),
    unknownKid:     sign(rs("k3"), base, k2),
    algNone:        sign({ alg: "none", typ: "JWT" }, base, null),
    hsConfusion:    sign({ alg: "HS256", typ: "JWT", kid: "k1" }, base, k1.publicKey.export({ type: "spki", format: "pem" })),
    refresh:        sign(rs("k1"), without({ ...base, iat: NOW - 10 }, "nonce"), k1),
};

mkdirSync(new URL("./oauth/", import.meta.url), { recursive: true });
writeFileSync(new URL("./oauth/fixtures.json", import.meta.url), JSON.stringify({
    iss: ISS, client: CLIENT, nonce: NONCE, now: NOW,
    jwks:        { keys: [jwk(k1, "k1", "RS256"), jwk(e1, "e1", "ES256")] },
    jwksRotated: { keys: [jwk(k1, "k1", "RS256"), jwk(e1, "e1", "ES256"), jwk(k2, "k2", "RS256")] },
    tokens,
}, null, 1) + "\n");
console.log("wrote tests/oauth/fixtures.json:", Object.keys(tokens).length, "tokens");
