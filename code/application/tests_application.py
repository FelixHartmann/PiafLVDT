"""
Tests de l'application Streamlit.

À lancer depuis ce dossier, avec l'environnement du projet :

    python tests_application.py

Même esprit que `code/lvdt/tests_outil.py` : du Python ordinaire, une ligne
par vérification, aucune bibliothèque de test à installer. Les deux suites
sont séparées parce qu'elles éprouvent deux interfaces ; le métier, lui,
n'est testé qu'une fois, dans `tests_outil.py`.

L'application est pilotée sans navigateur par `AppTest`, le harnais fourni
par Streamlit : il exécute le script, expose les widgets et simule les clics.

Les tests portent sur ce qui peut casser en silence :

- l'inspection d'un fichier doit lister les séries **sans rien charger** ;
- une série chargée ne doit porter que sa colonne ;
- les deux colonnes de cases doivent commander deux choses différentes ;
- détection et nettoyage doivent s'accorder sur les mêmes sauts ;
- nettoyer une série ne doit toucher à aucune autre ;
- chaque série doit garder le pas de temps de son fichier.
"""

import contextlib
import io
import re
import sys
from pathlib import Path

from streamlit.testing.v1 import AppTest


DOSSIER = Path(__file__).resolve().parent
RACINE = DOSSIER.parent.parent

FICHIER = RACINE / "data" / "dendro_pechers.csv"
AUTRE = RACINE / "data" / "450_O70_CH_2024_et_2025.xlsx"

# Les rangs des deux séries cochées dans le catalogue de dendro_pechers.csv :
# NLAGF1 (ligne 0) et NLT2 (ligne 4).
LIGNES = (0, 4)
SERIES = ("dendro_pechers / NLAGF1", "dendro_pechers / NLT2")


_resultats = []


def verifier(nom, condition, detail=""):

    _resultats.append((nom, bool(condition)))

    print(f"  {'OK   ' if condition else 'ÉCHEC'}  {nom}"
          + (f"  [{detail}]" if detail else ""))


@contextlib.contextmanager
def silence():
    """
    Masque les diagnostics de chargement, très verbeux.
    """

    with contextlib.redirect_stdout(io.StringIO()):
        yield


# ---------------------------------------------------------------------------
# Pilotage
# ---------------------------------------------------------------------------

def demarrer():
    """
    Lance l'application, à l'étape 1, rien de chargé.
    """

    at = AppTest.from_file(str(DOSSIER / "app.py"), default_timeout=600)

    with silence():
        at.run()

    return at


def bouton(at, fragment):
    """
    Retrouve un bouton par un fragment de son libellé.
    """

    return [b for b in at.button if fragment in b.label][0]


def inspecter(at, fichier=FICHIER):
    """
    Déroule « choisir un fichier » puis « Inspecter ».
    """

    at.multiselect[0].set_value([fichier])

    with silence():
        at.run()
        bouton(at, "Inspecter").click().run()

    return at


def charger(at, lignes=LIGNES):
    """
    Coche des lignes du catalogue et clique sur « Charger ».

    `AppTest` n'offre pas de clic sur les cases d'un `data_editor` : on écrit
    directement son état d'édition, qui est ce que le widget transmet.
    """

    at.session_state[at.data_editor[0].key] = {
        "edited_rows": {rang: {"Charger": True} for rang in lignes},
        "added_rows": [],
        "deleted_rows": [],
    }

    with silence():
        at.run()
        bouton(at, "Charger les").click().run()

    return at


def aller_a(at, etape):

    at.segmented_control[0].set_value(etape)

    with silence():
        at.run()

    return at


def session(at):

    return at.session_state["piaflvdt_session"]


def sans_erreur(at, quand):

    verifier(f"aucune erreur {quand}",
             not at.exception,
             "; ".join(e.message for e in at.exception))


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

def test_demarrage():
    """
    L'application doit démarrer sur l'étape 1, sans série et sans erreur.
    """

    print("\nDémarrage")

    at = demarrer()

    sans_erreur(at, "au démarrage")

    verifier("les huit étapes sont proposées",
             at.segmented_control and len(at.segmented_control[0].options) == 8,
             str(len(at.segmented_control[0].options)) + " étape(s)")

    verifier("on arrive sur l'étape des données",
             at.title and at.title[0].value == "Fichiers et séries",
             at.title[0].value if at.title else "aucun titre")

    verifier("aucune série n'est chargée d'emblée",
             not session(at).series)


def test_inspection_sans_chargement():
    """
    Inspecter doit lister les séries d'un fichier sans en charger aucune.

    C'est ce qui permet de proposer les capteurs de dix fichiers sans les
    ouvrir. Si l'inspection chargeait, l'économie de mémoire disparaîtrait
    sans que rien ne le signale.
    """

    print("\nInspection d'un fichier")

    at = inspecter(demarrer())

    sans_erreur(at, "à l'inspection")

    s = session(at)

    verifier("le catalogue annonce les douze séries du fichier",
             len(s.fichiers) == 1
             and len(next(iter(s.fichiers.values()))["colonnes"]) == 12,
             str([len(c["colonnes"]) for c in s.fichiers.values()]))

    verifier("rien n'est encore chargé",
             not s.series,
             f"{len(s.series)} série(s) en mémoire")

    verifier("le catalogue est affiché pour choisir",
             len(at.data_editor) == 1 and at.data_editor[0].value.shape[0] == 12,
             str(at.data_editor[0].value.shape) if at.data_editor else "aucun")


def test_chargement_selectif():
    """
    Seules les séries cochées entrent en mémoire, une colonne chacune.
    """

    print("\nChargement sélectif")

    at = charger(inspecter(demarrer()))

    sans_erreur(at, "au chargement")

    s = session(at)

    verifier("les deux séries cochées sont chargées, et elles seules",
             list(s.series) == list(SERIES),
             str(list(s.series)))

    verifier("chaque série ne porte que sa colonne",
             all(list(serie.dataset.data.columns) == [serie.colonne]
                 for serie in s.series.values()),
             str({c: list(v.dataset.data.columns) for c, v in s.series.items()}))

    verifier("elles arrivent cochées « Analysée » et « Affichée »",
             list(s.selection) == list(SERIES)
             and list(s.affichage) == list(SERIES))


def test_cases_de_la_barre_laterale():
    """
    Les deux colonnes de cases commandent deux choses différentes.

    « Analysée » décide de ce qui est calculé, « Affichée » de ce qui est
    tracé. Les confondre ferait recalculer à chaque fois qu'on masque une
    courbe — c'est tout ce que la séparation évite.
    """

    print("\nCases « Analysée » et « Affichée »")

    at = charger(inspecter(demarrer()))

    verifier("deux cases par série",
             len(at.sidebar.checkbox) == 2 * len(SERIES),
             f"{len(at.sidebar.checkbox)} case(s) pour {len(SERIES)} série(s)")

    # Décocher « Affichée » de la seconde série : elle sort du tracé, pas du
    # calcul. Les cases sont relues après chaque exécution : les objets de
    # l'exécution précédente ne commandent plus rien.
    at.sidebar.checkbox[3].set_value(False)

    with silence():
        at.run()

    s = session(at)

    verifier("décocher « Affichée » retire la série du tracé",
             list(s.affichage) == [SERIES[0]],
             str(s.affichage))

    verifier("mais la laisse dans les séries calculées",
             list(s.selection) == list(SERIES),
             str(s.selection))

    # Décocher « Analysée » de la seconde : elle sort des deux.
    at.sidebar.checkbox[2].set_value(False)

    with silence():
        at.run()

    s = session(at)

    verifier("décocher « Analysée » la retire du calcul",
             list(s.selection) == [SERIES[0]],
             str(s.selection))

    verifier("et une série non analysée n'est jamais affichée",
             SERIES[1] not in [x.cle for x in s.series_affichees()],
             str([x.cle for x in s.series_affichees()]))


def test_periode_commune():
    """
    La fenêtre de dates est commune et pré-remplie sur l'étendue chargée.
    """

    print("\nFenêtre de dates")

    at = aller_a(charger(inspecter(demarrer())), "2 · Séries et période")

    sans_erreur(at, "à l'étape 2")

    s = session(at)
    premier, dernier = s.etendue()

    # Le sélecteur ne renvoie qu'un jour : la fenêtre part du minuit du
    # premier jour et va jusqu'à la fin du dernier. Elle doit donc *couvrir*
    # l'étendue, et non l'égaler — s'arrêter au minuit du dernier jour
    # écarterait les mesures de ce jour-là.
    verifier("la fenêtre couvre d'emblée toute l'étendue",
             s.date_debut <= premier and s.date_fin >= dernier,
             f"{s.date_debut:%Y-%m-%d %H:%M} → {s.date_fin:%Y-%m-%d %H:%M} "
             f"pour des mesures du {premier:%Y-%m-%d %H:%M} "
             f"au {dernier:%Y-%m-%d %H:%M}")

    with silence():
        bouton(at, "Voir les séries").click().run()

    sans_erreur(at, "au tracé de la vue d'ensemble")

    table = at.session_state.get("resultat_e2_table")

    verifier("le tableau couvre les séries analysées",
             table is not None and len(table) == len(SERIES),
             f"{0 if table is None else len(table)} ligne(s)")

    verifier("la vue d'ensemble est tracée",
             at.session_state.get("resultat_e2_figure") is not None)


def test_accord_detection_nettoyage():
    """
    « Détecter » et « Nettoyer » doivent voir les mêmes sauts.

    C'est l'invariant du projet : la détection annonçait autrefois des sauts
    que le nettoyage laissait intacts, faute de partager ses seuils.
    """

    print("\nAccord entre détection et nettoyage")

    at = aller_a(charger(inspecter(demarrer())), "3 · Nettoyage")

    sans_erreur(at, "à l'étape 3")

    for curseur in at.slider:
        if "Seuil" in curseur.label:
            curseur.set_value(24.0)

    with silence():
        at.run()
        bouton(at, "Détecter").click().run()

    zones = at.session_state.get("resultat_e3_zones") or []

    verifier("la détection trouve des sauts au seuil 24",
             len(zones) > 0,
             f"{len(zones)} zone(s)")

    s = session(at)
    serie = s.series[s.courante]
    avant = serie.dataset.data[serie.colonne].copy()

    with silence():
        bouton(at, "Nettoyer").click().run()

    sans_erreur(at, "au nettoyage")

    serie = session(at).series[session(at).courante]

    # `_record_cleaning` range le compte des corrections réellement
    # appliquées, par colonne.
    trace = serie.dataset.cleaned_columns.get(serie.colonne, {})
    corriges = (trace.get("transient_corrections", 0)
                + trace.get("permanent_corrections", 0))

    verifier("autant de sauts corrigés qu'annoncés",
             corriges == len(zones),
             f"{len(zones)} annoncé(s), {corriges} corrigé(s)")

    verifier("la série nettoyée a bien changé",
             not serie.dataset.data[serie.colonne].equals(avant))

    verifier("elle est marquée comme nettoyée",
             serie.nettoyee())


def test_nettoyage_isole():
    """
    Nettoyer une série ne doit toucher à aucune autre.

    Chaque série porte son propre `DendroDataset`, à une seule colonne :
    c'est ce qui rend l'isolement automatique plutôt que surveillé.
    """

    print("\nIsolement du nettoyage")

    at = aller_a(charger(inspecter(demarrer())), "3 · Nettoyage")

    s = session(at)
    autre = SERIES[1]
    temoin = s.series[autre].dataset.data[s.series[autre].colonne].copy()

    for curseur in at.slider:
        if "Seuil" in curseur.label:
            curseur.set_value(24.0)

    with silence():
        at.run()
        bouton(at, "Nettoyer").click().run()

    s = session(at)

    verifier("l'autre série est rigoureusement inchangée",
             s.series[autre].dataset.data[s.series[autre].colonne]
             .equals(temoin))

    verifier("une seule série est marquée nettoyée",
             [c for c, v in s.series.items() if v.nettoyee()] == [SERIES[0]],
             str([c for c, v in s.series.items() if v.nettoyee()]))

    # Annuler doit rendre la série à son état d'origine.
    with silence():
        bouton(at, "Annuler").click().run()

    s = session(at)

    verifier("« Annuler » efface la trace du nettoyage",
             not s.series[SERIES[0]].nettoyee())


def test_pas_de_temps_par_fichier():
    """
    Deux séries de fichiers différents gardent chacune son pas de temps.

    Un pas partagé mettrait les vitesses de croissance de l'une à l'échelle
    de l'autre, d'un facteur deux ici, et sans rien signaler.
    """

    print("\nPas de temps propre à chaque fichier")

    if not AUTRE.is_file():
        verifier("second fichier disponible", False, f"{AUTRE} absent")
        return

    at = charger(inspecter(demarrer()))

    # Le second fichier s'ajoute au premier : les séries s'accumulent.
    at = inspecter(at, AUTRE)

    catalogue = at.data_editor[0].value
    rangs = [i for i, s in enumerate(catalogue["Série"]) if s == "LVDT (mm)"]

    verifier("le second fichier apparaît au catalogue",
             bool(rangs),
             str(list(catalogue["Série"])[-3:]))

    if not rangs:
        return

    at = charger(at, lignes=tuple(rangs))

    s = session(at)
    pas = {c: v.dataset.points_per_day for c, v in s.series.items()}

    verifier("chaque série garde le pas de son fichier",
             pas.get(SERIES[0]) == 96
             and pas.get("450_O70_CH_2024_et_2025 / LVDT (mm)") == 48,
             str(pas))

    verifier("les séries des deux fichiers coexistent",
             len(s.series) == len(SERIES) + 1,
             f"{len(s.series)} série(s)")


def test_couleurs_stables():
    """
    Masquer une série ne doit pas repeindre les autres.

    La couleur suit le rang de chargement, jamais la place dans la liste
    affichée : sans cela, décocher une courbe ferait changer de couleur
    toutes les suivantes, et on croirait lire une série alors qu'on en lit
    une autre.
    """

    print("\nStabilité des couleurs")

    sys.path.insert(0, str(RACINE / "code" / "lvdt"))
    import plot_plotly

    at = charger(inspecter(demarrer()))

    s = session(at)

    verifier("les rangs sont distincts",
             len({v.rang for v in s.series.values()}) == len(s.series),
             str({c: v.rang for c, v in s.series.items()}))

    avant = {c: plot_plotly.couleur(v.rang) for c, v in s.series.items()}

    # On masque la première : la seconde ne doit pas changer de teinte.
    at.sidebar.checkbox[1].set_value(False)

    with silence():
        at.run()

    s = session(at)
    apres = {c: plot_plotly.couleur(v.rang) for c, v in s.series.items()}

    verifier("les couleurs ne bougent pas quand on masque une série",
             avant == apres,
             f"{avant} puis {apres}")


def test_indicateurs_journaliers():
    """
    Le choix des variables doit commander le tableau, et le décalage horaire
    doit écarter les grandeurs de cycle en le disant.

    Les variables de cycle se calculent de minuit à minuit : les réunir avec
    des statistiques décalées donnerait une jointure bancale, avec des trous
    invisibles.
    """

    print("\nIndicateurs journaliers")

    at = aller_a(charger(inspecter(demarrer())), "4 · Indicateurs journaliers")

    at.multiselect[0].set_value(["median", "amplitude", "Dephasage"])

    with silence():
        at.run()
        bouton(at, "Calculer").click().run()

    sans_erreur(at, "au calcul des indicateurs journaliers")

    s = session(at)
    tables = [v.indicateurs for v in s.series.values()]

    verifier("chaque série analysée a son tableau",
             all(t is not None for t in tables),
             f"{sum(t is not None for t in tables)} sur {len(tables)}")

    verifier("le tableau porte exactement les variables choisies",
             all(list(t.columns) == ["median", "amplitude", "Dephasage"]
                 for t in tables),
             str(list(tables[0].columns)))

    # Avec un décalage, le déphasage doit être écarté, pas calculé de travers.
    curseur = [c for c in at.slider if "journée" in c.label][0]
    curseur.set_value(6)

    with silence():
        at.run()
        bouton(at, "Calculer").click().run()

    s = session(at)
    colonnes = list(next(iter(s.series.values())).indicateurs.columns)

    verifier("avec un décalage, le déphasage est écarté",
             colonnes == ["median", "amplitude"],
             str(colonnes))

    verifier("et l'interface le dit",
             any("minuit à minuit" in w.value for w in at.warning),
             "; ".join(w.value[:60] for w in at.warning))


def test_ecophysiologie():
    """
    GRO et TWD doivent être calculés, et respecter leurs propriétés.

    GRO est un maximum cumulé : il ne peut jamais reculer. TWD est l'écart à
    ce maximum : il ne peut pas être négatif.
    """

    print("\nIndicateurs écophysiologiques")

    at = aller_a(charger(inspecter(demarrer())), "5 · Écophysiologie")

    with silence():
        bouton(at, "Calculer").click().run()

    sans_erreur(at, "au calcul écophysiologique")

    s = session(at)
    tables = {c: v.ecophysio for c, v in s.series.items()}

    verifier("chaque série analysée a ses indicateurs",
             all(t is not None for t in tables.values()))

    verifier("GRO et TWD sont présents",
             all(list(t.columns) == ["GRO", "TWD"] for t in tables.values()),
             str(list(next(iter(tables.values())).columns)))

    verifier("GRO ne décroît jamais",
             all((t["GRO"].diff().dropna() >= -1e-9).all()
                 for t in tables.values()))

    verifier("TWD reste positif ou nul",
             all((t["TWD"].dropna() >= -1e-9).all()
                 for t in tables.values()))


def test_lissage_et_retrace():
    """
    « Retracer sans recalculer » ne doit réajuster aucun modèle.

    C'est tout l'intérêt de séparer le calcul de l'affichage : ajuster douze
    modèles prend une minute, et il serait absurde de la repayer pour
    retirer une courbe d'un graphique.
    """

    print("\nLissage GAM et retracé")

    at = aller_a(charger(inspecter(demarrer())), "6 · Lissage GAM")

    with silence():
        bouton(at, "Ajuster le modèle").click().run()

    sans_erreur(at, "à l'ajustement")

    s = session(at)

    verifier("chaque série analysée a son propre ajustement",
             all(v.ajustement is not None for v in s.series.values())
             and len({id(v.ajustement) for v in s.series.values()})
             == len(s.series),
             f"{sum(v.ajustement is not None for v in s.series.values())} "
             f"ajustement(s)")

    verifier("la normalisation est active par défaut",
             all(v.normalisee for v in s.series.values()))

    avant = {c: id(v.ajustement) for c, v in s.series.items()}

    # On masque une série, puis on retrace : les objets d'ajustement doivent
    # être rigoureusement les mêmes.
    at.sidebar.checkbox[3].set_value(False)

    with silence():
        at.run()
        bouton(at, "Retracer").click().run()

    s = session(at)

    verifier("« Retracer » ne réajuste rien",
             {c: id(v.ajustement) for c, v in s.series.items()} == avant)

    verifier("mais l'affichage s'est bien réduit",
             [x.cle for x in s.series_affichees()] == [SERIES[0]],
             str([x.cle for x in s.series_affichees()]))


def test_dates_de_croissance():
    """
    Les dates doivent être réunies dans un seul tableau, et l'artefact de
    bord doit être signalé.
    """

    print("\nDates de croissance")

    at = aller_a(charger(inspecter(demarrer())), "6 · Lissage GAM")

    with silence():
        bouton(at, "Ajuster le modèle").click().run()

    at = aller_a(at, "7 · Taux et dates")

    with silence():
        bouton(at, "Calculer les dates").click().run()

    sans_erreur(at, "au calcul des dates")

    dates = at.session_state.get("resultat_e7_dates")

    verifier("un tableau unique, une ligne par série et par année",
             dates is not None and set(dates["Série"]) == set(SERIES),
             f"{0 if dates is None else len(dates)} ligne(s)")

    verifier("les colonnes attendues sont là",
             dates is not None
             and {"Série", "Année", "Début", "Fin", "Durée (j)"}
             <= set(dates.columns),
             str(list(dates.columns)) if dates is not None else "aucun")

    s = session(at)

    verifier("chaque série porte ses dates",
             all(v.dates_croissance is not None for v in s.series.values()))

    # La fenêtre couvre toute la série : le début détecté tombe sur le
    # premier jour analysé, et le garde-fou doit le dire.
    verifier("l'artefact de bord est signalé",
             bool(at.session_state.get("resultat_e7_alertes")),
             f"{len(at.session_state.get('resultat_e7_alertes') or [])} "
             "alerte(s)")


def test_export():
    """
    L'export produit un jeu de fichiers par série, sous les mêmes noms que
    le notebook, et une archive téléchargeable.
    """

    print("\nExport")

    import tempfile

    at = aller_a(charger(inspecter(demarrer())), "4 · Indicateurs journaliers")

    with silence():
        bouton(at, "Calculer").click().run()

    at = aller_a(at, "8 · Export")

    sans_erreur(at, "à l'étape d'export")

    verifier("une archive est proposée au téléchargement",
             len(at.download_button) == 1,
             str([d.label for d in at.download_button]))

    # `AppTest` n'expose d'un bouton de téléchargement que son état de clic,
    # jamais ses octets : on interroge donc la fonction qui fabrique les
    # fichiers, qui est ce que le bouton empaquette.
    sys.path.insert(0, str(DOSSIER))
    from etapes import e8_export

    fichiers, _ = e8_export._preparer(
        session(at),
        {"serie": True, "journaliers": True,
         "ecophysio": False, "dates": True},
    )

    noms = sorted(fichiers)

    verifier("un jeu de fichiers par série",
             len(noms) == 2 * len(SERIES),
             f"{len(noms)} fichier(s) : {', '.join(noms[:2])}…")

    verifier("les noms portent le fichier et le capteur",
             all(n.startswith("dendro_pechers_") for n in noms)
             and any("NLAGF1" in n for n in noms)
             and any("NLT2" in n for n in noms),
             str(noms[:2]))

    verifier("les dates non calculées sont signalées, pas inventées",
             any("dates de croissance non calculées" in w.value
                 for w in at.warning),
             "; ".join(w.value[:50] for w in at.warning))

    # Et l'écriture sur disque donne les mêmes fichiers.
    with tempfile.TemporaryDirectory() as dossier:

        champ = [t for t in at.text_input if t.label == "Dossier"][0]
        champ.set_value(dossier)

        with silence():
            at.run()
            bouton(at, "Écrire").click().run()

        ecrits = sorted(p.name for p in Path(dossier).iterdir())

    verifier("l'écriture sur disque donne les mêmes fichiers",
             ecrits == noms,
             f"{len(ecrits)} écrit(s)")


def test_tableaux_de_definitions():
    """
    Les modes de calcul doivent être lisibles en entier.

    `st.dataframe` met chaque cellule sur une seule ligne et tronque le
    reste : les explications, qui font deux ou trois lignes, y devenaient
    illisibles, et élargir la colonne n'y changeait rien puisque le texte ne
    se replie pas. D'où un vrai tableau HTML, à largeurs imposées, où la
    colonne explicative prend la majorité de la place.
    """

    print("\nTableaux de définitions")

    at = charger(inspecter(demarrer()))

    for etape, mot in (("4 · Indicateurs journaliers", "Variable"),
                       ("5 · Écophysiologie", "Indicateur")):

        at = aller_a(at, etape)

        tables = [m.value for m in at.markdown if "<table" in m.value]

        verifier(f"{etape} : un tableau de définitions est rendu",
                 len(tables) == 1 and mot in tables[0],
                 f"{len(tables)} tableau(x)")

        if not tables:
            continue

        table = tables[0]

        verifier(f"{etape} : le texte se replie",
                 "table-layout:fixed" in table)

        # Uniquement les largeurs de colonnes : le tableau lui-même porte un
        # width:100% qui n'en est pas une.
        colgroup = re.search(r"<colgroup>(.*?)</colgroup>", table, re.S)
        largeurs = ([int(x) for x in re.findall(r"width:(\d+)%", colgroup[1])]
                    if colgroup else [])

        verifier(f"{etape} : les largeurs sont imposées et font 100 %",
                 len(largeurs) == 4 and sum(largeurs) == 100,
                 f"{largeurs} = {sum(largeurs)} %")

        verifier(f"{etape} : la colonne explicative est la plus large",
                 largeurs and largeurs[-1] == max(largeurs)
                 and largeurs[-1] >= 50,
                 f"dernière colonne à {largeurs[-1] if largeurs else '?'} %")


def test_metier_reste_neutre():
    """
    Les modules partagés ne doivent dépendre d'aucune interface.

    C'est ce qui permet au notebook et à l'application de partager la même
    définition d'une série et les mêmes catalogues d'indicateurs. Le jour où
    l'un d'eux importerait ipywidgets ou Streamlit, les deux interfaces
    seraient à nouveau soudées.
    """

    print("\nNeutralité des modules partagés")

    for module in ("series.py", "indicateurs.py"):

        source = (RACINE / "code" / "lvdt" / module).read_text(
            encoding="utf-8")

        for interdit in ("ipywidgets", "streamlit", "matplotlib", "plotly"):
            verifier(f"{module} n'importe pas {interdit}",
                     f"import {interdit}" not in source,
                     interdit)


def test_catalogues_partages():
    """
    Les catalogues doivent être les mêmes objets des deux côtés.

    Ils sont la source unique : menus, tableaux de définitions et étiquettes
    d'axes en découlent. Deux copies finiraient par diverger, et le notebook
    proposerait une variable que l'application ignorerait.
    """

    print("\nCatalogues partagés par les deux interfaces")

    sys.path.insert(0, str(RACINE / "code" / "lvdt"))

    import indicateurs

    with silence():
        import dendro_ui

    for nom, partage, cote_notebook in (
        ("variables journalières", indicateurs.VARIABLES_JOURNALIERES,
         dendro_ui._VARIABLES_JOURNALIERES),
        ("indicateurs écophysiologiques", indicateurs.INDICATEURS_ECOPHYSIO,
         dendro_ui._INDICATEURS_ECOPHYSIO),
        ("étiquettes d'axes", indicateurs.ETIQUETTES,
         dendro_ui._ETIQUETTES),
    ):
        verifier(f"le notebook et l'application partagent les {nom}",
                 partage is cote_notebook,
                 f"{len(partage)} entrée(s)")

    verifier("le calcul journalier est le même des deux côtés",
             indicateurs.calculer_journaliers
             is dendro_ui.calculer_journaliers)

    verifier("le calcul écophysiologique est le même des deux côtés",
             indicateurs.calculer_ecophysio
             is dendro_ui._calculer_ecophysio)


# ---------------------------------------------------------------------------
# Exécution
# ---------------------------------------------------------------------------

def principal():

    if not FICHIER.is_file():
        print(f"Fichier de test absent : {FICHIER}")
        return 1

    print(f"Tests de l'application Streamlit — jeu de données {FICHIER.name}")

    for test in (
        test_demarrage,
        test_inspection_sans_chargement,
        test_chargement_selectif,
        test_cases_de_la_barre_laterale,
        test_periode_commune,
        test_accord_detection_nettoyage,
        test_nettoyage_isole,
        test_pas_de_temps_par_fichier,
        test_couleurs_stables,
        test_indicateurs_journaliers,
        test_ecophysiologie,
        test_lissage_et_retrace,
        test_dates_de_croissance,
        test_export,
        test_tableaux_de_definitions,
        test_metier_reste_neutre,
        test_catalogues_partages,
    ):
        test()

    echecs = [nom for nom, ok in _resultats if not ok]

    print()
    print("-" * 70)

    if echecs:
        print(f"{len(echecs)} échec(s) sur {len(_resultats)} vérifications :")
        for nom in echecs:
            print(f"  - {nom}")
        return 1

    print(f"Les {len(_resultats)} vérifications passent.")
    return 0


if __name__ == "__main__":
    raise SystemExit(principal())
