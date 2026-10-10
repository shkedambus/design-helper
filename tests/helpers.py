from pathlib import Path

from techpack.faces import build_scheme
from techpack.gifts.parse import parse_page
from techpack.models import BBox, Part, Place, PrintArea, Scheme
from techpack.svgscheme import parse_scheme

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures"
TEMPLATE = ROOT / "template" / "template.pdf"
CONFIG = ROOT / "config" / "techpack.yaml"

GIFTS = FIXTURES / "gifts"
PAGES = {
    "177480": GIFTS / "177480_zippa_xs.html",
    "165000": GIFTS / "165000_tie_up_box.html",
    "172889": GIFTS / "172889_tactum_flash.html",
    "164402": GIFTS / "164402_woodline_set.html",
    "140000": GIFTS / "140000_no_scheme_backpack.html",
}


def page_html(pid: str) -> str:
    return PAGES[pid].read_text(encoding="utf-8")


def scheme_for(pid: str, index: int = 0):
    page = parse_page(pid, page_html(pid))
    return build_scheme(index, parse_scheme(page.svgs[index]), page.layers, page.methods)


def square(x0, y0, x1, y1):
    path = (("M", (x0, y0)), ("L", (x1, y0)), ("L", (x1, y1)), ("L", (x0, y1)), ("Z",))
    return path, BBox(x0, y0, x1, y1)


def box_scheme(w: float, h: float) -> Scheme:
    path, bbox = square(0.0, 0.0, w, h)
    area = PrintArea("part1", ((0.0, 0.0), (w, 0.0), (w, h), (0.0, h)), bbox, ())
    return Scheme(0, True, None, (w, h), (Part("part1", bbox, (path,)),), (Place("place1", "Деталь 1", "part1", (area,)),))
