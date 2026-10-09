"""Builds the Pelorus guides: adds heading ids and a table of contents, then renders with WeasyPrint."""
import re
import sys
from pathlib import Path

from weasyprint import HTML

HERE = Path(__file__).parent
LOGO = ('<svg width="20" height="22" viewBox="0 0 20 22"><path d="M10 0 L20 22 L10 16 L0 22 Z" fill="#ef7d1a"/></svg>')


def slug(text: str, n: int) -> str:
    return f"s{n}"


def build(src: str, out: str) -> None:
    html = (HERE / src).read_text(encoding="utf-8").replace("{{LOGO}}", LOGO)
    toc, n, chap = [], 0, 0

    def head(m: re.Match) -> str:
        nonlocal n, chap
        tag, attrs, body = m.group(1), m.group(2), m.group(3)
        n += 1
        ident = f"s{n}"
        text = re.sub(r"<[^>]+>", "", body)
        if tag == "h1":
            chap += 1
            toc.append(f'<li><a href="#{ident}">{chap}. {text}</a></li>')
            body = f'<span class="num">{chap}</span> {body}'
        else:
            toc.append(f'<li class="sub"><a href="#{ident}">{text}</a></li>')
        return f'<{tag} id="{ident}"{attrs}>{body}</{tag}>'

    html = re.sub(r'<(h1(?= class="chapter")|h2)((?: class="chapter")?)>(.*?)</\1>', head, html, flags=re.S)
    html = html.replace("<!--TOC-->", "<ol>" + "\n".join(toc) + "</ol>")
    HTML(string=html, base_url=str(HERE)).write_pdf(str(out), dpi=170, optimize_images=True)
    print("wrote", out)


if __name__ == "__main__":
    outdir = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE
    build("kurulum.html", outdir / "Pelorus-Kurulum-Kilavuzu.pdf")
    build("operator.html", outdir / "Pelorus-Operator-Kullanim-Kilavuzu.pdf")
    build("install-en.html", outdir / "Pelorus-Installation-Guide.pdf")
    build("operator-en.html", outdir / "Pelorus-Operator-Guide.pdf")
