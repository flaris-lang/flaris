#!/usr/bin/env python3
"""Writes the ONNX fixtures that tests/test_onnx.fls reads: small models built with onnx.helper, and next to each
the inputs it is run on and the outputs onnxruntime gives for them - the numbers Onnx.fls must reproduce.

    pip install onnx onnxruntime numpy
    python3 tests/make_onnx_fixtures.py        # rewrites tests/onnx

Weights and inputs come from a seeded generator, so a rerun writes the same files. tests/onnx/<name>.json holds
{ "inputs": { name: { "shape": [...], "data": [...] } }, "outputs": { ... } }, data flattened row-major.
"""
import json
import os

import numpy as np
import onnx
import onnxruntime as ort
from onnx import TensorProto, helper, numpy_helper
from onnx.reference import ReferenceEvaluator

HERE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "onnx")
rng = np.random.default_rng(20261210)


def rand(*shape):
    return rng.standard_normal(shape).astype(np.float32)


def init(name, arr, raw=True):
    """An initializer: raw_data (as PyTorch writes) or float_data / int64_data (as onnx.helper does by default)."""
    if raw:
        return numpy_helper.from_array(arr, name)
    kind = TensorProto.INT64 if arr.dtype == np.int64 else TensorProto.FLOAT
    return helper.make_tensor(name, kind, arr.shape, arr.flatten().tolist())


def vi(name, shape, kind=TensorProto.FLOAT):
    return helper.make_tensor_value_info(name, kind, shape)


def save(name, nodes, inputs, outputs, inits, feeds, opset=13, oracle="onnxruntime"):
    graph = helper.make_graph(nodes, name, inputs, outputs, inits)
    model = helper.make_model(graph, opset_imports=[helper.make_opsetid("", opset)], producer_name="make_onnx_fixtures")
    model.ir_version = 7
    if all(o.type.tensor_type.HasField("shape") for o in graph.output):
        onnx.checker.check_model(model)     # wants every output's shape; onnxruntime validates the rest on load
    path = os.path.join(HERE, name + ".onnx")
    onnx.save(model, path)
    names = [o.name for o in graph.output]
    if oracle == "reference":       # onnx's own evaluator, the spec's numbers where onnxruntime 1.19 is wrong
        got = ReferenceEvaluator(model).run(names, feeds)
    else:
        got = ort.InferenceSession(path, providers=["CPUExecutionProvider"]).run(names, feeds)
    tensor = lambda a: {"shape": list(a.shape), "data": [v.item() for v in np.asarray(a).flatten()]}
    with open(os.path.join(HERE, name + ".json"), "w") as f:
        json.dump({"inputs": {k: tensor(v) for k, v in feeds.items()},
                   "outputs": {n: tensor(v) for n, v in zip(names, got)}}, f)
        f.write("\n")


def mlp_gemm():
    nodes = [helper.make_node("Gemm", ["X", "W1", "b1"], ["h"], transB=1),
             helper.make_node("Relu", ["h"], ["r"]),
             helper.make_node("Gemm", ["r", "W2", "b2"], ["z"], transB=1),
             helper.make_node("Softmax", ["z"], ["Y"])]
    inits = [init("W1", rand(8, 4)), init("b1", rand(8)), init("W2", rand(3, 8)), init("b2", rand(3))]
    save("mlp_gemm", nodes, [vi("X", ["N", 4])], [vi("Y", ["N", 3])], inits, {"X": rand(5, 4)})


def mlp_matmul():
    nodes = [helper.make_node("MatMul", ["X", "W1"], ["m1"]),
             helper.make_node("Add", ["m1", "b1"], ["a1"]),
             helper.make_node("Tanh", ["a1"], ["t"]),
             helper.make_node("MatMul", ["t", "W2"], ["m2"]),
             helper.make_node("Add", ["m2", "b2"], ["a2"]),
             helper.make_node("Sigmoid", ["a2"], ["Y"])]
    inits = [init("W1", rand(4, 6), raw=False), init("b1", rand(6), raw=False),
             init("W2", rand(6, 2), raw=False), init("b2", rand(2), raw=False)]
    save("mlp_matmul", nodes, [vi("X", [2, 3, 4])], [vi("Y", [2, 3, 2])], inits, {"X": rand(2, 3, 4)})


def cnn():
    var = np.abs(rand(4)) + 0.5
    nodes = [helper.make_node("Conv", ["X", "W1", "B1"], ["c1"], pads=[1, 1, 1, 1]),
             helper.make_node("BatchNormalization", ["c1", "s", "bb", "mu", "var"], ["n1"], epsilon=1e-3),
             helper.make_node("Relu", ["n1"], ["r1"]),
             helper.make_node("MaxPool", ["r1"], ["p1"], kernel_shape=[2, 2], strides=[2, 2]),
             helper.make_node("Conv", ["p1", "W2", "B2"], ["c2"], group=2, strides=[2, 2], pads=[0, 1, 1, 0]),
             helper.make_node("AveragePool", ["c2"], ["p2"], kernel_shape=[2, 2], pads=[1, 1, 1, 1], count_include_pad=0),
             helper.make_node("GlobalAveragePool", ["p2"], ["g"]),
             helper.make_node("Flatten", ["g"], ["f"]),
             helper.make_node("Gemm", ["f", "W3", "B3"], ["z"], transB=1),
             helper.make_node("Softmax", ["z"], ["Y"])]
    inits = [init("W1", rand(4, 3, 3, 3)), init("B1", rand(4)), init("s", rand(4)), init("bb", rand(4)),
             init("mu", rand(4)), init("var", var), init("W2", rand(6, 2, 3, 3)), init("B2", rand(6)),
             init("W3", rand(3, 6) * np.float32(0.01)), init("B3", rand(3))]          # small: a saturated Softmax hides all
    outs = [vi("Y", ["N", 3]), vi("n1", ["N", 4, 9, 9]), vi("c2", ["N", 6, 2, 2])]
    save("cnn", nodes, [vi("X", ["N", 3, 9, 9])], outs, inits, {"X": rand(2, 3, 9, 9)})


def cnn_more():
    nodes = [helper.make_node("Conv", ["X", "W1"], ["c1"], dilations=[2, 2], pads=[2, 1, 2, 2]),
             helper.make_node("LeakyRelu", ["c1"], ["l1"], alpha=0.1),
             helper.make_node("MaxPool", ["l1"], ["p1"], kernel_shape=[3, 3], strides=[2, 2], auto_pad="SAME_UPPER"),
             helper.make_node("AveragePool", ["X"], ["Y2"], kernel_shape=[3, 2], strides=[2, 1], pads=[1, 0, 1, 1],
                              count_include_pad=1),
             helper.make_node("Conv", ["X", "W2", "B2"], ["Y3"], kernel_shape=[2, 3], strides=[1, 2],
                              auto_pad="SAME_LOWER")]
    inits = [init("W1", rand(4, 2, 3, 3)), init("W2", rand(3, 2, 2, 3)), init("B2", rand(3))]
    outs = [vi(n, None) for n in ("p1", "Y2", "Y3", "l1")]
    save("cnn_more", nodes, [vi("X", [1, 2, 7, 8])], outs, inits,
         {"X": rand(1, 2, 7, 8)})


def conv1d():
    nodes = [helper.make_node("Conv", ["X", "W", "B"], ["c"], strides=[2], pads=[1, 1]),
             helper.make_node("Relu", ["c"], ["r"]),
             helper.make_node("MaxPool", ["r"], ["p"], kernel_shape=[2], strides=[2]),
             helper.make_node("Flatten", ["p"], ["Y"])]
    inits = [init("W", rand(3, 2, 3)), init("B", rand(3))]
    save("conv1d", nodes, [vi("X", [2, 2, 11])], [vi("Y", None)], inits, {"X": rand(2, 2, 11)})


def elementwise():
    nodes = [helper.make_node("Add", ["A", "B"], ["Y1"]),                       # [2,3,4] + [3,1]
             helper.make_node("Mul", ["A", "C"], ["Y2"]),                       # [2,3,4] * [4]
             helper.make_node("Sub", ["B", "C"], ["Y3"]),                       # [3,1] - [4] -> [3,4]
             helper.make_node("Div", ["A", "two"], ["Y4"]),                     # / scalar
             helper.make_node("Abs", ["A"], ["abs"]),
             helper.make_node("Add", ["abs", "one"], ["abs1"]),
             helper.make_node("Pow", ["abs1", "half"], ["Y5"]),
             helper.make_node("Max", ["A", "B"], ["Y6"]),
             helper.make_node("Min", ["A", "C"], ["Y7"]),
             helper.make_node("Clip", ["A", "lo", "hi"], ["Y8"]),
             helper.make_node("Exp", ["A"], ["Y9"]),
             helper.make_node("Log", ["abs1"], ["Y10"]),
             helper.make_node("Sqrt", ["abs"], ["Y11"]),
             helper.make_node("Neg", ["A"], ["Y12"]),
             helper.make_node("Erf", ["A"], ["Y13"]),
             helper.make_node("Gemm", ["P", "Q", "R"], ["Y14"], alpha=0.5, beta=2.0, transA=1),   # P [3,2]ᵀ·Q [3,4] + R [1,4]
             helper.make_node("Constant", [], ["k"], value=numpy_helper.from_array(np.array([[1.5, -2.0]], np.float32))),
             helper.make_node("Mul", ["k", "D"], ["Y15"]),                      # [1,2] * [3,1]
             helper.make_node("Identity", ["Y15"], ["Y16"]),
             helper.make_node("Dropout", ["Y16"], ["Y17"]),
             helper.make_node("MatMul", ["E", "F"], ["Y18"]),                   # [2,1,3,4]·[3,4,2]: batches broadcast
             helper.make_node("MatMul", ["C", "F"], ["Y19"])]                   # [4]·[3,4,2] -> [3,2]
    inits = [init("two", np.array(2.0, np.float32)), init("one", np.array(1.0, np.float32)),
             init("half", np.array(0.5, np.float32)), init("lo", np.array(-0.5, np.float32)),
             init("hi", np.array(0.7, np.float32))]
    feeds = {"A": rand(2, 3, 4), "B": rand(3, 1), "C": rand(4), "P": rand(3, 2), "Q": rand(3, 4), "R": rand(1, 4),
             "D": rand(3, 1), "E": rand(2, 1, 3, 4), "F": rand(3, 4, 2)}
    ins = [vi(k, list(v.shape)) for k, v in feeds.items()]
    outs = [vi("Y%d" % i, None) for i in range(1, 18) if i != 16] + [vi("Y16", None), vi("Y18", None), vi("Y19", None)]
    save("elementwise", nodes, ins, outs, inits, feeds)


def shapes():
    nodes = [helper.make_node("Shape", ["X"], ["sh"]),
             helper.make_node("Gather", ["sh", "zero"], ["n"], axis=0),
             helper.make_node("Unsqueeze", ["n", "axes0"], ["n1"]),
             helper.make_node("Concat", ["n1", "minus1"], ["newshape"], axis=0),
             helper.make_node("Reshape", ["X", "newshape"], ["Y1"]),           # PyTorch's x.view(x.size(0), -1)
             helper.make_node("Transpose", ["X"], ["Y2"], perm=[0, 2, 3, 1]),
             helper.make_node("Slice", ["X", "st", "en", "ax", "sp"], ["Y3"]),
             helper.make_node("Slice", ["X", "st2", "en2", "ax2", "sp2"], ["Y4"]),   # negative step
             helper.make_node("ReduceMean", ["X"], ["Y5"], axes=[1, 3], keepdims=1),
             helper.make_node("ReduceSum", ["X", "ax3"], ["Y6"], keepdims=0),
             helper.make_node("ArgMax", ["X"], ["Y7"], axis=2, keepdims=0),
             helper.make_node("Softmax", ["X"], ["Y8"], axis=1),
             helper.make_node("LogSoftmax", ["X"], ["Y9"]),
             helper.make_node("Gather", ["X", "idx"], ["Y10"], axis=1),
             helper.make_node("Reshape", ["X", "keep"], ["Y11"]),               # 0 copies a dimension
             helper.make_node("Flatten", ["X"], ["Y12"], axis=2),
             helper.make_node("Squeeze", ["Y5", "sq"], ["Y13"]),
             helper.make_node("Concat", ["X", "X"], ["Y14"], axis=2),
             helper.make_node("Cast", ["X"], ["xi"], to=TensorProto.INT64),
             helper.make_node("Cast", ["xi"], ["Y15"], to=TensorProto.FLOAT),
             helper.make_node("ArgMax", ["X"], ["Y16"], axis=-1, keepdims=1, select_last_index=1)]
    i64 = lambda *v: np.array(v, np.int64)
    inits = [init("zero", np.array(0, np.int64)), init("axes0", i64(0)), init("minus1", i64(-1)),
             init("st", i64(1, 0)), init("en", i64(3, -1)), init("ax", i64(1, 3)), init("sp", i64(1, 2)),
             init("st2", i64(-1)), init("en2", i64(-100)), init("ax2", i64(3)), init("sp2", i64(-2)),
             init("ax3", i64(2)), init("idx", np.array([[0, -1], [2, 1]], np.int64)), init("keep", i64(0, 3, -1)),
             init("sq", i64(1, 3))]
    x = rand(2, 3, 4, 5) * 3.0
    x[0, 0, 0, :] = [2.7, -1.5, 2.0, -0.4, 4.0]                                  # Cast's truncation; ArgMax ties
    x[1, 2, 3, :] = [1.0, 3.0, 3.0, 0.0, 3.0]
    outs = [vi("Y%d" % i, None, TensorProto.INT64 if i in (7, 16) else TensorProto.FLOAT) for i in range(1, 17)]
    save("shapes", nodes, [vi("X", ["N", 3, 4, 5])], outs, inits, {"X": x})


def opset9():
    nodes = [helper.make_node("Softmax", ["X"], ["Y1"], axis=1),                # opset < 13: flattened to 2-D at axis
             helper.make_node("Clip", ["X"], ["Y2"], min=-0.3, max=0.4),
             helper.make_node("Slice", ["X"], ["Y3"], starts=[1], ends=[3], axes=[2]),
             helper.make_node("Unsqueeze", ["X"], ["Y4"], axes=[0, 3]),
             helper.make_node("Squeeze", ["Y4"], ["Y5"], axes=[0]),
             helper.make_node("ReduceMean", ["X"], ["Y6"], axes=[2], keepdims=0)]
    save("opset9", nodes, [vi("X", [2, 3, 4])], [vi("Y%d" % i, None) for i in range(1, 7)], [], {"X": rand(2, 3, 4)},
         opset=9)


def pool_ceil():
    # ceil_mode: onnxruntime 1.19 keeps a last window that starts in the end padding (all -FLT_MAX); the spec, onnx's
    # shape inference and PyTorch drop it. Y2's last window is inside the data, where all agree.
    nodes = [helper.make_node("MaxPool", ["X"], ["Y1"], kernel_shape=[2, 2], strides=[3, 3], pads=[1, 1, 1, 1],
                              ceil_mode=1),
             helper.make_node("AveragePool", ["X"], ["Y2"], kernel_shape=[3, 3], strides=[2, 2], ceil_mode=1)]
    save("pool_ceil", nodes, [vi("X", [1, 2, 7, 8])], [vi("Y1", [1, 2, 3, 3]), vi("Y2", [1, 2, 3, 4])], [],
         {"X": rand(1, 2, 7, 8)}, oracle="reference")


def refused():
    """Models Onnx.fls must refuse with the reason; written as they are, never run."""
    def write(name, nodes, inits):
        graph = helper.make_graph(nodes, name, [vi("X", [2, 3])], [vi("Y", None)], inits)
        model = helper.make_model(graph, opset_imports=[helper.make_opsetid("", 13), helper.make_opsetid("com.example", 1)])
        model.ir_version = 7
        with open(os.path.join(HERE, name + ".onnx"), "wb") as f:   # not onnx.save: it would follow external data
            f.write(model.SerializeToString())
    write("refused_ops", [helper.make_node("TopK", ["X", "k"], ["v", "i"], axis=1),
                          helper.make_node("Relu", ["v"], ["r"]),
                          helper.make_node("TopK", ["r", "k"], ["v2", "i2"], axis=1),
                          helper.make_node("Foo", ["v2"], ["Y"], domain="com.example")],
          [init("k", np.array([1], np.int64))])
    write("refused_fp16", [helper.make_node("Add", ["X", "h"], ["Y"])],
          [numpy_helper.from_array(rand(3).astype(np.float16), "h")])
    ext = helper.make_tensor("e", TensorProto.FLOAT, [3], [])
    ext.data_location = TensorProto.EXTERNAL
    ext.external_data.add(key="location", value="weights.bin")
    write("refused_attr", [helper.make_node("Gemm", ["X", "W"], ["Y"], transB=1.5)], [init("W", rand(2, 3))])
    big = helper.make_tensor("b", TensorProto.FLOAT, [1], [0.0])
    big.dims[:] = [1 << 32, 1 << 32]                    # the count wraps to 0 in int64: "no data" would fit
    write("refused_dims", [helper.make_node("Add", ["X", "b"], ["Y"])], [big])
    write("refused_external", [helper.make_node("Add", ["X", "e"], ["Y"])], [ext])


if __name__ == "__main__":
    os.makedirs(HERE, exist_ok=True)
    for make in (mlp_gemm, mlp_matmul, cnn, cnn_more, conv1d, elementwise, shapes, opset9, pool_ceil, refused):
        make()
        print("wrote", make.__name__)
