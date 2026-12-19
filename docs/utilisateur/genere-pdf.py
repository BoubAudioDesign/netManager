"""Assemble le guide utilisateur (docs/utilisateur/*.md) en un seul PDF.

Usage (depuis la racine du dépôt) :
    python docs/utilisateur/genere-pdf.py

Prérequis :
    - le paquet Python « markdown » (pip install markdown) ;
    - Microsoft Edge ou Google Chrome (mode sans interface, impression PDF).

Le PDF est écrit à côté des sources : netmanager-guide-utilisateur.pdf.
"""

import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import markdown

DOSSIER = Path(__file__).resolve().parent
SORTIE = DOSSIER / "netmanager-guide-utilisateur.pdf"
MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre",
        "décembre"]


def version_du_guide() -> str:
    """Version lue dans VERSION (0.2.MMDD[n]) et sa date : « 0.2.12191 (19 décembre 2026) »."""
    version = (DOSSIER.parent.parent / "VERSION").read_text(encoding="utf-8").strip()
    m = re.fullmatch(r"\d+\.\d+\.(\d{2})(\d{2})\d*", version)
    if not m:
        return version
    from datetime import date
    return f"{version} ({int(m.group(2))} {MOIS[int(m.group(1)) - 1]} {date.today().year})"

PAGES = [
    "00-introduction.md",
    "01-premiers-pas.md",
    "02-tableau-de-bord.md",
    "03-equipements.md",
    "04-ports-et-poe.md",
    "05-topologie.md",
    "06-clients.md",
    "07-vlan.md",
    "08-wifi.md",
    "09-authentification-reseau.md",
    "10-pare-feu.md",
    "11-routeur.md",
    "12-journal-et-suivi.md",
    "13-parametres.md",
    "14-questions-frequentes.md",
    "15-glossaire.md",
    "16-trafic.md",
]

NAVIGATEURS = [
    Path("C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe"),
    Path("C:/Program Files/Microsoft/Edge/Application/msedge.exe"),
    Path("C:/Program Files/Google/Chrome/Application/chrome.exe"),
    Path("C:/Program Files (x86)/Google/Chrome/Application/chrome.exe"),
]

CSS = """
@page { size: A4; margin: 18mm 16mm 18mm 16mm; }
body { font-family: "Segoe UI", Arial, sans-serif; font-size: 10.5pt; line-height: 1.45; color: #1e293b; }
h1 { font-size: 20pt; color: #0f3d5e; border-bottom: 2px solid #0f3d5e; padding-bottom: 4px; page-break-before: always; }
h1.titre-principal { page-break-before: avoid; border: none; font-size: 28pt; margin-top: 90px; }
h2 { font-size: 14pt; color: #0f3d5e; margin-top: 18px; page-break-after: avoid; }
h3 { font-size: 11.5pt; margin-top: 14px; page-break-after: avoid; }
table { border-collapse: collapse; width: 100%; margin: 8px 0; font-size: 9.5pt; page-break-inside: avoid; }
th, td { border: 1px solid #cbd5e1; padding: 4px 6px; text-align: left; vertical-align: top; }
th { background: #e2e8f0; }
code { font-family: Consolas, monospace; font-size: 9pt; background: #f1f5f9; padding: 0 3px; }
blockquote { border-left: 4px solid #f59e0b; background: #fffbeb; margin: 10px 0; padding: 6px 10px; }
img { max-width: 100%; border: 1px solid #cbd5e1; margin: 8px 0; page-break-inside: avoid; }
p em { color: #475569; }
ul, ol { padding-left: 22px; }
.sommaire li { margin: 3px 0; }
.couverture p { font-size: 12pt; color: #475569; }
"""

CHAPITRE = re.compile(r"^(\d\d)-.+\.md$")


def nom_chapitre(fichier):
    m = CHAPITRE.match(fichier)
    return f"chapitre-{m.group(1)}" if m else None


def convertir_liens(html):
    """Liens internes du PDF : chapitres -> ancres, autres liens relatifs -> texte."""

    def remplace(m):
        cible, texte = m.group(1), m.group(2)
        if cible.startswith(("http://", "https://", "mailto:")):
            return m.group(0)
        if cible.startswith("#"):
            return f'<a href="{cible}">{texte}</a>'
        base, _, ancre = cible.partition("#")
        nom = Path(base).name
        ancre_chapitre = nom_chapitre(nom)
        if ancre_chapitre:
            return f'<a href="#{ancre_chapitre}">{texte}</a>'
        return texte

    return re.sub(r'<a href="([^"]+)">(.*?)</a>', remplace, html, flags=re.S)


def ancrer_chapitres(html, fichier):
    """Ajoute un identifiant au premier titre de chaque chapitre."""
    chapitre = nom_chapitre(fichier)
    if not chapitre:
        return html
    return re.sub(r"<h1>", f'<h1 id="{chapitre}">', html, count=1)


def adresse_image(html, dossier):
    """Rend les images absolues pour que Chrome/Edge les trouve depuis un fichier temporaire."""

    def remplace(m):
        avant, src, apres = m.group(1), m.group(2), m.group(3)
        if src.startswith(("http://", "https://", "file:")):
            return m.group(0)
        chemin = (dossier / src).resolve()
        return f'<img {avant}src="{chemin.as_uri()}"{apres}'

    return re.sub(r'<img ([^>]*?)src="([^"]+)"([^>]*)>', remplace, html)


def sommaire(entrees):
    lignes = "".join(f'<li><a href="#{e["id"]}">{e["titre"]}</a></li>' for e in entrees)
    return f'<h1 class="sommaire-titre">Sommaire</h1><ul class="sommaire">{lignes}</ul>'


def titre_de(markdown_texte):
    m = re.search(r"^# (.+)$", markdown_texte, flags=re.M)
    return m.group(1).strip() if m else "Chapitre"


def construire_html(pages):
    md = markdown.Markdown(extensions=["tables", "sane_lists"])
    corps_par_page = []
    entrees = []
    for fichier in pages:
        chemin = DOSSIER / fichier
        texte = chemin.read_text(encoding="utf-8")
        html = md.convert(texte)
        md.reset()
        html = ancrer_chapitres(html, fichier)
        html = adresse_image(html, chemin.parent)
        html = convertir_liens(html)
        corps_par_page.append(html)
        if nom_chapitre(fichier):
            entrees.append({"id": nom_chapitre(fichier), "titre": titre_de(texte)})

    couverture = (
        '<div class="couverture">'
        '<h1 class="titre-principal">netManager — Guide utilisateur</h1>'
        f'<p>Version du guide : {version_du_guide()}.</p>'
        '<p>Public : opérateurs et administrateurs du réseau.</p>'
        "</div>"
    )
    return (
        "<!DOCTYPE html><html lang=\"fr\"><head><meta charset=\"utf-8\">"
        f"<title>netManager — Guide utilisateur</title><style>{CSS}</style></head><body>"
        + couverture
        + sommaire(entrees)
        + "".join(corps_par_page)
        + "</body></html>"
    )


def trouver_navigateur():
    for chemin in NAVIGATEURS:
        if chemin.exists():
            return chemin
    sys.exit("Ni Microsoft Edge ni Google Chrome trouvé : impossible de produire le PDF.")


def imprimer(html, sortie):
    navigateur = trouver_navigateur()
    with tempfile.TemporaryDirectory() as tmp:
        fichier_html = Path(tmp) / "guide.html"
        fichier_html.write_text(html, encoding="utf-8")
        commande = [
            str(navigateur),
            "--headless=new",
            "--disable-gpu",
            "--no-pdf-header-footer",
            f"--user-data-dir={Path(tmp) / 'profil'}",
            f"--print-to-pdf={sortie}",
            fichier_html.as_uri(),
        ]
        subprocess.run(commande, check=True, timeout=180, capture_output=True)
    if not sortie.exists():
        sys.exit("Le navigateur n'a pas produit le PDF.")


def main():
    absents = [p for p in PAGES if not (DOSSIER / p).exists()]
    if absents:
        sys.exit(f"Chapitres absents : {', '.join(absents)}")
    html = construire_html(PAGES)
    imprimer(html, SORTIE)
    print(f"PDF écrit : {SORTIE}")


if __name__ == "__main__":
    main()
