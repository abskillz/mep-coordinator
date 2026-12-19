# -*- coding: utf-8 -*-
"""Typical corridor section: read it from CSV and check it.

CSV columns (millimetres):
  id         short unique code, written into the element Comments
  name       description
  kind       duct | round_duct | pipe | tray | conduit
  system     Revit system type name (ducts and pipes); blank = first found
  type       Revit duct/pipe/tray/conduit type name; blank = first found
  width      rectangular width, or diameter for round kinds
  height     rectangular height (blank for round kinds)
  offset     from the reference wall (left wall, walking along the path):
             to the LEFT EDGE for rectangular, to the CENTRELINE for round
  elevation  above the level: BOTTOM for rectangular, CENTRELINE for round
  slope      optional fall along the path: 1:100, 1%, or 0.01
  priority   1 never moves ... higher numbers give way first (used later
             for junction solving; stored only for now)
"""
from __future__ import division

import csv
import io

RECT_KINDS = ("duct", "tray")
ROUND_KINDS = ("round_duct", "pipe", "conduit")
KINDS = RECT_KINDS + ROUND_KINDS


class SectionError(ValueError):
    pass


class Issue(object):
    def __init__(self, level, message):
        self.level = level  # "error" or "warning"
        self.message = message

    def __repr__(self):
        return "Issue({0!r}, {1!r})".format(self.level, self.message)


class Service(object):
    def __init__(self, sid, name, kind, system, type_name, width, height,
                 offset, elevation, slope=0.0, priority=3):
        self.id = sid
        self.name = name
        self.kind = kind
        self.system = system
        self.type_name = type_name
        self.width = float(width)
        self.height = float(height) if height else float(width)
        self.offset = float(offset)
        self.elevation = float(elevation)
        self.slope = float(slope or 0.0)
        self.priority = int(priority)

    @property
    def is_round(self):
        return self.kind in ROUND_KINDS

    @property
    def center_offset(self):
        """Distance from the reference wall to the centreline."""
        return self.offset if self.is_round else self.offset + self.width / 2.0

    @property
    def center_elevation(self):
        return self.elevation if self.is_round else self.elevation + self.height / 2.0

    def box(self):
        """(x0, z0, x1, z1) of the service in the cross-section."""
        cx, cz = self.center_offset, self.center_elevation
        hw, hh = self.width / 2.0, self.height / 2.0
        return (cx - hw, cz - hh, cx + hw, cz + hh)

    def size_label(self):
        if self.is_round:
            return u"Ø{0:.0f}".format(self.width)
        return u"{0:.0f}×{1:.0f}".format(self.width, self.height)

    def __repr__(self):
        return "Service({0})".format(self.id)


def parse_slope(text):
    text = (text or "").strip()
    if not text:
        return 0.0
    if ":" in text:
        a, b = text.split(":", 1)
        return float(a) / float(b)
    if text.endswith("%"):
        return float(text[:-1]) / 100.0
    return float(text)


def _num(row, key, line, required=True):
    raw = (row.get(key) or "").strip()
    if not raw:
        if required:
            raise SectionError("line {0}: '{1}' is required".format(line, key))
        return None
    try:
        return float(raw)
    except ValueError:
        raise SectionError("line {0}: '{1}' is not a number: {2!r}".format(line, key, raw))


def parse_rows(rows):
    services = []
    seen = set()
    for i, row in enumerate(rows):
        line = i + 2  # header is line 1
        row = dict((k.strip().lower(), v) for k, v in row.items() if k)
        sid = (row.get("id") or "").strip()
        if not sid:
            continue  # blank line
        if sid in seen:
            raise SectionError("line {0}: id '{1}' is used twice".format(line, sid))
        seen.add(sid)
        kind = (row.get("kind") or "").strip().lower()
        if kind not in KINDS:
            raise SectionError("line {0}: kind must be one of {1}, not {2!r}".format(
                line, ", ".join(KINDS), kind))
        height = _num(row, "height", line, required=kind in RECT_KINDS)
        try:
            slope = parse_slope(row.get("slope"))
        except ValueError:
            raise SectionError("line {0}: slope {1!r} not understood".format(line, row.get("slope")))
        prio = _num(row, "priority", line, required=False)
        services.append(Service(
            sid=sid,
            name=(row.get("name") or sid).strip(),
            kind=kind,
            system=(row.get("system") or "").strip(),
            type_name=(row.get("type") or "").strip(),
            width=_num(row, "width", line),
            height=height,
            offset=_num(row, "offset", line),
            elevation=_num(row, "elevation", line),
            slope=slope,
            priority=int(prio) if prio is not None else 3,
        ))
    if not services:
        raise SectionError("the section file has no services")
    return services


def load_csv(path):
    with io.open(path, "r", encoding="utf-8-sig", newline="") as f:
        return parse_rows(list(csv.DictReader(f)))


def _gap(a, b):
    """Clear distance between two boxes; negative when they overlap."""
    dx = max(b[0] - a[2], a[0] - b[2])
    dz = max(b[1] - a[3], a[1] - b[3])
    if dx < 0 and dz < 0:
        return max(dx, dz)
    if dx < 0:
        return dz
    if dz < 0:
        return dx
    return (dx ** 2 + dz ** 2) ** 0.5


def validate(services, corridor_width, min_clearance=25.0):
    """Check the typical section before routing anything."""
    issues = []
    for s in services:
        x0, z0, x1, z1 = s.box()
        if x0 < 0 or x1 > corridor_width:
            issues.append(Issue("error", "{0} sits outside the {1:.0f} mm corridor "
                                         "({2:.0f} to {3:.0f} from the reference wall)".format(
                                             s.id, corridor_width, x0, x1)))
        if z0 <= 0:
            issues.append(Issue("error", "{0} is at or below the level".format(s.id)))
    for i in range(len(services)):
        for j in range(i + 1, len(services)):
            a, b = services[i], services[j]
            g = _gap(a.box(), b.box())
            if g < 0:
                issues.append(Issue("error", "{0} and {1} overlap in the typical section".format(a.id, b.id)))
            elif g < min_clearance:
                issues.append(Issue("warning", "{0} and {1} are only {2:.0f} mm apart (min {3:.0f})".format(
                    a.id, b.id, g, min_clearance)))
    return issues
