#!/usr/bin/env python3
"""Fusionne les joueurs Inazuma Eleven (images + données) avec leurs noms français.

Le lien entre les sources est le nom japonais :
  players.json (ID, image, stats)  <-ID/image->  Zukan japonais  <-kanji->  forum français

Aucune dépendance à installer. Lancement : python3 fusion_joueurs.py
Résultats : joueurs-fr.js (lu par index.html) et rapport.txt
"""
import json
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.request
from collections import Counter, defaultdict
from html.parser import HTMLParser
from pathlib import Path

URL_JOUEURS = "https://raw.githubusercontent.com/Zpidero/InazumaElevenVR_API/main/data/players.json"
URL_ZUKAN = "https://zukan.inazuma.jp/chara_list/?page={}"
URL_FORUM_IE3 = "https://inazumaeleven-forum.1fr1.net/t10521-index-des-noms"
URL_FORUM_GO = "https://inazumaeleven-forum.1fr1.net/t10606-base-de-donnees-des-joueurs-989-1000"

CACHE = Path("cache")   # une page déjà téléchargée n'est jamais redemandée
PAUSE = 1.0             # secondes entre deux pages, pour ne pas surcharger les sites

LIGNES = {"GK": "GB", "DF": "DEF", "MF": "MIL", "FW": "ATT"}
ELEMENTS = {"Fire": "Feu", "Wind": "Air", "Forest": "Bois", "Mountain": "Terre"}

# Joueurs connus : servent à vérifier que images et noms sont bien alignés.
TEMOINS = {1: "円堂守", 2: "豪炎寺修也", 5: "壁山塀吾郎", 6: "風丸一郎太", 7: "染岡竜吾", 8: "栗松鉄平"}

JAPONAIS = re.compile(r"[\u3040-\u30ff\u3400-\u9fff]")


# ---------- outils ----------

def telecharger(url, nom):
    fichier = CACHE / nom
    if fichier.exists():
        return fichier.read_text(encoding="utf-8")
    requete = urllib.request.Request(url, headers={"User-Agent": "onze-astral-fusion/1.0"})
    for essai in range(3):
        try:
            with urllib.request.urlopen(requete, timeout=60) as reponse:
                jeu = reponse.headers.get_content_charset() or "utf-8"
                texte = reponse.read().decode(jeu, errors="replace")
            break
        except (urllib.error.URLError, TimeoutError) as erreur:
            code = getattr(erreur, "code", None)
            if essai == 2 or code in (401, 403, 404):
                sys.exit(f"Téléchargement impossible : {url}\n  {erreur}\n"
                         f"Tu peux enregistrer la page à la main dans {fichier} puis relancer.")
            time.sleep(5 * (essai + 1))
    CACHE.mkdir(exist_ok=True)
    fichier.write_text(texte, encoding="utf-8")
    time.sleep(PAUSE)
    return texte


def cle(texte):
    """Forme comparable d'un nom japonais : sans espaces ni variantes de largeur."""
    return re.sub(r"[\s・·]", "", unicodedata.normalize("NFKC", texte))


def propre(nom, anglais=""):
    """Corrige la casse des noms du forum (« Mark evans » -> « Mark Evans »)."""
    nom = " ".join(nom.split())
    if nom.casefold() == anglais.casefold():
        return anglais
    particules = {"de", "di", "da", "du", "des", "del", "la", "le", "von", "van", "el", "et"}
    return " ".join(m if m in particules else m[:1].upper() + m[1:] for m in nom.split(" "))


class Flux(HTMLParser):
    """Aplatit une page en une suite de textes, d'images et de lignes/cellules."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.elements = []
        self.muet = 0
        self.rt = 0

    def handle_starttag(self, balise, attributs):
        if balise in ("script", "style"):
            self.muet += 1
        elif balise in ("rt", "rp"):
            self.rt += 1
        elif balise in ("br", "tr", "td", "th", "p", "div", "li"):
            self.elements.append((balise, ""))
        for _, valeur in attributs:
            for image in re.findall(r"[\w-]+\.(?:png|jpe?g|webp)", valeur or ""):
                self.elements.append(("img", image))

    def handle_endtag(self, balise):
        if balise in ("script", "style"):
            self.muet = max(0, self.muet - 1)
        elif balise in ("rt", "rp"):
            self.rt = max(0, self.rt - 1)
        elif balise in ("tr", "p", "div", "li"):
            self.elements.append(("/" + balise, ""))

    def handle_data(self, texte):
        if not self.muet and texte.strip():
            self.elements.append(("rt" if self.rt else "txt", texte))


def aplatir(html):
    flux = Flux()
    flux.feed(html)
    flux.close()
    return flux.elements


# ---------- forum : nom japonais -> nom français ----------

def lire_forum_ie3(html):
    """Lignes « N° NomJap NomFR Furigana Surnom… » séparées par des <br>."""
    lignes, courante = [], ""
    for genre, valeur in aplatir(html):
        if genre in ("txt", "rt"):
            courante += re.sub(r"[\t\r\n\u00a0 ]+", " ", valeur)
        elif genre != "img":
            lignes.append(courante)
            courante = ""
    lignes.append(courante)
    for ligne in lignes:
        # Les espaces internes aux noms japonais sont pleine largeur (U+3000), pas ASCII.
        trouve = re.match(r"^ *\d+ +([^ ]+) +(.+?) +(?=[\u3040-\u30ff])", ligne)
        if trouve and JAPONAIS.search(trouve[1]) and not JAPONAIS.search(trouve[2]):
            yield cle(trouve[1]), trouve[2]


def lire_forum_go(html):
    """Tableaux : N° | Nom Jap | Furigana | Surnom Jap | Nom FR | Surnom FR | …"""
    cellules = None
    for genre, valeur in aplatir(html) + [("tr", "")]:
        if genre in ("tr", "/tr"):
            if cellules and len(cellules) >= 5:
                numero, jap, _, _, francais = (" ".join(c.split()) for c in cellules[:5])
                if numero.isdigit() and JAPONAIS.search(jap) and francais and not JAPONAIS.search(francais):
                    yield cle(jap), francais
            cellules = []
        elif genre in ("td", "th") and cellules is not None:
            cellules.append("")
        elif genre in ("txt", "rt") and cellules:
            cellules[-1] += valeur


def dictionnaire(paires):
    votes = defaultdict(Counter)
    for jap, francais in paires:
        votes[jap][propre(francais)] += 1
    noms = {jap: compte.most_common(1)[0][0] for jap, compte in votes.items()}
    ambigus = {jap: list(compte) for jap, compte in votes.items() if len(compte) > 1}
    return noms, ambigus


# ---------- Zukan : ID -> noms japonais possibles ----------

def candidats(bloc):
    """Toutes les suites de 1 à 4 textes voisins : le nom est l'une d'elles."""
    resultat = []
    for genres in (("txt",), ("txt", "rt")):
        textes = [m for g, v in bloc if g in genres for m in v.split()][:16]
        for debut in range(len(textes)):
            for taille in range(4, 0, -1):
                if debut + taille <= len(textes):
                    resultat.append(cle("".join(textes[debut:debut + taille])))
    return resultat


def lire_zukan(pages, id_par_image):
    apres, avant = {}, {}
    for html in pages:
        dernier, tampon = None, []
        for element in aplatir(html):
            ident = id_par_image.get(element[1]) if element[0] == "img" else None
            if ident is None:
                if element[0] in ("txt", "rt"):
                    tampon.append(element)
            elif ident != dernier:
                if dernier is not None:
                    apres.setdefault(dernier, candidats(tampon))
                avant.setdefault(ident, candidats(tampon[-16:]))
                dernier, tampon = ident, []
        if dernier is not None:
            apres.setdefault(dernier, candidats(tampon))

    def score(table):
        return sum(cle(nom) in table.get(ident, []) for ident, nom in TEMOINS.items())

    meilleur = max((apres, avant), key=score)
    if score(meilleur) < len(TEMOINS) - 1:
        sys.exit(f"Le Zukan a changé de présentation : seulement {score(meilleur)}/{len(TEMOINS)} joueurs "
                 "témoins reconnus. Arrêt pour ne pas mélanger les noms et les images.")
    return meilleur


# ---------- fusion ----------

def technique(joueur):
    """Dernière technique apprise (nom anglais, la source n'a pas les noms français)."""
    noms = [t.get("Name") for t in joueur.get("Techniques") or [] if isinstance(t, dict) and t.get("Name")]
    return noms[-1] if noms else ""


def fusionner(joueurs, zukan, ie3, go):
    sortie, manquants = [], []
    for joueur in joueurs:
        if joueur.get("Role", "Player") != "Player":
            continue  # entraîneurs, managers…
        anglais = joueur["Name"]
        noms_jap = zukan.get(joueur["ID"], [])
        est_go = "GO" in joueur["Game"]
        ordre = [("forum-go", go), ("forum-ie3", ie3)]
        if not est_go:
            ordre.reverse()
        nom, source = anglais, "anglais"
        for etiquette, table in ordre:
            trouve = next((table[j] for j in noms_jap if j in table), None)
            if trouve:
                nom, source = propre(trouve, anglais), etiquette
                break
        if source == "anglais":
            manquants.append(joueur)
        sortie.append({
            "id": joueur["ID"],
            "n": nom,
            "p": LIGNES.get(joueur["Position"], joueur["Position"]),
            "element": ELEMENTS.get(joueur["Element"], joueur["Element"]),
            "image": joueur["Image"],
            "equipe": joueur["Team"],
            "jeu": joueur["Game"],
            "total": joueur.get("Total"),
            "nom_anglais": anglais,
            "source_nom": source,
            "technique": technique(joueur),
        })
    return sortie, manquants


def main():
    joueurs = json.loads(telecharger(URL_JOUEURS, "players.json"))
    id_par_image = {j["Image"].split("?")[0].rsplit("/", 1)[-1]: j["ID"] for j in joueurs if j.get("Image")}
    nb_pages = -(-len(joueurs) // 50)
    pages = []
    for numero in range(1, nb_pages + 1):
        print(f"\rZukan : page {numero}/{nb_pages}", end="", flush=True)
        pages.append(telecharger(URL_ZUKAN.format(numero), f"zukan-{numero}.html"))
    print()

    zukan = lire_zukan(pages, id_par_image)
    ie3, ambigus_ie3 = dictionnaire(lire_forum_ie3(telecharger(URL_FORUM_IE3, "forum-ie3.html")))
    go, ambigus_go = dictionnaire(lire_forum_go(telecharger(URL_FORUM_GO, "forum-go.html")))
    if len(ie3) < 500 or len(go) < 300:
        sys.exit(f"Trop peu de noms lus sur le forum (IE3 : {len(ie3)}, GO : {len(go)}). Rien n'a été écrit.")

    sortie, manquants = fusionner(joueurs, zukan, ie3, go)
    Path("joueurs-fr.js").write_text(
        "window.JOUEURS_FR=[\n" + ",\n".join(json.dumps(j, ensure_ascii=False, separators=(",", ":")) for j in sortie)
        + "\n];\n", encoding="utf-8")

    compte = Counter(j["source_nom"] for j in sortie)
    rapport = [f"Joueurs : {len(sortie)}",
               f"Joueurs retrouvés dans le Zukan japonais : {len(zukan)}",
               f"Noms venant du forum IE3 : {compte['forum-ie3']}",
               f"Noms venant du forum GO : {compte['forum-go']}",
               f"Noms laissés en anglais : {compte['anglais']}"]
    print("\n".join(rapport))
    rapport += ["", "== Plusieurs noms français pour un même nom japonais (le plus fréquent est gardé) =="]
    rapport += [f"{jap} : {' / '.join(noms)}" for jap, noms in {**ambigus_ie3, **ambigus_go}.items()]
    rapport += ["", "== Noms laissés en anglais =="]
    rapport += [f"{j['ID']} {j['Name']} ({j['Game']})" for j in manquants]
    Path("rapport.txt").write_text("\n".join(rapport) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
