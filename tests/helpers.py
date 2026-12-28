import os
from pathlib import Path

from techpack.scheme.parts import build_scheme
from techpack.gifts.fetch import ProductNotFound
from techpack.gifts.parse import parse_page
from techpack.models import BBox, Part, Place, PrintArea, Scheme
from techpack.scheme.svg import parse_scheme

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures"
TEMPLATE = Path(os.environ.get("TECHPACK_TEMPLATE", ROOT / "template" / "template.pdf"))
CONFIG = ROOT / "config" / "techpack.yaml"
SHIELD = ROOT / "assets" / "shield.svg"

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
    return Scheme(0, True, None, (w, h), (Part("part1", bbox, (path,), "Деталь 1"),), (Place("place1", "Деталь 1", "part1", (area,)),))


class StubFetcher:
    def __init__(self, pages=None):
        self.pages = dict(pages or {})
        self.calls = []

    async def get_page(self, product_id: str) -> str:
        self.calls.append(product_id)
        if product_id in self.pages:
            return self.pages[product_id]
        if product_id in PAGES:
            return page_html(product_id)
        raise ProductNotFound("Товар не найден на gifts.ru")

    def forget(self, product_id: str) -> None:
        self.pages.pop(product_id, None)
