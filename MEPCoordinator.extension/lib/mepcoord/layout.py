# -*- coding: utf-8 -*-
"""Turn a corridor centreline + typical section into 3D runs (millimetres)."""
from __future__ import division

from mepcoord import geometry
from mepcoord.section import Issue


class Run(object):
    """One service's path: a list of (x, y, z) centreline points."""

    def __init__(self, service, points):
        self.service = service
        self.points = points

    def segments(self):
        return list(zip(self.points[:-1], self.points[1:]))

    def __repr__(self):
        return "Run({0}, {1} pts)".format(self.service.id, len(self.points))


def lateral_offset(service, corridor_width):
    """Signed offset from the centreline; positive = left (the reference wall side)."""
    return corridor_width / 2.0 - service.center_offset


def build_runs(path, corridor_width, services, min_straight=None):
    """Offset the centreline for every service.

    path: centreline points (x, y) from geometry.chain_segments, start first.
    min_straight: shortest segment (mm) that still leaves room for elbows.
        Default: 1.5 × the service's larger dimension.

    Returns (runs, issues). Runs are only returned when no errors were found.
    """
    issues = []
    runs = []
    for svc in services:
        s = lateral_offset(svc, corridor_width)
        pts2 = geometry.offset_polyline(path, s)

        bad = False
        for i in range(len(path) - 1):
            orig = geometry.sub(path[i + 1], path[i])
            new = geometry.sub(pts2[i + 1], pts2[i])
            if geometry.dot(orig, new) <= 0:
                issues.append(Issue("error", "{0}: segment {1} of the corridor is too short for this "
                                             "service to turn the corner".format(svc.id, i + 1)))
                bad = True
                continue
            need = min_straight if min_straight is not None else 1.5 * max(svc.width, svc.height)
            seg_len = geometry.length(new)
            touches_corner = len(path) > 2
            if touches_corner and seg_len < need:
                issues.append(Issue("warning", "{0}: segment {1} is only {2:.0f} mm long; the elbow "
                                               "may not fit (wants {3:.0f})".format(svc.id, i + 1, seg_len, need)))
        if bad:
            continue

        zs = geometry.slope_profile(pts2, svc.center_elevation, svc.slope)
        if zs[-1] <= svc.height / 2.0:
            issues.append(Issue("error", "{0}: its fall takes it down to the level".format(svc.id)))
            continue
        runs.append(Run(svc, [(p[0], p[1], z) for p, z in zip(pts2, zs)]))

    if any(i.level == "error" for i in issues):
        return [], issues
    return runs, issues
