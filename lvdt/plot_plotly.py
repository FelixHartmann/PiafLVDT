"""
Les figures de l'application Streamlit, en Plotly.

`plot_utils.py` reste le module de tracé du notebook, en matplotlib, et n'est
pas touché. Celui-ci est son équivalent pour l'application web, pour une seule
raison : Streamlit affiche une figure matplotlib en **image fixe**. Or
l'inspection des sauts d'aiguille repose entièrement sur le zoom — on repère
un triangle sur la saison entière, on zoome, et la boîte serrée montre le
saut. En image fixe, ce panneau perd sa raison d'être.

Plotly apporte en prime deux choses qui comptent dès qu'on superpose une
douzaine de séries : le survol donne la valeur de **toutes** les courbes à la
même date, et un clic sur une entrée de légende masque sa courbe.

Les couleurs ne sont pas choisies à l'œil. Ce sont les créneaux d'une palette
catégorielle éprouvée pour le daltonisme, assignés **par le rang de la série**
et non par sa place dans la liste affichée : masquer une courbe ne repeint
donc jamais les autres, faute de quoi on croirait lire une série alors qu'on
en lit une autre.
"""

import numpy as np
import pandas as pd
import plotly.graph_objects as go


# Palette catégorielle, dans cet ordre. L'ordre est le mécanisme de sécurité :
# il a été retenu parce que chaque paire voisine reste distinguable en vision
# daltonienne. Ne pas le réarranger sans le revérifier.
COULEURS = [
    "#2a78d6",  # bleu
    "#eb6834",  # orange
    "#1baf7a",  # aqua
    "#eda100",  # jaune
    "#e87ba4",  # magenta
    "#008300",  # vert
    "#6250d6",  # violet
    "#e34948",  # rouge
]

# Couleurs de sens, réservées : jamais utilisées pour une série.
VERT_DEBUT = "#15803D"
ROUGE_FIN = "#B91C1C"
ORANGE_ALERTE = "#B45309"
GRIS_REPERE = "#9AA39C"

_ENCRE = "#18201B"
_ENCRE_DOUCE = "#4C544E"
_GRILLE = "#EDF0EC"


def couleur(rang):
    """
    La couleur d'une série, d'après son rang de chargement.
    """

    return COULEURS[int(rang) % len(COULEURS)]


def _mise_en_page(figure, titre=None, ylabel=None, hauteur=380):
    """
    Habillage commun : grille discrète, survol groupé, légende horizontale.

    Le survol est en `x unified` : passer la souris donne la valeur de toutes
    les séries à la même date, ce qui est précisément la comparaison que
    l'équipe veut faire.
    """

    figure.update_layout(
        title=dict(text=titre, font=dict(size=15, color=_ENCRE)) if titre else None,
        height=hauteur,
        margin=dict(l=10, r=10, t=44 if titre else 14, b=10),
        hovermode="x unified",
        plot_bgcolor="white",
        paper_bgcolor="white",
        font=dict(family="Source Sans 3, system-ui, sans-serif",
                  size=13, color=_ENCRE_DOUCE),
        legend=dict(orientation="h", yanchor="bottom", y=1.0,
                    xanchor="left", x=0, title=None),
        dragmode="zoom",
    )

    figure.update_xaxes(
        showgrid=True, gridcolor=_GRILLE, zeroline=False,
        linecolor="#D7DCD5", title=None,
    )

    figure.update_yaxes(
        showgrid=True, gridcolor=_GRILLE, zeroline=False,
        linecolor="#D7DCD5",
        title=dict(text=ylabel, font=dict(size=12)) if ylabel else None,
    )

    return figure


def _tronquer(serie, debut=None, fin=None):

    if debut is None and fin is None:
        return serie

    return serie.loc[debut:fin]


def superposer(courbes, titre=None, ylabel=None, debut=None, fin=None,
               hauteur=380, epaisseur=1.6):
    """
    Superpose plusieurs séries sur un même graphique.

    Parameters
    ----------
    courbes : list of (libellé, série, couleur)
        Une entrée par courbe. La couleur est imposée par l'appelant, qui la
        tient du rang de la série.
    """

    figure = go.Figure()

    for libelle, valeurs, teinte in courbes:

        valeurs = _tronquer(valeurs, debut, fin).dropna()

        if valeurs.empty:
            continue

        figure.add_trace(go.Scattergl(
            x=valeurs.index, y=valeurs.values,
            name=libelle, mode="lines",
            line=dict(color=teinte, width=epaisseur),
            hovertemplate="%{y:.1f}<extra>" + libelle + "</extra>",
        ))

    return _mise_en_page(figure, titre, ylabel, hauteur)


def avant_apres(avant, apres, titre=None, ylabel=None, debut=None, fin=None):
    """
    L'effet d'un nettoyage : la série avant, puis après.
    """

    figure = go.Figure()

    a = _tronquer(avant, debut, fin).dropna()
    b = _tronquer(apres, debut, fin).dropna()

    figure.add_trace(go.Scattergl(
        x=a.index, y=a.values, name="Avant nettoyage", mode="lines",
        line=dict(color=GRIS_REPERE, width=1.2),
        hovertemplate="%{y:.1f}<extra>avant</extra>",
    ))

    figure.add_trace(go.Scattergl(
        x=b.index, y=b.values, name="Après nettoyage", mode="lines",
        line=dict(color=COULEURS[0], width=1.8),
        hovertemplate="%{y:.1f}<extra>après</extra>",
    ))

    return _mise_en_page(figure, titre, ylabel)


def vue_densemble_sauts(valeurs, zones, detaillees=None, titre=None,
                        ylabel=None):
    """
    La série entière, chaque saut repéré et numéroté.

    Deux repères par saut, parce qu'il y a deux échelles de lecture, et c'est
    le point à ne pas simplifier :

    - un **marqueur** triangulaire au-dessus de la courbe, dont la taille est
      en pixels : il garde sa taille à tous les niveaux de zoom, et c'est lui
      qui rend les sauts repérables sur la saison entière ;
    - une **boîte serrée**, en coordonnées de données, quasi invisible de
      loin, qui délimite précisément le saut dès qu'on zoome.

    Une seule boîte large ne peut pas faire les deux : large en coordonnées de
    données, elle reste large en zoomant, ses bords sortent de l'écran et il
    ne reste rien à voir.

    Les zones au-delà de `detaillees` sont tracées en pointillé : elles sont
    détectées, mais le zoom correspondant n'est pas affiché.
    """

    valeurs = valeurs.dropna()

    figure = go.Figure()

    figure.add_trace(go.Scattergl(
        x=valeurs.index, y=valeurs.values, name="Série", mode="lines",
        line=dict(color=COULEURS[2], width=1.3), showlegend=False,
        hovertemplate="%{y:.1f}<extra></extra>",
    ))

    if valeurs.empty or not zones:
        return _mise_en_page(figure, titre, ylabel, hauteur=420)

    detaillees = len(zones) if detaillees is None else detaillees

    # Le pas d'échantillonnage sert de demi-largeur aux boîtes : deux pas de
    # part et d'autre, soit une heure pour du 15 min.
    pas = pd.Series(valeurs.index).diff().median()

    if pd.isna(pas) or pas <= pd.Timedelta(0):
        pas = pd.Timedelta(minutes=15)

    marqueurs_x, marqueurs_y, etiquettes, couleurs_marqueur = [], [], [], []

    for numero, zone in enumerate(zones, start=1):

        instant = pd.Timestamp(zone.get("timestamp"))

        debut = instant - 2 * pas
        fin = instant + 2 * pas

        # La hauteur se mesure sur la fenêtre serrée, jamais sur une fenêtre
        # de contexte : en pleine croissance, dix jours donneraient une boîte
        # de plusieurs centaines de microns encadrant la croissance, pas le
        # saut.
        local = valeurs.loc[debut:fin]

        if local.empty:
            continue

        marge = max(float(local.max() - local.min()) * 0.35, 1.0)

        plein = numero <= detaillees

        figure.add_shape(
            type="rect",
            x0=debut, x1=fin,
            y0=float(local.min()) - marge, y1=float(local.max()) + marge,
            line=dict(color=ORANGE_ALERTE, width=1.3,
                      dash="solid" if plein else "dot"),
            fillcolor="rgba(0,0,0,0)",
            layer="above",
        )

        marqueurs_x.append(instant)
        marqueurs_y.append(float(local.max()) + marge)
        etiquettes.append(str(numero))
        couleurs_marqueur.append(
            ORANGE_ALERTE if plein else "rgba(180,83,9,0.45)"
        )

    if marqueurs_x:
        # Les marqueurs sont décalés vers le haut en **pixels** (`yshift`),
        # donc d'une distance qui ne change pas avec le zoom.
        figure.add_trace(go.Scatter(
            x=marqueurs_x, y=marqueurs_y,
            mode="markers+text",
            marker=dict(symbol="triangle-down", size=13,
                        color=couleurs_marqueur),
            text=etiquettes, textposition="top center",
            textfont=dict(size=12, color=ORANGE_ALERTE),
            name="Sauts détectés", showlegend=False,
            hovertemplate="zone %{text}<extra></extra>",
            cliponaxis=False,
        ))

    return _mise_en_page(figure, titre, ylabel, hauteur=420)


def zoom_saut(valeurs, zone, numero=1, titre=None, ylabel=None):
    """
    Vue rapprochée d'un saut, quelques pas de temps de part et d'autre.
    """

    valeurs = valeurs.dropna()

    instant = pd.Timestamp(zone.get("timestamp"))

    pas = pd.Series(valeurs.index).diff().median()

    if pd.isna(pas) or pas <= pd.Timedelta(0):
        pas = pd.Timedelta(minutes=15)

    fenetre = valeurs.loc[instant - 12 * pas:instant + 12 * pas]

    figure = go.Figure()

    figure.add_trace(go.Scatter(
        x=fenetre.index, y=fenetre.values, mode="lines+markers",
        line=dict(color=COULEURS[2], width=2),
        marker=dict(size=5, color=COULEURS[2]),
        name="Série", showlegend=False,
        hovertemplate="%{y:.1f}<extra></extra>",
    ))

    figure.add_vrect(
        x0=instant - 2 * pas, x1=instant + 2 * pas,
        fillcolor=ORANGE_ALERTE, opacity=0.1, line_width=0,
    )

    amplitude = zone.get("amplitude")

    if amplitude is not None:
        figure.add_annotation(
            x=instant, y=1.0, yref="paper",
            text=f"zone {numero} · {float(amplitude):+.0f}",
            showarrow=False, yanchor="bottom",
            font=dict(size=12, color=ORANGE_ALERTE),
        )

    return _mise_en_page(figure, titre, ylabel, hauteur=300)


def courbe_taux(taux, titre=None, ylabel="Taux de croissance par jour",
                teinte=None):
    """
    La dérivée du lissage, avec sa ligne de zéro.
    """

    figure = go.Figure()

    figure.add_trace(go.Scatter(
        x=taux.index, y=taux.values, mode="lines",
        line=dict(color=teinte or COULEURS[0], width=2),
        name="Taux", showlegend=False,
        hovertemplate="%{y:.4f}<extra></extra>",
    ))

    figure.add_hline(y=0, line=dict(color=GRIS_REPERE, width=1))

    return _mise_en_page(figure, titre, ylabel, hauteur=300)


def lissage(medianes, lisse, titre=None, ylabel=None, teinte=None):
    """
    Les médianes journalières et le lissage GAM qui les suit.

    Les deux courbes vont ensemble : c'est leur écart qui dit si
    l'ajustement est trop raide ou trop mou.
    """

    figure = go.Figure()

    figure.add_trace(go.Scattergl(
        x=medianes.index, y=medianes.values, mode="lines",
        line=dict(color=GRIS_REPERE, width=1),
        name="Médianes journalières",
        hovertemplate="%{y:.3f}<extra>médianes</extra>",
    ))

    figure.add_trace(go.Scatter(
        x=lisse.index, y=lisse.values, mode="lines",
        line=dict(color=teinte or COULEURS[0], width=2.6),
        name="Lissage GAM",
        hovertemplate="%{y:.3f}<extra>lissage</extra>",
    ))

    return _mise_en_page(figure, titre, ylabel, hauteur=360)


def dates_croissance(lisse, dates, titre=None, ylabel=None, teinte=None):
    """
    Le lissage, marqué des dates de début et de fin détectées.
    """

    figure = go.Figure()

    figure.add_trace(go.Scatter(
        x=lisse.index, y=lisse.values, mode="lines",
        line=dict(color=teinte or COULEURS[0], width=2.4),
        name="Lissage GAM", showlegend=False,
        hovertemplate="%{y:.3f}<extra></extra>",
    ))

    for an, bornes in (dates or {}).items():

        for cle, couleur_trait, libelle in (
            ("start", VERT_DEBUT, "début"),
            ("stop", ROUGE_FIN, "fin"),
        ):

            jour = bornes.get(cle)

            if jour is None:
                continue

            quand = (pd.Timestamp(f"{an}-01-01")
                     + pd.Timedelta(days=int(jour) - 1))

            figure.add_vline(
                x=quand,
                line=dict(color=couleur_trait, width=2, dash="dash"),
            )

            figure.add_annotation(
                x=quand, y=1.0, yref="paper",
                text=f"{libelle} · {quand:%d/%m}",
                showarrow=False, yanchor="bottom",
                font=dict(size=11.5, color=couleur_trait),
            )

    return _mise_en_page(figure, titre, ylabel, hauteur=360)


def par_variable(tables, variables, etiquettes=None, debut=None, fin=None,
                 teintes=None):
    """
    Une figure par variable, une courbe par série.

    Un graphique ne mélange jamais deux grandeurs : l'amplitude et le
    déphasage n'ont ni la même unité ni le même ordre de grandeur, les
    superposer rend les deux illisibles.

    Parameters
    ----------
    tables : dict
        {clé de série: DataFrame indexé par date}.
    teintes : dict
        {clé de série: couleur}.

    Returns
    -------
    list of (variable, titre, figure)
    """

    etiquettes = etiquettes or {}
    teintes = teintes or {}

    figures = []

    for variable in variables:

        courbes = []

        for cle, table in tables.items():

            if table is None or variable not in table.columns:
                continue

            valeurs = table[variable].dropna()

            if valeurs.empty:
                continue

            courbes.append((cle, valeurs, teintes.get(cle, COULEURS[0])))

        if not courbes:
            continue

        libelle = etiquettes.get(variable, variable)

        figures.append((
            variable,
            libelle,
            superposer(courbes, titre=None, ylabel=libelle,
                       debut=debut, fin=fin, hauteur=340),
        ))

    return figures
