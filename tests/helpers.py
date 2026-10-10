from pathlib import Path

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
