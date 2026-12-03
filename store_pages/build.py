"""Writes static/description/index.html of every module listed in pages.py.

    python store_pages/build.py [module ...]

The Apps Store accepts no script and no external link (except YouTube): the
pages use inline styles only, and pictures from static/description.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from art import MODULES  # noqa: E402
from pages import PAGES, SUPPORT  # noqa: E402

REPO = pathlib.Path(__file__).resolve().parent.parent
FONT = "font-family:'Inter','Segoe UI',Roboto,Helvetica,Arial,sans-serif;"


def badges(accent):
    pill = "color:#fff;font-size:13px;font-weight:600;padding:5px 18px;margin:3px;border-radius:50px;"
    return f"""
    <div style="display:flex;justify-content:space-between;flex-wrap:wrap;align-items:center;border-bottom:1px solid #E5E7EB;padding:14px 0;">
        <div style="display:flex;flex-wrap:wrap;">
            <span style="background:#017E84;{pill}">Community</span>
            <span style="background:#875A7B;{pill}">Enterprise</span>
            <span style="background:#374151;{pill}">Odoo.sh / On-Premise</span>
        </div>
        <div style="display:flex;flex-wrap:wrap;">
            <span style="background:{accent};{pill}">Odoo 20</span>
        </div>
    </div>"""


def hero(p, light, accent):
    stats = "".join(f"""
            <div style="background:#F9FAFB;border:1px solid #E5E7EB;border-radius:14px;padding:16px 22px;margin:6px;min-width:190px;">
                <div style="font-size:28px;font-weight:800;color:{accent};">{value}</div>
                <div style="font-size:14px;color:#6B7280;">{label}</div>
            </div>""" for value, label in p["stats"])
    return f"""
    <div style="text-align:center;padding:56px 0 24px;">
        <img src="icon.png" style="width:88px;height:88px;margin-bottom:18px;"/>
        <div><span style="display:inline-block;background:{light}22;color:{accent};font-weight:700;font-size:13px;letter-spacing:1px;padding:6px 16px;border-radius:50px;margin-bottom:18px;">{p["kicker"]}</span></div>
        <h1 style="font-size:44px;font-weight:800;line-height:1.2;color:#111827;margin:0 0 18px;">{p["title"]}</h1>
        <h2 style="font-size:24px;font-weight:600;line-height:1.45;color:#374151;margin:0 auto 18px;max-width:880px;">{p["subtitle"]}</h2>
        <p style="font-size:17px;line-height:1.7;color:#6B7280;max-width:820px;margin:0 auto 30px;">{p["intro"]}</p>
        <div style="display:flex;flex-wrap:wrap;justify-content:center;margin-bottom:12px;">{stats}
        </div>
    </div>"""


def pain(p):
    if "without" not in p:
        return ""
    def lines(items, mark):
        return "<br/>\n".join(f"                    {mark} {item}" for item in items)
    return f"""
    <div style="padding:36px 0;">
        <h2 style="text-align:center;font-size:32px;font-weight:800;color:#111827;margin:0 0 10px;">{p["pain_title"]}</h2>
        <p style="text-align:center;font-size:17px;color:#6B7280;max-width:760px;margin:0 auto 32px;">{p["pain_intro"]}</p>
        <div style="display:flex;flex-wrap:wrap;margin:0 -8px;">
            <div style="flex:1 1 320px;margin:8px;background:#FEF2F2;border-radius:14px;padding:24px;">
                <div style="font-weight:700;color:#B91C1C;font-size:15px;margin-bottom:12px;">WITHOUT this module</div>
                <div style="font-size:15px;line-height:2;color:#374151;">
{lines(p["without"], "&#10007;")}
                </div>
            </div>
            <div style="flex:1 1 320px;margin:8px;background:#ECFDF5;border-radius:14px;padding:24px;">
                <div style="font-weight:700;color:#047857;font-size:15px;margin-bottom:12px;">WITH {p["title"]}</div>
                <div style="font-size:15px;line-height:2;color:#374151;">
{lines(p["with"], "&#10003;")}
                </div>
            </div>
        </div>
    </div>"""


def features(p):
    cards = "".join(f"""
            <div style="flex:1 1 250px;margin:8px;border:1px solid #E5E7EB;border-radius:14px;padding:20px;">
                <div style="font-size:26px;">{icon}</div><div style="font-weight:700;font-size:17px;margin:6px 0;color:#111827;">{title}</div>
                <div style="font-size:14px;color:#6B7280;line-height:1.6;">{text}</div></div>""" for icon, title, text in p["features"])
    return f"""
    <div style="padding:30px 0 40px;">
        <h2 style="text-align:center;font-size:32px;font-weight:800;color:#111827;margin:0 0 32px;">{p["features_title"]}</h2>
        <div style="display:flex;flex-wrap:wrap;margin:0 -8px;">{cards}
        </div>
    </div>"""


def screens(p, accent):
    out = [f"""
    <div style="text-align:center;padding:30px 0 10px;">
        <h2 style="font-size:34px;font-weight:800;color:#111827;margin:0 0 10px;">See it in action</h2>
        <p style="font-size:17px;color:#6B7280;max-width:780px;margin:0 auto;">{p["screens_intro"]}</p>
    </div>"""]
    for i, s in enumerate(p["screens"], 1):
        imgs = "".join(
            f'\n        <img src="assets/screenshots/{img}" style="width:100%;border-radius:10px;border:1px solid #E5E7EB;{"margin-top:14px;" if n else ""}"/>'
            for n, img in enumerate(s["images"])
        )
        out.append(f"""
    <div style="padding:36px 0;border-bottom:1px solid #F3F4F6;">
        <div style="font-size:13px;font-weight:700;color:{accent};letter-spacing:1px;">{i:02d} &middot; {s["kicker"]}</div>
        <h3 style="font-size:26px;font-weight:800;color:#111827;margin:6px 0 10px;">{s["title"]}</h3>
        <p style="font-size:16px;line-height:1.7;color:#4B5563;margin:0 0 18px;">{s["text"]}</p>{imgs}
    </div>""")
    return "".join(out)


def steps(p, light, accent):
    colors = [accent, "#875A7B", accent]
    cards = "".join(f"""
            <div style="flex:1 1 280px;margin:8px;text-align:center;padding:22px;border:1px solid #E5E7EB;border-radius:14px;">
                <div style="width:46px;height:46px;line-height:46px;border-radius:50%;background:{colors[i % 3]};color:#fff;font-weight:800;font-size:20px;margin:0 auto 12px;">{i + 1}</div>
                <div style="font-weight:700;font-size:17px;color:#111827;">{title}</div>
                <div style="font-size:14px;color:#6B7280;margin-top:6px;">{text}</div></div>""" for i, (title, text) in enumerate(p["steps"]))
    return f"""
    <div style="padding:40px 0;">
        <h2 style="text-align:center;font-size:32px;font-weight:800;color:#111827;margin:0 0 28px;">{p["steps_title"]}</h2>
        <div style="display:flex;flex-wrap:wrap;margin:0 -8px;">{cards}
        </div>
    </div>"""


def tech(p):
    half = (len(p["tech"]) + 1) // 2
    cols = "".join(
        '\n                <div style="flex:1 1 400px;padding-right:16px;">'
        + "".join(f"\n                    &#8226; {item}<br/>" for item in part)
        + "\n                </div>"
        for part in (p["tech"][:half], p["tech"][half:])
    )
    return f"""
    <div style="padding:20px 0 40px;">
        <div style="background:#F9FAFB;border-radius:16px;padding:28px;">
            <h3 style="font-size:22px;font-weight:800;color:#111827;margin:0 0 14px;">{p.get("tech_title", "Built properly for Odoo 20")}</h3>
            <div style="display:flex;flex-wrap:wrap;font-size:15px;line-height:1.9;color:#374151;">{cols}
            </div>
        </div>
    </div>"""


def related(p, accent):
    if not p.get("related"):
        return ""
    cards = "".join(f"""
            <div style="flex:1 1 300px;margin:8px;border:1px solid #E5E7EB;border-radius:14px;padding:18px 20px;">
                <div style="font-weight:700;font-size:16px;color:{accent};">{name}</div>
                <div style="font-size:14px;color:#6B7280;line-height:1.6;margin-top:4px;">{text}</div></div>""" for name, text in p["related"])
    return f"""
    <div style="padding:10px 0 40px;">
        <h2 style="text-align:center;font-size:28px;font-weight:800;color:#111827;margin:0 0 24px;">Works well with</h2>
        <div style="display:flex;flex-wrap:wrap;margin:0 -8px;">{cards}
        </div>
    </div>"""


def faq(p):
    items = "".join(f"""
        <div style="border:1px solid #E5E7EB;border-radius:12px;padding:18px 20px;margin-bottom:12px;">
            <div style="font-weight:700;font-size:16px;color:#111827;">{q}</div>
            <div style="font-size:15px;color:#4B5563;line-height:1.7;margin-top:6px;">{a}</div></div>""" for q, a in p["faq"])
    return f"""
    <div style="padding:30px 0 20px;max-width:900px;margin:0 auto;">
        <h2 style="text-align:center;font-size:32px;font-weight:800;color:#111827;margin:0 0 26px;">FAQ</h2>{items}
    </div>"""


def contact(accent):
    return f"""
    <div style="text-align:center;padding:40px 20px;margin:20px 0 40px;background:{accent};border-radius:18px;color:#fff;">
        <h2 style="font-size:28px;font-weight:800;margin:0 0 10px;color:#fff;">Need help or an adaptation?</h2>
        <p style="font-size:17px;margin:0 0 14px;color:#fff;">Free support for installation and configuration questions.</p>
        <p style="font-size:18px;font-weight:700;margin:0;color:#fff;">&#9993; <a href="mailto:{SUPPORT}" style="color:#fff;">{SUPPORT}</a></p>
    </div>"""


def page(module, p):
    light, accent = MODULES[module]["colors"]
    body = "".join([
        badges(accent), hero(p, light, accent), pain(p), features(p), screens(p, accent),
        steps(p, light, accent), tech(p), related(p, accent), faq(p), contact(accent),
    ])
    return f"""<section style="{FONT}color:#1F2937;background:#FFFFFF;">
<div class="container" style="max-width:1140px;margin:0 auto;padding:0 16px;">
{body}

</div>
</section>
"""


def main():
    for module in sys.argv[1:] or list(PAGES):
        out = REPO / module / "static/description/index.html"
        out.write_text(page(module, PAGES[module]), encoding="utf-8")
        print("wrote", out)


if __name__ == "__main__":
    main()
