from __future__ import annotations

from markupsafe import Markup, escape

from techpack.models import PathMM, Scheme


def _num(value: float) -> str:
    return f"{value:.2f}".rstrip("0").rstrip(".")


def _d(path: PathMM) -> str:
    out = []
    for seg in path:
        if seg[0] == "Z":
            out.append("Z")
        else:
            out.append(seg[0] + " " + " ".join(f"{_num(x)} {_num(y)}" for x, y in seg[1:]))
    return " ".join(out)


def scheme_svg(scheme: Scheme) -> Markup:
    w, h = scheme.size_mm
    out = [f'<svg class="scheme" viewBox="0 0 {_num(w)} {_num(h)}" xmlns="http://www.w3.org/2000/svg">']
    for part in scheme.parts:
        out.append(f'<path class="outline" d="{" ".join(_d(p) for p in part.paths)}"/>')
    areas = [(place, i, area) for place in scheme.places for i, area in enumerate(place.areas)]
    areas.sort(key=lambda item: -item[2].bbox.area)  # мелкие поверх крупных
    for place, i, area in areas:
        points = " ".join(f"{_num(x)},{_num(y)}" for x, y in area.polygon)
        out.append(
            f'<polygon class="area" data-value="{escape(place.id)}:{i}" points="{points}">'
            f"<title>{escape(place.name)} — {escape(area.label())}</title></polygon>"
        )
    out.append("</svg>")
    return Markup("".join(out))
