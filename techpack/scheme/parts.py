from __future__ import annotations

from collections import Counter
from dataclasses import replace

from techpack.models import BBox, Method, Part, PathMM, Place, PrintArea, Scheme
from techpack.scheme.svg import RawScheme

PART_TOLERANCE_MM = 0.5


def _clusters(boxes: list[BBox], tol: float) -> list[list[int]]:
    parent = list(range(len(boxes)))

    def find(a: int) -> int:
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    for i in range(len(boxes)):
        for j in range(i + 1, len(boxes)):
            if boxes[i].intersects(boxes[j], tol):
                parent[find(i)] = find(j)
    groups: dict[int, list[int]] = {}
    for i in range(len(boxes)):
        groups.setdefault(find(i), []).append(i)
    return list(groups.values())


def _parts(outlines: tuple[tuple[PathMM, BBox], ...]) -> tuple[Part, ...]:
    boxes = [bbox for _, bbox in outlines]
    groups = []
    for idx in _clusters(boxes, PART_TOLERANCE_MM):
        bbox = boxes[idx[0]]
        for i in idx[1:]:
            bbox = bbox.union(boxes[i])
        groups.append((bbox, tuple(outlines[i][0] for i in idx)))
    groups.sort(key=lambda g: (round(g[0].y0, 1), g[0].x0))
    return tuple(Part(f"part{n}", bbox, paths) for n, (bbox, paths) in enumerate(groups, 1))


def _part_for(bbox: BBox, parts: tuple[Part, ...]) -> Part:
    cx, cy = bbox.center
    inside = [p for p in parts if p.bbox.contains((cx, cy))]
    if inside:
        return min(inside, key=lambda p: p.bbox.area)
    return min(parts, key=lambda p: (p.bbox.center[0] - cx) ** 2 + (p.bbox.center[1] - cy) ** 2)


def _part_no(part_id: str) -> int:
    return int(part_id.removeprefix("part"))


def _largest(areas: list[PrintArea]) -> PrintArea:
    return max(areas, key=lambda a: a.bbox.area)


def _places(raw: RawScheme, parts, layers, methods) -> tuple[Place, ...]:
    named: dict[tuple[str, str], list[PrintArea]] = {}
    unnamed: list[PrintArea] = []
    for layer_id, polygon in raw.prints:
        name, method_ids = layers.get(layer_id, (None, ()))
        area = PrintArea(
            layer_id,
            polygon,
            BBox.of_points(polygon),
            tuple(Method(i, methods.get(i, f"метод {i}")) for i in method_ids),
        )
        if name is None:
            unnamed.append(area)
        else:
            named.setdefault((name, _part_for(area.bbox, parts).id), []).append(area)

    groups: list[tuple[str | None, str, list[PrintArea]]] = [(n, pid, lst) for (n, pid), lst in named.items()]
    for idx in _clusters([a.bbox for a in unnamed], 0.0) if unnamed else []:
        lst = [unnamed[i] for i in idx]
        groups.append((None, _part_for(_largest(lst).bbox, parts).id, lst))

    order = {p.id: i for i, p in enumerate(parts)}
    groups.sort(key=lambda g: (order[g[1]], round(_largest(g[2]).bbox.center[1], 1), _largest(g[2]).bbox.center[0]))

    name_counts = Counter(n for n, _, _ in groups if n)
    places = []
    for k, (name, part_id, lst) in enumerate(groups, 1):
        if name is None:
            title = f"Место {k}, деталь {_part_no(part_id)}"
        elif name_counts[name] > 1:
            title = f"{name} (деталь {_part_no(part_id)})"
        else:
            title = name
        places.append(Place(f"place{k}", title, part_id, tuple(sorted(lst, key=lambda a: a.bbox.area))))
    return tuple(places)


def _fallback_places(parts: tuple[Part, ...]) -> tuple[Place, ...]:
    places = []
    for k, part in enumerate(parts, 1):
        b = part.bbox
        polygon = ((b.x0, b.y0), (b.x1, b.y0), (b.x1, b.y1), (b.x0, b.y1))
        area = PrintArea(part.id, polygon, b, ())
        places.append(Place(f"place{k}", f"Деталь {_part_no(part.id)}", part.id, (area,)))
    return tuple(places)


def _common_name(names: list[str]) -> str | None:
    """Общее имя мест одной детали: одно имя целиком или общая часть до запятой."""
    unique = list(dict.fromkeys(names))
    if len(unique) == 1:
        return unique[0]
    heads = {n.split(",", 1)[0].strip() for n in unique}
    return heads.pop() if len(heads) == 1 and unique else None


def _named_parts(parts: tuple[Part, ...], raw: RawScheme, layers) -> tuple[Part, ...]:
    names: dict[str, list[str]] = {}
    for layer_id, polygon in raw.prints:
        name = layers.get(layer_id, (None, ()))[0]
        if name:
            names.setdefault(_part_for(BBox.of_points(polygon), parts).id, []).append(name)
    return tuple(
        replace(p, name=_common_name(names.get(p.id, [])) or f"Деталь {_part_no(p.id)}") for p in parts
    )


def build_scheme(index: int, raw: RawScheme, layers, methods) -> Scheme:
    if not raw.usable:
        return Scheme(index, False, raw.reason, raw.size_mm, (), ())
    parts = _parts(raw.outlines)
    if not parts:
        return Scheme(index, False, "в схеме нет контуров изделия", raw.size_mm, (), ())
    parts = _named_parts(parts, raw, layers)
    places = _places(raw, parts, layers, methods) if raw.prints else _fallback_places(parts)
    return Scheme(index, True, None, raw.size_mm, parts, places)
