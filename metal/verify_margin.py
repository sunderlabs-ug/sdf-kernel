"""Certify the Metal error budget for all centers in emitted scene programs."""

from decimal import Decimal, ROUND_CEILING, localcontext
from itertools import product
from math import isqrt
from pathlib import Path
import struct
import subprocess
import sys

# Fixed-point endpoints. This scale can represent every binary32 subnormal.
SCALE = 1 << 160
MIN_SUBNORMAL = SCALE >> 149
MIN_NORMAL = SCALE >> 126
MAX_FLOAT = ((1 << 24) - 1) << (160 + 104)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def point(value):
    numerator, denominator = value.as_integer_ratio()
    scaled, remainder = divmod(numerator * SCALE, denominator)
    require(remainder == 0, "input lies off the fixed-point lattice")
    return scaled, scaled


def ceil_div(x, y):
    return -(-x // y)


def add(a, b):
    return a[0] + b[0], a[1] + b[1]


def neg(a):
    return -a[1], -a[0]


def sub(a, b):
    return add(a, neg(b))


def mul(a, b):
    corners = [x * y for x in a for y in b]
    return min(corners) // SCALE, ceil_div(max(corners), SCALE)


def square(a):
    low = 0 if a[0] <= 0 <= a[1] else min(abs(a[0]), abs(a[1]))
    high = max(abs(a[0]), abs(a[1]))
    return low * low // SCALE, ceil_div(high * high, SCALE)


def sqrt(a):
    require(a[0] >= 0, "negative square root enclosure")
    low, high = (isqrt(x * SCALE) for x in a)
    return low, high + (high * high != a[1] * SCALE)


def divide(a, b):
    require(b[0] > 0, "plane normal must have positive length")
    return (
        min(x * SCALE // y for x in a for y in b),
        max(ceil_div(x * SCALE, y) for x in a for y in b),
    )


def round32(a):
    """Enclose both permitted rounding modes, with optional subnormal flushing."""
    require(max(abs(a[0]), abs(a[1])) <= MAX_FLOAT, "possible binary32 overflow")
    low, high = a
    low_step = max(MIN_SUBNORMAL, 1 << max(0, abs(low).bit_length() - 24))
    high_step = max(MIN_SUBNORMAL, 1 << max(0, abs(high).bit_length() - 24))
    low = low // low_step * low_step
    high = ceil_div(high, high_step) * high_step
    return (
        0 if 0 < low < MIN_NORMAL else low,
        0 if -MIN_NORMAL < high < 0 else high,
    )


def sum3(values, rounded):
    x, y, z = values
    return rounded(add(rounded(add(x, y)), z))


def identity(value):
    return value


def evaluate(position, program, rounded):
    stack = []
    for op, args in program:
        if op == "S":
            delta = [rounded(sub(x, c)) for x, c in zip(position, args[:3])]
            norm = rounded(sqrt(sum3((rounded(square(x)) for x in delta), rounded)))
            stack.append(rounded(sub(norm, args[3])))
        elif op == "P":
            terms = (rounded(mul(x, c)) for x, c in zip(position, args[:3]))
            stack.append(rounded(sub(sum3(terms, rounded), args[3])))
        elif op == "O":
            stack[-1] = rounded(sub(stack[-1], args[0]))
        else:
            right, left = stack.pop(), stack.pop()
            if op == "D":
                right = neg(right)
            select = min if op == "U" else max
            stack.append((select(left[0], right[0]), select(left[1], right[1])))
    return stack[0]


def read_program(path):
    sizes = {"S": 4, "P": 4, "O": 1, "U": 0, "I": 0, "D": 0}
    rows = []
    for line in path.read_text().splitlines():
        name, *bits = line.split()
        args = [struct.unpack(">d", int(bit).to_bytes(8, "big"))[0] for bit in bits]
        rows.append((name, args))
    require(len(rows) >= 3, "missing program")
    require(rows[0][0] == "grid" and len(rows[0][1]) == 6, "invalid grid")
    require(rows[1][0] == "magnitude" and len(rows[1][1]) == 1, "invalid magnitude")
    depth = 0
    for op, args in rows[2:]:
        require(op in sizes and len(args) == sizes[op], f"invalid operation {op}")
        if op in ("S", "P"):
            depth += 1
        elif op == "O":
            require(depth >= 1, "offset needs an operand")
        else:
            require(depth >= 2, f"{op} needs two operands")
            depth -= 1
        require(depth <= 16, "shader stack overflow")
    require(depth == 1, "program must produce one result")
    return rows[0][1], rows[1][1][0], rows[2:]


def certify(path):
    (n, ox, oy, oz, spacing, half), magnitude, program = read_program(path)
    require(n.is_integer() and 2 <= n <= 1024, "unsupported grid dimension")
    require(half.is_integer() and 1 <= half < n and spacing > 0, "invalid cell size")
    n, half = int(n), int(half)
    require((n - 1) % (2 * half) == 0, "cells must cover grid exactly")
    budget, _ = point(magnitude)
    require(budget > 0 and budget % (1 << 20) == 0, "invalid error budget")
    budget >>= 20  # 16 * 2^-24 * magnitude

    exact_program, gpu_program = [], []
    for op, values in program:
        args = [point(x) for x in values]
        gpu_program.append((op, [round32(x) for x in args]))
        if op == "P":
            norm = sqrt(sum3((square(x) for x in args[:3]), identity))
            # Shape.plane requires an exact unit normal. Interpret the emitted
            # direction as normalized in the real model; include its error.
            args[:3] = [divide(x, norm) for x in args[:3]]
        exact_program.append((op, args))

    stride = point(spacing)
    require(round32(stride) == stride, "grid spacing must be exact in binary32")
    axes = []
    for origin in (ox, oy, oz):
        start = point(origin)
        require(round32(start) == start, "grid origin must be exact in binary32")
        axis = []
        for index in range(half, n - 1, 2 * half):
            offset = mul(point(index), stride)
            center = add(start, offset)
            require(round32(offset) == offset and round32(center) == center,
                    "grid center must be exact in binary32")
            axis.append(center)
        axes.append(axis)

    worst = 0
    for position in product(*axes):
        ideal = evaluate(position, exact_program, identity)
        gpu = evaluate(position, gpu_program, round32)
        lo, hi = sub(gpu, ideal)
        worst = max(worst, -lo, hi)
    require(worst <= budget, f"{path.stem}: error bound {worst / SCALE:.9g} exceeds budget")
    with localcontext() as context:
        context.prec = 9
        context.rounding = ROUND_CEILING
        displayed_bound = Decimal(worst) / SCALE
    print(f"{path.stem}: {len(axes[0]) ** 3} centers, "
          f"proved error <= {displayed_bound}, budget ≈ {budget / SCALE:.9g}", flush=True)
    return budget, half * stride[0]


def main(host, shader, directory, *names):
    require(names and len(set(names)) == len(names), "provide distinct scene names")
    bounds = {name: certify(Path(directory) / f"{name}.prog") for name in names}
    result = subprocess.run([str(Path(host).resolve()), shader, directory, *names],
                            check=True, stdout=subprocess.PIPE, text=True)
    reported = set()
    for line in result.stdout.splitlines():
        if not line.startswith("threshold "):
            print(line)
            continue
        _, name, bits = line.split()
        require(name in bounds and name not in reported, "unexpected Metal threshold")
        threshold = struct.unpack(">f", int(bits).to_bytes(4, "big"))[0]
        budget, half_width = bounds[name]
        remaining = point(threshold)[0] - budget
        # Exact comparison against half_width * sqrt(3).
        require(remaining >= 0 and remaining ** 2 >= 3 * half_width ** 2,
                f"{name}: Metal threshold is below radius plus budget")
        reported.add(name)
    require(reported == bounds.keys(), "missing Metal threshold")


if __name__ == "__main__":
    try:
        main(*sys.argv[1:])
    except (ValueError, OSError, TypeError, OverflowError, subprocess.CalledProcessError) as error:
        raise SystemExit(f"margin verification failed: {error}")
