"""Icons (200x200) and banners (1120x560) of the Apps Store pages.

    python store_pages/art.py [icons|banners] [module ...]

Each picture is an HTML page rendered by headless Chrome into
<module>/static/description/icon.png or banner.png.
"""
import html
import pathlib
import subprocess
import sys
import tempfile

REPO = pathlib.Path(__file__).resolve().parent.parent
CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"

# glyphs drawn in a 100x100 box, white on the gradient of the module
GRID = (
    '<rect x="20" y="30" width="60" height="46" rx="5" fill="none" stroke="#fff" stroke-width="5"/>'
    '<path d="M20 45H80M20 60H80M40 30V76M60 30V76" stroke="#fff" stroke-width="4"/>'
)
GLYPHS = {
    "paste": (
        '<rect x="24" y="22" width="52" height="62" rx="7" fill="none" stroke="#fff" stroke-width="5"/>'
        '<rect x="37" y="15" width="26" height="13" rx="4" fill="#fff"/>'
        '<path d="M33 44H67M33 56H67M33 68H67M50 38V74" stroke="#fff" stroke-width="4" stroke-linecap="round"/>'
    ),
    "import": (
        '<path d="M18 22h30l10 10v24" fill="none" stroke="#fff" stroke-width="5" stroke-linejoin="round"/>'
        '<path d="M18 22v40h16" fill="none" stroke="#fff" stroke-width="5" stroke-linejoin="round"/>'
        '<rect x="44" y="50" width="40" height="32" rx="4" fill="none" stroke="#fff" stroke-width="5"/>'
        '<path d="M44 61H84M44 71H84M60 50V82" stroke="#fff" stroke-width="3.5"/>'
        '<path d="M26 40h14m-6-6 6 6-6 6" fill="none" stroke="#fff" stroke-width="4.5" '
        'stroke-linecap="round" stroke-linejoin="round"/>'
    ),
    "export": (
        '<rect x="16" y="24" width="52" height="52" rx="6" fill="none" stroke="#fff" stroke-width="5"/>'
        '<circle cx="31" cy="39" r="6" fill="#fff"/>'
        '<path d="M19 70l15-16 10 10 8-8 14 14" fill="none" stroke="#fff" stroke-width="5" stroke-linejoin="round"/>'
        '<path d="M64 50h22m-8-8 8 8-8 8" fill="none" stroke="#fff" stroke-width="5" '
        'stroke-linecap="round" stroke-linejoin="round"/>'
    ),
    "sheet": GRID + (
        '<path d="M62 84l4-14 22-22 10 10-22 22z" fill="#fff" stroke="#fff" stroke-width="2" '
        'stroke-linejoin="round" transform="translate(-8 -4)"/>'
    ),
    "word": (
        '<path d="M24 14h34l18 18v54H24z" fill="none" stroke="#fff" stroke-width="5" stroke-linejoin="round"/>'
        '<path d="M58 14v18h18" fill="none" stroke="#fff" stroke-width="4"/>'
        '<path d="M33 42h22M33 52h34" stroke="#fff" stroke-width="4" stroke-linecap="round"/>'
        '<ellipse cx="54" cy="70" rx="19" ry="11" fill="#fff"/>'
        '<circle cx="54" cy="70" r="6" fill="currentColor"/>'
    ),
    "sticky": (
        '<rect x="16" y="20" width="68" height="62" rx="6" fill="none" stroke="#fff" stroke-width="5"/>'
        '<rect x="16" y="20" width="68" height="16" rx="6" fill="#fff"/>'
        '<path d="M16 50H84M16 64H84" stroke="#fff" stroke-width="3.5"/>'
        '<path d="M40 36V82M62 36V82" stroke="#fff" stroke-width="3.5"/>'
        '<path d="M36 28h0M58 28h0" stroke="currentColor"/>'
    ),
    "chatter": (
        '<rect x="12" y="20" width="76" height="60" rx="6" fill="none" stroke="#fff" stroke-width="5"/>'
        '<rect x="58" y="20" width="30" height="60" rx="6" fill="#fff"/>'
        '<path d="M22 36h26M22 48h26M22 60h18" stroke="#fff" stroke-width="4" stroke-linecap="round"/>'
        '<path d="M64 36h18M64 46h12M64 56h18" stroke="currentColor" stroke-width="3.5" stroke-linecap="round"/>'
    ),
}
BADGES = {  # small marks of the Smart Import plugins, bottom right of the glyph
    "product": '<path d="M-9-4 0-9 9-4V6L0 11-9 6Z M-9-4 0 1 9-4 M0 1V11" fill="none" stroke="currentColor" '
               'stroke-width="2.6" stroke-linejoin="round"/>',
    "update": '<path d="M-7 3a8 8 0 0 0 14-4M7-3a8 8 0 0 0-14 4" fill="none" stroke="currentColor" '
              'stroke-width="2.8" stroke-linecap="round"/><path d="M7-9v6h-6M-7 9V3h6" fill="none" '
              'stroke="currentColor" stroke-width="2.8" stroke-linecap="round" stroke-linejoin="round"/>',
    "sale": '<path d="M-10-7h4l3 12h12l3-9H-4" fill="none" stroke="currentColor" stroke-width="2.6" '
            'stroke-linejoin="round" stroke-linecap="round"/><circle cx="-1" cy="9" r="2" fill="currentColor"/>'
            '<circle cx="8" cy="9" r="2" fill="currentColor"/>',
    "purchase": '<path d="M-11-6h12v12h-12zM1-2h6l4 4v4H1z" fill="none" stroke="currentColor" stroke-width="2.6" '
                'stroke-linejoin="round"/><circle cx="-6" cy="8" r="2.4" fill="currentColor"/>'
                '<circle cx="6" cy="8" r="2.4" fill="currentColor"/>',
}

MODULES = {
    "cux_excel_paste": {"glyph": "paste", "colors": ("#22C55E", "#0F766E")},
    "cux_smart_import": {"glyph": "import", "colors": ("#38BDF8", "#1D4ED8")},
    "cux_smart_import_product": {"glyph": "import", "badge": "product", "colors": ("#38BDF8", "#1D4ED8")},
    "cux_smart_import_product_update": {"glyph": "import", "badge": "update", "colors": ("#38BDF8", "#1D4ED8")},
    "cux_smart_import_sale": {"glyph": "import", "badge": "sale", "colors": ("#38BDF8", "#1D4ED8")},
    "cux_smart_import_purchase": {"glyph": "import", "badge": "purchase", "colors": ("#38BDF8", "#1D4ED8")},
    "cux_export_images": {"glyph": "export", "colors": ("#C084FC", "#6D28D9")},
    "cux_spreadsheet": {"glyph": "sheet", "colors": ("#4ADE80", "#15803D")},
    "cux_doc_preview": {"glyph": "word", "colors": ("#60A5FA", "#1E3A8A")},
    "cux_web_list_ux": {"glyph": "sticky", "colors": ("#FBBF24", "#C2410C")},
    "web_chatter_panel": {"glyph": "chatter", "colors": ("#C0739E", "#6B3F66")},
}


def glyph_svg(spec, size):
    dark = spec["colors"][1]
    badge = ""
    if spec.get("badge"):
        badge = (
            f'<g transform="translate(78 78)"><circle r="17" fill="#fff"/>'
            f'<g style="color:{dark}">{BADGES[spec["badge"]]}</g></g>'
        )
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100" width="{size}" height="{size}" '
        f'style="color:{dark}">{GLYPHS[spec["glyph"]]}{badge}</svg>'
    )


def icon_html(spec):
    light, dark = spec["colors"]
    return f"""<!doctype html><html><body style="margin:0;background:transparent">
<div style="width:200px;height:200px;border-radius:44px;background:linear-gradient(135deg,{light},{dark});
display:flex;align-items:center;justify-content:center;box-shadow:inset 0 -6px 0 rgba(0,0,0,.12)">
{glyph_svg(spec, 136)}</div></body></html>"""


def banner_html(module, spec, page):
    light, dark = spec["colors"]
    shot = REPO / module / "static/description/assets/screenshots" / page["banner_shot"]
    bullets = "".join(
        f'<div style="display:flex;gap:12px;align-items:flex-start;margin:0 0 12px">'
        f'<span style="flex:none;width:26px;height:26px;border-radius:50%;background:{dark};color:#fff;'
        f'font:700 15px/26px Segoe UI,Arial;text-align:center">&#10003;</span>'
        f'<span style="font:500 19px/1.35 Segoe UI,Arial;color:#1F2937">{html.escape(b)}</span></div>'
        for b in page["banner_points"]
    )
    return f"""<!doctype html><html><body style="margin:0">
<div style="position:relative;width:1120px;height:560px;overflow:hidden;background:#F8FAFC;font-family:Segoe UI,Arial">
  <div style="position:absolute;right:-160px;top:-160px;width:760px;height:760px;border-radius:50%;
       background:linear-gradient(135deg,{light},{dark});opacity:.95"></div>
  <div style="position:absolute;left:56px;top:54px;width:470px">
    <div style="display:flex;align-items:center;gap:16px;margin-bottom:22px">
      <div style="width:76px;height:76px;border-radius:18px;background:linear-gradient(135deg,{light},{dark});
           display:flex;align-items:center;justify-content:center">{glyph_svg(spec, 54)}</div>
      <div style="font:700 13px Segoe UI,Arial;letter-spacing:1.5px;color:{dark}">ODOO 20<br>
        <span style="color:#6B7280">COMMUNITY &amp; ENTERPRISE</span></div>
    </div>
    <div style="font:800 44px/1.12 Segoe UI,Arial;color:#111827;margin-bottom:14px">{html.escape(page["title"])}</div>
    <div style="font:400 21px/1.4 Segoe UI,Arial;color:#4B5563;margin-bottom:26px">{html.escape(page["banner_tagline"])}</div>
    {bullets}
  </div>
  <div style="position:absolute;left:560px;top:64px;width:600px;height:432px;border-radius:14px;overflow:hidden;
       background:#fff;box-shadow:0 24px 60px rgba(15,23,42,.35)">
    <div style="height:28px;background:#E5E7EB;display:flex;align-items:center;gap:7px;padding-left:14px">
      <span style="width:11px;height:11px;border-radius:50%;background:#F87171"></span>
      <span style="width:11px;height:11px;border-radius:50%;background:#FBBF24"></span>
      <span style="width:11px;height:11px;border-radius:50%;background:#34D399"></span></div>
    <img src="{shot.as_uri()}" style="display:block;width:100%;height:404px;object-fit:cover;
         object-position:{page.get("banner_position", "left top")}">
  </div>
</div></body></html>"""


def render(markup, out, width, height):
    with tempfile.NamedTemporaryFile("w", suffix=".html", delete=False, encoding="utf-8") as f:
        f.write(markup)
        src = pathlib.Path(f.name)
    try:
        subprocess.run(
            [CHROME, "--headless=new", "--hide-scrollbars", "--force-device-scale-factor=1",
             "--default-background-color=00000000", "--allow-file-access-from-files",
             f"--window-size={width},{height}", f"--screenshot={out}", src.as_uri()],
            check=True, capture_output=True, timeout=60,
        )
    finally:
        src.unlink()
    print("wrote", out)


def main():
    what = sys.argv[1] if len(sys.argv) > 1 else "icons"
    modules = sys.argv[2:] or list(MODULES)
    for module in modules:
        spec = MODULES[module]
        target = REPO / module / "static/description"
        target.mkdir(parents=True, exist_ok=True)
        if what == "icons":
            render(icon_html(spec), target / "icon.png", 200, 200)
        else:
            sys.path.insert(0, str(REPO / "store_pages"))
            from pages import PAGES  # noqa: PLC0415

            if module in PAGES:
                render(banner_html(module, spec, PAGES[module]), target / "banner.png", 1120, 560)


if __name__ == "__main__":
    main()
