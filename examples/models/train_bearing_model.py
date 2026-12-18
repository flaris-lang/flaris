#!/usr/bin/env python3
"""Trains the bearing-fault classifier examples/16_predictive_maintenance.fls runs, and exports it as ONNX.

    pip install numpy onnx            # onnxruntime too, to cross-check the export
    python3 examples/models/train_bearing_model.py

The work a data team does in PyTorch, kept to numpy: simulate the pump's vibration (the same model the example's
simulated transmitter uses), compute the same six features the example computes, train a small network, and export
it with the feature scaling folded in, so the device feeds raw features. Writes bearing_model.onnx next to this script
and puts the same bytes, as base64, into the example's MODEL_B64 constant. A seeded generator: a rerun writes the
same model.
"""
import base64
import os
import re

import numpy as np
import onnx
from onnx import TensorProto, helper, numpy_helper

HERE = os.path.dirname(os.path.abspath(__file__))
EXAMPLE = os.path.join(HERE, "..", "16_predictive_maintenance.fls")

FS, N = 12800.0, 2048                       # the transmitter: 12.8 kHz, 2048 samples (0.16 s) per capture
SHAFT, BPFO = 25.0, 89.5                    # 1500 rpm; the outer race's defect frequency, 3.58 x shaft speed
RES, TAU = 3000.0, 0.0008                   # the structural resonance each defect impact rings, and its decay


def capture(severity, rng):
    """One capture in g, at the transmitter's 1/1000 g resolution: shaft and 2x running speed under a varying
    load, noise, and for a damaged bearing a decaying 3 kHz ring at each impact."""
    t = np.arange(N) / FS
    load = rng.uniform(0.8, 1.2)
    x = load * (np.sin(2 * np.pi * SHAFT * t + rng.uniform(0, 2 * np.pi))
                + 0.3 * np.sin(2 * np.pi * 2 * SHAFT * t + rng.uniform(0, 2 * np.pi)))
    x = x + rng.normal(0.0, 0.25, N)
    if severity > 0:
        tk = rng.uniform(0, 1 / BPFO)
        while tk < N / FS:
            hit = tk + rng.normal(0.0, 0.01 / BPFO)
            i0 = max(0, int(np.ceil(hit * FS)))
            span = np.arange(i0, min(N, i0 + int(5 * TAU * FS)))
            dt = span / FS - hit
            x[span] += 4.0 * severity * np.exp(-dt / TAU) * np.sin(2 * np.pi * RES * dt)
            tk += 1 / BPFO
    return np.round(x * 1000) / 1000


def features(x):
    """log RMS, kurtosis, crest factor, and the share of spectral power below 500 Hz, 500-2000 Hz and above 2 kHz."""
    rms = np.sqrt(np.mean(x * x))
    mu = x.mean()
    var = np.mean((x - mu) ** 2)
    kurt = np.mean((x - mu) ** 4) / var ** 2
    crest = np.max(np.abs(x)) / rms
    p = np.abs(np.fft.fft(x)) ** 2
    k = np.arange(1, N // 2)
    hz = k * FS / N
    tot = p[k].sum()
    band = lambda lo, hi: p[k][(hz >= lo) & (hz < hi)].sum() / tot
    return [np.log(rms), kurt, crest, band(0, 500), band(500, 2000), band(2000, FS)]


def dataset(n, rng):
    """Half healthy, half damaged from early (0.25) to severe (1.0); label 1 = damaged."""
    sev = np.where(np.arange(n) % 2 == 1, rng.uniform(0.25, 1.0, n), 0.0)
    X = np.array([features(capture(s, rng)) for s in sev])
    return X, (sev > 0).astype(np.int64)


def train(X, y, rng, hidden=8, steps=3000, rate=0.01):
    """A 6-8-2 network, tanh then softmax, full-batch Adam on cross-entropy, on standardized features."""
    mean, std = X.mean(0), X.std(0)
    Z = (X - mean) / std
    P = [rng.normal(0, 0.5, (hidden, Z.shape[1])), np.zeros(hidden), rng.normal(0, 0.5, (2, hidden)), np.zeros(2)]
    M = [np.zeros_like(p) for p in P]
    V = [np.zeros_like(p) for p in P]
    Y = np.eye(2)[y]
    for step in range(1, steps + 1):
        h = np.tanh(Z @ P[0].T + P[1])
        z = h @ P[2].T + P[3]
        q = np.exp(z - z.max(1, keepdims=True))
        q /= q.sum(1, keepdims=True)
        dz = (q - Y) / len(Z)
        dh = (dz @ P[2]) * (1 - h * h)
        G = [dh.T @ Z, dh.sum(0), dz.T @ h, dz.sum(0)]
        for i in range(4):
            M[i] = 0.9 * M[i] + 0.1 * G[i]
            V[i] = 0.999 * V[i] + 0.001 * G[i] * G[i]
            P[i] -= rate * (M[i] / (1 - 0.9 ** step)) / (np.sqrt(V[i] / (1 - 0.999 ** step)) + 1e-8)
    return mean, std, P


def forward(X, mean, std, P):
    h = np.tanh(((X - mean) / std) @ P[0].T + P[1])
    z = h @ P[2].T + P[3]
    q = np.exp(z - z.max(1, keepdims=True))
    return q / q.sum(1, keepdims=True)


def export(mean, std, P):
    f32 = lambda a: np.asarray(a, np.float32)
    inits = [numpy_helper.from_array(f32(mean), "mean"), numpy_helper.from_array(f32(std), "std"),
             numpy_helper.from_array(f32(P[0]), "W1"), numpy_helper.from_array(f32(P[1]), "b1"),
             numpy_helper.from_array(f32(P[2]), "W2"), numpy_helper.from_array(f32(P[3]), "b2")]
    nodes = [helper.make_node("Sub", ["features", "mean"], ["centered"]),
             helper.make_node("Div", ["centered", "std"], ["scaled"]),
             helper.make_node("Gemm", ["scaled", "W1", "b1"], ["h"], transB=1),
             helper.make_node("Tanh", ["h"], ["a"]),
             helper.make_node("Gemm", ["a", "W2", "b2"], ["z"], transB=1),
             helper.make_node("Softmax", ["z"], ["p"], axis=1)]
    graph = helper.make_graph(nodes, "bearing", [helper.make_tensor_value_info("features", TensorProto.FLOAT, ["N", 6])],
                              [helper.make_tensor_value_info("p", TensorProto.FLOAT, ["N", 2])], inits)
    model = helper.make_model(graph, opset_imports=[helper.make_opsetid("", 13)], producer_name="train_bearing_model.py")
    model.ir_version = 7
    onnx.checker.check_model(model)
    return model.SerializeToString()


def main():
    rng = np.random.default_rng(20261210)
    Xtr, ytr = dataset(1600, rng)
    Xte, yte = dataset(600, rng)
    # numpy 2.0 on macOS (Accelerate) raises floating-point warnings in matmul on finite data; a real overflow shows
    # in the check after.
    with np.errstate(divide="ignore", over="ignore", invalid="ignore"):
        mean, std, P = train(Xtr, ytr, rng)
        acc = lambda X, y: float((forward(X, mean, std, P).argmax(1) == y).mean())
        accuracy = (acc(Xtr, ytr), acc(Xte, yte))
    if not all(np.isfinite(p).all() for p in P):
        raise SystemExit("training diverged")
    print("accuracy: train %.3f, held-out %.3f" % accuracy)
    data = export(mean, std, P)
    try:
        import onnxruntime as ort
        got = ort.InferenceSession(data, providers=["CPUExecutionProvider"]).run(["p"], {"features": Xte.astype(np.float32)})[0]
        with np.errstate(divide="ignore", over="ignore", invalid="ignore"):
            want = forward(Xte, mean, std, P)
        print("onnxruntime agrees with numpy to %.1e" % np.abs(got - want).max())
    except ImportError:
        print("onnxruntime not installed: export not cross-checked")
    with open(os.path.join(HERE, "bearing_model.onnx"), "wb") as f:
        f.write(data)
    src = open(EXAMPLE).read()
    line = 'const MODEL_B64 = "%s";' % base64.b64encode(data).decode()
    src, n = re.subn(r'^const MODEL_B64 = ".*";$', lambda m: line, src, flags=re.M)
    if n != 1:
        raise SystemExit("MODEL_B64 not found in " + EXAMPLE)
    open(EXAMPLE, "w").write(src)
    print("wrote bearing_model.onnx (%d bytes) and the example's MODEL_B64" % len(data))


if __name__ == "__main__":
    main()
