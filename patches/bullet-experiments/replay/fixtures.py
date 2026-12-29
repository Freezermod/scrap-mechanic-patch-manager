"""Generate deterministic synthetic post-initialization states without game assets."""
import random
import struct


def row(a, b, axis, rhs, bound, friction=0.0, passes=550):
    r = bytearray(192)
    # Opposing Jacobians with nonzero, symmetric angular terms.
    for idx, val in enumerate((0.125, 1.0, -0.125, -1.0, 0.125, -0.125)):
        struct.pack_into("<f", r, 16*idx + 4*axis, val)
    struct.pack_into("<6f", r, 0x80, friction, 0.4, rhs, 0.005, *bound)
    struct.pack_into("<I", r, 0xa8, passes)
    struct.pack_into("<II", r, 0xb0, a, b)
    return r


def write_fixture(path):
    rng = random.Random(42)
    n = 65
    with path.open("wb") as out:
        for sample in range(1, 4):
            pairs = [(i, i+1) for i in range(0, n-1, 2)] + [(i, i+1) for i in range(1, n-2, 2)]
            contacts = [(n-1, i) for i in range(0, n-1, 3)]
            if sample == 2:
                # Disjoint bodies, crossing edges, widely varying iteration limits.
                pairs += [tuple(rng.sample(range(n-1), 2)) for _ in range(80)]
                rng.shuffle(pairs)
                contacts += [tuple(rng.sample(range(n-1), 2)) for _ in range(30)]
            if sample == 3:
                # A single owner incident to every joint and contact.
                pairs = [(i, 0) for i in range(1, n-1)]
                contacts = [(0, n-1)] * 20
            out.write(struct.pack("<4I", sample, n, 3*len(pairs), len(contacts)))
            for i in range(n):
                body = bytearray(256)
                mass = 0.0 if i == n-1 else 1.0
                struct.pack_into("<3f", body, 0x80, mass, mass, mass)
                out.write(body)
            for i, (a, b) in enumerate(pairs):
                for axis in range(3):
                    out.write(row(a, b, axis, rng.uniform(-0.2, 0.2), (-2, 2),
                                  passes=(2, 15, 550)[i % 3]))
            for i, (a, b) in enumerate(contacts):
                out.write(row(a, b, 1, 0.13 if i % 4 else -0.1, (0, 5)))
            for i, (a, b) in enumerate(contacts):
                out.write(row(a, b, 2, 0.17, (-0.0, 0), friction=0.75 if i % 2 else 0.0))
