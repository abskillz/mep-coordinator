# -*- coding: utf-8 -*-
"""2D polyline helpers for corridor paths. All values in millimetres.

Works on IronPython 2.7 and CPython 3: no f-strings, no type hints.
"""
from __future__ import division

import math


class PathError(ValueError):
    """The corridor lines cannot be turned into one open polyline."""


def sub(a, b):
    return (a[0] - b[0], a[1] - b[1])


def add(a, b):
    return (a[0] + b[0], a[1] + b[1])


def mul(a, k):
    return (a[0] * k, a[1] * k)


def dot(a, b):
    return a[0] * b[0] + a[1] * b[1]


def cross(a, b):
    return a[0] * b[1] - a[1] * b[0]


def length(a):
    return math.hypot(a[0], a[1])


def dist(a, b):
    return length(sub(a, b))


def normalize(a):
    n = length(a)
    if n == 0:
        raise PathError("zero-length segment")
    return (a[0] / n, a[1] / n)


def left_normal(d):
    """Unit normal pointing to the left of direction d."""
    return (-d[1], d[0])


def chain_segments(segments, start_index=0, tol=10.0):
    """Order loose line segments into one open polyline.

    segments: list of ((x, y), (x, y)) in any order and direction.
    start_index: the polyline starts at the free end of this segment
        (the first line the user picked).
    tol: endpoints closer than this are treated as the same point.

    Returns a list of (x, y) points. Raises PathError for junctions,
    loops, gaps, or when the start segment is not at an end.
    """
    if not segments:
        raise PathError("no corridor lines given")

    nodes = []

    def node_id(p):
        for i, q in enumerate(nodes):
            if dist(p, q) <= tol:
                return i
        nodes.append((float(p[0]), float(p[1])))
        return len(nodes) - 1

    edges = []
    for a, b in segments:
        ia, ib = node_id(a), node_id(b)
        if ia == ib:
            raise PathError("a corridor line is shorter than the join tolerance")
        edges.append((ia, ib))

    degree = [0] * len(nodes)
    for ia, ib in edges:
        degree[ia] += 1
        degree[ib] += 1

    for i, d in enumerate(degree):
        if d > 2:
            raise PathError(
                "junction at ({0:.0f}, {1:.0f}): more than two lines meet there. "
                "Junctions are not supported yet; route one corridor at a time.".format(*nodes[i]))

    ends = [i for i, d in enumerate(degree) if d == 1]
    if not ends:
        raise PathError("the corridor lines form a closed loop")
    if len(ends) != 2:
        raise PathError("the corridor lines are not connected into one path "
                        "(gap larger than {0:.0f} mm?)".format(tol))

    first = edges[start_index]
    if degree[first[0]] == 1:
        current = first[0]
    elif degree[first[1]] == 1:
        current = first[1]
    else:
        raise PathError("the first picked line must be at one end of the corridor")

    used = set()
    order = [current]
    while True:
        nxt = None
        for k, (ia, ib) in enumerate(edges):
            if k in used:
                continue
            if ia == current:
                nxt = (k, ib)
                break
            if ib == current:
                nxt = (k, ia)
                break
        if nxt is None:
            break
        used.add(nxt[0])
        current = nxt[1]
        order.append(current)

    if len(used) != len(edges):
        raise PathError("some corridor lines are not connected to the rest")

    return [nodes[i] for i in order]


def simplify(points, angle_tol_deg=0.5):
    """Drop interior points where the path goes straight on."""
    if len(points) < 3:
        return list(points)
    tol = math.radians(angle_tol_deg)
    out = [points[0]]
    for i in range(1, len(points) - 1):
        d0 = normalize(sub(points[i], out[-1]))
        d1 = normalize(sub(points[i + 1], points[i]))
        angle = math.atan2(abs(cross(d0, d1)), dot(d0, d1))
        if angle > tol:
            out.append(points[i])
    out.append(points[-1])
    return out


def offset_polyline(points, s):
    """Offset an open polyline sideways by s (positive = left of travel).

    Corners are mitred: each new corner is where the two offset lines meet,
    so parallel services stay parallel and keep their order around a bend.
    """
    if len(points) < 2:
        raise PathError("a path needs at least two points")
    dirs = [normalize(sub(points[i + 1], points[i])) for i in range(len(points) - 1)]
    normals = [left_normal(d) for d in dirs]

    out = [add(points[0], mul(normals[0], s))]
    for j in range(1, len(points) - 1):
        n0, n1 = normals[j - 1], normals[j]
        c = dot(n0, n1)
        if c < -0.999:
            raise PathError("the corridor turns back on itself at point {0}".format(j))
        if abs(cross(dirs[j - 1], dirs[j])) < 1e-9:
            out.append(add(points[j], mul(n1, s)))
        else:
            out.append(add(points[j], mul(add(n0, n1), s / (1.0 + c))))
    out.append(add(points[-1], mul(normals[-1], s)))
    return out


def cumulative_lengths(points):
    total = 0.0
    out = [0.0]
    for i in range(1, len(points)):
        total += dist(points[i - 1], points[i])
        out.append(total)
    return out


def slope_profile(points, z0, slope):
    """Elevation at each point when falling by `slope` (mm per mm) from z0."""
    if not slope:
        return [float(z0)] * len(points)
    return [z0 - slope * L for L in cumulative_lengths(points)]


def turn_angles(points):
    """Signed turn at each interior point in degrees (positive = left turn)."""
    out = []
    for i in range(1, len(points) - 1):
        d0 = normalize(sub(points[i], points[i - 1]))
        d1 = normalize(sub(points[i + 1], points[i]))
        out.append(math.degrees(math.atan2(cross(d0, d1), dot(d0, d1))))
    return out
