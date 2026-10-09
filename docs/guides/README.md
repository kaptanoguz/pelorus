# Pelorus guides

| Guide | Türkçe | English |
|---|---|---|
| Installation (ship server, first start, NMEA, licence, office sync, updates) | [Pelorus-Kurulum-Kilavuzu.pdf](Pelorus-Kurulum-Kilavuzu.pdf) | [Pelorus-Installation-Guide.pdf](Pelorus-Installation-Guide.pdf) |
| Operator (sign-in, entries, rule engine, signing, countersignature, checklists, orders, tanks, reports, settings) | [Pelorus-Operator-Kullanim-Kilavuzu.pdf](Pelorus-Operator-Kullanim-Kilavuzu.pdf) | [Pelorus-Operator-Guide.pdf](Pelorus-Operator-Guide.pdf) |

The screenshots in `img/` come from a test installation with a sample ship (MV Aegean Star, IMO 9876543);
names, positions and values are examples.

Rebuild after editing the HTML sources (`kurulum.html`, `operator.html`, `install-en.html`, `operator-en.html`):

```
pip install weasyprint
python build.py          # writes the four PDFs next to it
```

`style.css` uses the Noto Sans and Noto Sans Mono fonts from `/usr/share/fonts/truetype/noto/`.
