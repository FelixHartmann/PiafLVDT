import pandas as pd
import matplotlib.pyplot as plt
import numpy as np

# Pour encadrer les sauts dans la vue d'ensemble : Rectangle dessine la boîte,
# date2num convertit les dates en coordonnées de l'axe, Line2D sert à bâtir
# la légende à la main.
from matplotlib.patches import Rectangle
from matplotlib.dates import date2num
from matplotlib.lines import Line2D
# offset_copy décale un tracé d'un nombre de points d'écran, et non d'une
# quantité en unités de données : le marqueur garde ainsi sa place au-dessus
# de la courbe à tous les niveaux de zoom.
from matplotlib.transforms import offset_copy

def zoom(
    self,
    start=None,
    end=None,
    columns=None
):
    """
    Retourne une portion des données.
    """

    data = self.data

    if columns is not None:
        data = data[columns]

    if start is not None:
        data = data.loc[start:]

    if end is not None:
        data = data.loc[:end]

    return data


def fix_time_index(df, freq='15min'):

    df = df[~df.index.duplicated(keep='first')]

    full_index = pd.date_range(
        start=df.index.min(),
        end=df.index.max(),
        freq=freq
    )

    df = df.reindex(full_index)

    df = df.ffill()

    return df

def remove_transient_needle_shifts(
            dataframe, column_names, min_shift=35, search_range=1,
            inplace=False, report=False, dry_run=False, datetime_range=None):
    """
    Function to remove transient needle shifts from LVDT time series.
    
    The processing can be performed either in-place, or on a copy
    which is returned.
    
    Parameters
    ----------
    - dataframe: Pandas DataFrame object
        A dataframe containing the LVDT series.
    - column_names: list of strings
        Name of the columns to process in the dataframe.
        Each column is a LVDT series.
    - min_shift: float, default: 35
        Minimum shift amplitude to characterize a transient needle shift.
    - search_range: int, default: 1
        The transient needle shift can occur over several time points.
        'search_range' defines the maximal interval between the initial
        needle movement and the final backward movement.
    - inplace: Bool, default: False
        If True, the processing is performed pon the dataframe itself.
        Otherwise, a new dataframe is created.
    - report: Bool, default: True
        If True, returns a report of the transient needle shifts detected
        in a dictionary.
    - dry_run: Bool, default: False
        If True, no processing is performed but a report is returned
        on the transient shifts which would have been removed with
        a real run.
    - datetime_range: tuple of two strings, default: None
        Datetime range over which the cleaning is done.
    """
    report_dict = {}
    if inplace or dry_run:
        df = dataframe
    else:
        df = dataframe.copy()
    # make sure that 'column_name' is a list
    if isinstance(column_names, str):
        # it is assumed that 'column_names' is a string (a single column name was given)
        column_names = [column_names]
    for name in column_names:

        report_col = {}

        # Sélection de la série à analyser
        if datetime_range is None:

            subset = df[name]
            i_start = 0

        else:

            start_date, end_date = datetime_range

            subset = df[name].loc[start_date:end_date]

            if len(subset) == 0:
                continue

            i_start = df.index.get_loc(subset.index[0])

        # compute differences
        diff = subset.diff()
        '''print(subset.head(20))
        print(subset.tail(20))
        print("len =", len(subset))
        print("\n=== Processing", name, "===")
        for idx, val in diff.items():
            if pd.notna(val) and abs(val) >= min_shift:
                print("BIG SHIFT:", idx, val)'''
        #for time, shift in diff.items():
        for i, shift in enumerate(diff):
            # check whether the difference is higher than a threshold
            if abs(shift) >= min_shift:
                # if yes, look for a possible subsequent shift in the opposite direction,
                # which is interpreted as the comeback of the need after a transient shift
                previous_value = df[name].iloc[i_start + i - 1]
                initial_shift = shift
                extremum_index = i
                shift_range = 0
                shifts = [initial_shift]
                #print(name, df.index[i], initial_shift)
                for j in range(1, search_range+1):
                    #condition dans le cas ou il ya un saut mais il ya pas de données futures 
                    if i + j >= len(diff):
                        break
                    next_shift = diff.iloc[i+j]
                    #print("Look for shifts in same direction")
                    #print(next_shift)
                    if abs(next_shift) >= min_shift and initial_shift * next_shift > 0:
                        shift_range += 1
                        extremum_index += 1
                        shifts.append(next_shift)
                        #print("Shift in same direction")
                    else:
                        break
                needle_came_back = False
                for j in range(1, search_range+1):
                    #condition dans le cas ou il ya un saut mais il ya pas de données futures 
                    if extremum_index + j >= len(diff):
                        break

                    next_shift = diff.iloc[extremum_index+j]
                    #print("Look for comeback")
                    #print(needle_came_back)
                    #print(next_shift)
                    if abs(next_shift) >= min_shift and initial_shift * next_shift < 0:
                        '''print(
                            "COMEBACK TROUVE",
                            diff.index[i],
                            "initial =", initial_shift,
                            "retour =", next_shift
                        )'''

                        needle_came_back = True
                        shifts.append(next_shift)
                        shift_range += 1
                        #print("Comeback")
                    elif needle_came_back:
                        #print("Break")
                        break
                    else:
                        shifts.append(next_shift)
                        shift_range += 1
                if needle_came_back:
                    '''print(
                        "TRANSIENT DETECTE :",
                        diff.index[i],
                        "shift =", initial_shift
                    )'''
                    for k in range(i, i+shift_range):
                        time = diff.index[k]
                        if not dry_run:
                            df.at[time, name] = previous_value
                        initial_shift_time = diff.index[i]
                        #print("Shift range =", shift_range)
                        #print(shifts)
                        report_col[initial_shift_time] = initial_shift#shifts
        if report_col:
            report_dict[name] = report_col
    if dry_run:
        return report_dict
    if inplace:
        if report:
            return report_dict
        else:
            return None
    else:
        if report:
            return df, report_dict
        else:
            return df
        


def estimate_shift_threshold(series):
    """
    Ordre de grandeur des écarts entre deux points successifs.

    Attention : ce n'est **pas** un seuil de nettoyage prêt à l'emploi. Aucune
    règle automatique testée sur les séries du projet ne s'est révélée fiable
    (à règle constante, la part de saison retirée allait de 0 % à 50 % selon le
    capteur). Le seuil se choisit en regardant les zooms du panneau de
    nettoyage et le bilan de correction qu'il affiche.

    La fonction renvoie donc un simple repère : le plus grand écart observé,
    et les quantiles hauts de la distribution des écarts.

    Returns
    -------
    dict
        {'q99': ..., 'q999': ..., 'max': ...}, en unité de la série.
    """

    diff = series.diff().dropna().abs()

    if diff.empty:
        return {"q99": float("nan"), "q999": float("nan"), "max": float("nan")}

    return {
        "q99": float(diff.quantile(0.99)),
        "q999": float(diff.quantile(0.999)),
        "max": float(diff.max()),
    }


def remove_permanent_needle_shifts(
            dataframe, column_names, min_one_step_shift=70, min_two_steps_shift=None, search_range=1,
            inplace=False, report=False, datetime_range=None):
    """
    Function to remove permanent needle shifts from LVDT time series.
    
    The processing can be performed either in-place, or on a copy
    which is returned.
    
    Parameters
    ----------
    - dataframe: Pandas DataFrame object
        A dataframe containing the LVDT series.
    - column_names: list of strings
        Name of the columns to process in the dataframe.
        Each column is a LVDT series.
    - min_one_step_shift: float, default 70
        Minimum amplitude of a shift occurring over a single time step.
    - min_two_steps_shift: float or None, default None
        Seuil de la branche « étalement » : un saut réparti sur deux pas de
        temps est corrigé si **chacun** des deux écarts atteint cette valeur.

        **None désactive cette branche**, et c'est le comportement par défaut
        depuis octobre 2026. La branche produisait des détections en période
        de gel : la réhydratation matinale après une nuit de gel fait remonter
        le tronc de plusieurs dizaines de microns en deux pas de temps, ce que
        l'algorithme ne distingue pas d'une marche instrumentale. Sur
        dendro_pechers.csv, le 1er janvier 2026, elle déclenchait sur 10 des
        12 capteurs à la même heure — or un saut d'aiguille est un défaut
        mécanique, il ne peut pas toucher dix capteurs simultanément.

        La branche est conservée pour pouvoir y revenir : lui passer un
        nombre la réactive.

        Attention au verrou d'examen : les deux seuils sont indépendants, et
        c'est le plus petit des deux qui commande l'examen d'un écart. Passer
        'min_one_step_shift' à 20 sans toucher 'min_two_steps_shift' n'avait
        aucun effet avant octobre 2026 : l'examen était verrouillé sur
        'min_two_steps_shift' seul, donc tout écart plus petit que 35 était
        ignoré quelle que soit la valeur de 'min_one_step_shift'. C'est ce qui
        rendait le nettoyage muet sur les séries dont les sauts ne dépassent
        pas 35 (série NLT1 du fichier dendro_pechers.csv, écart maximal 28).
    - search_range: int, default 1
        The permanent needle shift can occur over several time points.
        'search_range' defines the maximal interval between the initial
        needle movement and the final position.
    - inplace: Bool, default False
        If True, the processing is performed pon the dataframe itself.
        Otherwise, a new dataframe is created.
    - report: Bool, default True
        If True, returns a report of the transient needle shifts detected
        in a dictionary.
    - datetime_range: tuple of two strings, default None
        Datetime range over which the cleaning is done.
    """
    report_dict = {}
    if inplace:
        df = dataframe
    else:
        df = dataframe.copy()
    if datetime_range is None:
        # process dataframe over its whole time range 
        datetime_range = slice(None)
        i_start = 0
    else:
        freq = pd.infer_freq(df[datetime_range[0]:datetime_range[1]].index)
        datetime_range = pd.date_range(datetime_range[0], datetime_range[1], freq=freq)
        i_start = df.index.get_loc(datetime_range[0])
    # make sure that 'column_name' is a list
    if isinstance(column_names, str):
        # it is assumed that 'column_names' is a string (a single column name was given)
        column_names = [column_names]
    # La branche « étalement » est désactivée quand aucun seuil ne lui est
    # donné. C'est le réglage par défaut : elle déclenchait sur les variations
    # rapides du dégel, que rien ne distingue ici d'une marche instrumentale.
    etalement = min_two_steps_shift is not None

    # Un écart mérite d'être examiné dès qu'il atteint le plus petit des seuils
    # actifs : en dessous, aucune branche de correction ne peut se déclencher.
    # Utiliser 'min_two_steps_shift' seul comme verrou rendait
    # 'min_one_step_shift' inopérant pour toute valeur plus petite.
    seuil_examen = (
        min(min_one_step_shift, min_two_steps_shift)
        if etalement else min_one_step_shift
    )

    for name in column_names:
        report_col = {}
        already_shifted = []
        # compute the differences between successive values
        diff = df[name][datetime_range].diff(periods=1)
        for i, shift in enumerate(diff):
            # check whether the difference is higher than a threshold
            if abs(shift) >= seuil_examen:
                #print(diff.index[i])
                #print("Shift:", shift)
                # If yes, check whether next values are closer to the previous data point
                # or to the shifted data point. The latter means that the shift is permanent.
                initial_shift = shift
                previous_value = df[name].iloc[i_start + i - 1]
                #print("Previous_value:", previous_value)
                shifted_value = df[name].iloc[i_start+i]
                #print("Shifted_value:", shifted_value)
                median_next_values = df[name].iloc[i_start+i+1:i_start+i+search_range+1].median()
                #print("Median_next_values:", median_next_values)
                if abs(median_next_values - shifted_value) < abs(median_next_values - previous_value):
                    #print("Permanent shift detected")
                    next_shift = diff.iloc[i+1]
                    #print("Next shift:", next_shift)
                    if etalement and abs(next_shift) >= min_two_steps_shift:
                        # If a permanent needle shift is detected,
                        # shift back all shifted values.
                        for j, shift in zip([i, i+1], [initial_shift, next_shift]):
                            if j not in already_shifted:
                                report_col[df.index[i_start+j]] = shift
                                times_where_to_shift = df.index[i_start+j:]
                                df.loc[times_where_to_shift, name] -= shift
                                already_shifted.append(j)
                    elif abs(initial_shift) >= min_one_step_shift:
                        #print("Greater than min_one_step_shift")
                        # If a permanent needle shift is detected,
                        # shift back all shifted values.
                        if i not in already_shifted:
                            #print(f"df.index[i_start+i]: {df.index[i_start+i]}")
                            report_col[df.index[i_start+i]] = initial_shift
                            times_where_to_shift = df.index[i_start+i:]
                            df.loc[times_where_to_shift, name] -= initial_shift
                            already_shifted.append(i)
        if report_col:
            report_dict[name] = report_col
    if inplace:
        if report:
            return report_dict
        else:
            return None
    else:
        if report:
            return df, report_dict
        else:
            return df
    
def clean_lvdt_data(
    df,
    columns,
    transient_threshold=35,
    permanent_threshold=70,
    two_steps_threshold=None,
    freq="15min",
    report=False
):
    """
    Chaîne de nettoyage complète : index temporel, sauts transitoires,
    sauts permanents.

    Parameters
    ----------
    transient_threshold : float, default 35
        Seuil des sauts transitoires (aiguille qui part et revient).
    permanent_threshold : float, default 70
        Seuil des sauts permanents en un seul pas de temps.
    two_steps_threshold : float or None, default None
        Seuil de la branche « étalement », qui corrige un saut réparti sur
        deux pas de temps. **None la désactive**, ce qui est le réglage
        retenu : elle déclenchait sur les remontées rapides du dégel. Lui
        passer un nombre la réactive. Voir
        `remove_permanent_needle_shifts` pour le détail.
    freq : str, default "15min"
        Pas de temps de la grille régulière reconstruite.
    report : bool, default False
        Si True, renvoie aussi le détail des corrections appliquées, sous la
        forme (df, {"transient": {...}, "permanent": {...}}).
    """

    df = fix_time_index(df, freq=freq)

    df, rapport_transitoire = remove_transient_needle_shifts(
        df,
        columns,
        min_shift=transient_threshold,
        report=True
    )

    df, rapport_permanent = remove_permanent_needle_shifts(
        df,
        columns,
        min_one_step_shift=permanent_threshold,
        min_two_steps_shift=two_steps_threshold,
        report=True
    )

    if report:
        return df, {
            "transient": rapport_transitoire,
            "permanent": rapport_permanent,
        }

    return df


def detect_permanent_shifts_only(
    dataset,
    name,
    min_one_step_shift=70,
    min_two_steps_shift=None,
    search_range=1
):
    """
    Version « à blanc » de remove_permanent_needle_shifts.

    Renvoie les sauts permanents que la correction appliquerait, sans rien
    modifier.

    L'ancienne version refaisait le test de son côté, avec ses propres seuils
    codés en dur (20 et 10) et sans vérifier que le saut était bien permanent.
    Elle annonçait donc des dizaines de sauts que « Nettoyer » laissait
    intacts : c'est l'incohérence signalée sur les séries de dendro_pechers.csv.

    La fonction délègue maintenant à remove_permanent_needle_shifts sur une
    copie du tableau. Détection et correction partagent ainsi le même code et
    les mêmes seuils, et ne peuvent plus diverger.

    `min_two_steps_shift` vaut None, comme pour `clean_lvdt_data` et
    `DendroDataset.clean` : la branche « étalement » est désactivée des deux
    côtés. Le défaut de 35 qu'avait cette fonction la laissait active côté
    détection seulement, et le désaccord était de retour. Sur
    dendro_pechers.csv, au seuil 50, « Détecter » annonçait 6 sauts sur RMT1
    que « Nettoyer » laissait tous intacts.

    Retour :
    {timestamp: amplitude}
    """

    # inplace=False travaille sur une copie : le tableau du dataset n'est pas
    # touché. On ne garde que le rapport et on jette la copie corrigée.
    _, report_dict = remove_permanent_needle_shifts(
        dataset.data,
        [name],
        min_one_step_shift=min_one_step_shift,
        min_two_steps_shift=min_two_steps_shift,
        search_range=search_range,
        inplace=False,
        report=True
    )

    return report_dict.get(name, {})


def detect_needle_shifts(
    dataset,
    names,
    transient_kwargs=None,
    permanent_kwargs=None,
    context_before="3D",
    context_after="7D",
    merge_distance="1D"
):
    """
    Détecte les sauts d'aiguille sans correction.

    Retour :
    zones[name] = [
        {
            "type": "transient" | "permanent",
            "timestamp": ts,
            "amplitude": amp,
            "start": ts-context_before,
            "end": ts+context_after
        }
    ]
    """

    transient_kwargs = transient_kwargs or {}
    permanent_kwargs = permanent_kwargs or {}

    zones = {}

    for name in names:

        zones[name] = []

        # ------------------------
        # Transient shifts
        # ------------------------

        transient_report = remove_transient_needle_shifts(
        dataframe=dataset.data,
        column_names=[name],
        dry_run=True,
        **transient_kwargs
    )

        if name in transient_report:

            for ts, amp in transient_report[name].items():

                zones[name].append(
                    {
                        "type": "transient",
                        "timestamp": pd.Timestamp(ts),
                        "amplitude": amp,
                        "start":
                            pd.Timestamp(ts)
                            - pd.Timedelta(context_before),
                        "end":
                            pd.Timestamp(ts)
                            + pd.Timedelta(context_after)
                    }
                )


        # ------------------------
        # Permanent shifts
        # ------------------------

        #permanent_kwargs["min_shift"] = estimate_shift_threshold(dataset.data[name])

        permanent_report = detect_permanent_shifts_only(
            dataset,
            name,
            **permanent_kwargs
        )

        for ts, amp in permanent_report.items():

            zones[name].append(
                {
                    "type": "permanent",
                    "timestamp": pd.Timestamp(ts),
                    "amplitude": amp,
                    "start":
                        pd.Timestamp(ts)
                        - pd.Timedelta(context_before),
                    "end":
                        pd.Timestamp(ts)
                        + pd.Timedelta(context_after)
                }
            )

        zones[name] = merge_shift_zones(
            zones[name],
            merge_distance
        )

    return zones

def merge_shift_zones(
    zones,
    merge_distance="1D"
):
    """
    Fusionne les événements proches
    pour éviter 20 zooms sur la même zone.
    """

    if len(zones) == 0:
        return []

    zones = sorted(
        zones,
        key=lambda z: z["timestamp"]
    )

    merged = [zones[0]]

    distance = pd.Timedelta(merge_distance)

    for zone in zones[1:]:

        current = merged[-1]

        if (
            zone["timestamp"]
            - current["timestamp"]
        ) <= distance:

            current["end"] = max(
                current["end"],
                zone["end"]
            )

            if "events" not in current:
                current["events"] = []

            current["events"].append(zone)

        else:
            merged.append(zone)

    return merged

def plot_shift_overview(
    data,
    zones,
    name,
    max_details=None
):
    """
    Vue d'ensemble : la série entière, chaque saut marqué et numéroté.

    Sert à situer les sauts les uns par rapport aux autres et dans la saison,
    ce que les zooms ne permettent pas. Les numéros reprennent ceux des zooms
    de `plot_detected_shifts`, pour pouvoir passer de l'un à l'autre.

    Chaque saut reçoit deux repères, qui répondent à deux échelles de lecture :

    - un **marqueur** triangulaire au-dessus du signal, dessiné en points
      d'écran, donc de taille constante à tous les niveaux de zoom. C'est lui
      qui rend les sauts repérables sur la série entière ;
    - une **boîte serrée** sur le saut, à deux pas d'échantillonnage de part et
      d'autre, en coordonnées de données. Presque invisible de loin, elle
      délimite précisément le saut dès qu'on zoome dessus.

    Une boîte large seule ne peut pas faire les deux : visible de loin, ses
    bords sortent de l'écran dès qu'on zoome et il ne reste rien à voir.

    Parameters
    ----------
    data : pandas.DataFrame
        Tableau contenant la série.
    zones : dict
        Sortie de `detect_needle_shifts`.
    name : str
        Colonne à tracer.
    max_details : int, optional
        Nombre de zones qui seront détaillées en zoom ensuite. Celles-là ont
        un marqueur plein et une boîte en trait plein, les autres un marqueur
        creux et une boîte en pointillé : on voit ainsi d'un coup d'œil ce qui
        reste à vérifier.

    Returns
    -------
    matplotlib.figure.Figure or None
        None si la série est vide ou si aucun saut n'a été détecté.
    """

    series = data[name].dropna()

    trouvees = zones.get(name, [])

    if series.empty or not trouvees:
        return None

    figure, axe = plt.subplots(figsize=(15, 5))

    axe.plot(series.index, series.values, lw=0.8, color="#1f77b4")

    etendue = series.max() - series.min()

    marge_minimale = 0.02 * etendue if etendue else 1.0

    # Pas d'échantillonnage réel de la série, pour serrer la boîte sur le saut
    # au lieu de l'étaler sur une durée arbitraire.
    pas = pd.Series(series.index).diff().median()

    if pd.isna(pas) or pas <= pd.Timedelta(0):
        pas = pd.Timedelta("15min")

    # Le saut lui-même se produit entre le point qui précède l'horodatage et
    # celui-ci. Deux pas de part et d'autre suffisent à l'encadrer tout en
    # laissant voir le signal de chaque côté.
    marge_boite = 2 * pas

    couleurs = {"transient": "#d97706", "permanent": "#b91c1c"}

    # Le marqueur se dessine en points, donc à taille constante quel que soit
    # le zoom : c'est lui qui rend les sauts repérables sur la série entière.
    # Une boîte large ferait le même office de loin, mais ses bords sortiraient
    # de l'écran dès qu'on zoome, et de près on ne verrait plus rien.
    decalage = offset_copy(
        axe.transData, fig=figure, y=9, units="points"
    )

    for numero, zone in enumerate(trouvees, start=1):

        # Une zone fusionnée recouvre plusieurs sauts proches : la boîte doit
        # tous les contenir, pas seulement celui qui porte l'horodatage.
        instants = [zone["timestamp"]] + [
            evenement["timestamp"] for evenement in zone.get("events", [])
        ]

        debut = min(instants) - marge_boite
        fin = max(instants) + marge_boite

        fenetre = series.loc[debut:fin]

        if fenetre.empty:
            continue

        bas = fenetre.min()
        haut = fenetre.max()

        marge = max(0.15 * (haut - bas), marge_minimale)

        detaillee = max_details is None or numero <= max_details

        couleur = couleurs.get(zone.get("type"), "#6b7280")

        # Boîte serrée, en coordonnées de données : invisible de loin, précise
        # dès qu'on zoome sur le saut.
        axe.add_patch(Rectangle(
            (date2num(debut), bas - marge),
            date2num(fin) - date2num(debut),
            (haut - bas) + 2 * marge,
            fill=False,
            edgecolor=couleur,
            # Trait fin : de loin la boîte ne doit pas faire une barre
            # épaisse à côté du marqueur, elle n'a de rôle que de près.
            linewidth=1.0 if detaillee else 0.8,
            linestyle="-" if detaillee else ":",
            zorder=4,
        ))

        # Marqueur au-dessus du signal, à taille d'écran constante.
        axe.plot(
            [date2num(zone["timestamp"])],
            [haut],
            marker="v",
            markersize=7 if detaillee else 5,
            color=couleur,
            markerfacecolor=couleur if detaillee else "none",
            linestyle="none",
            transform=decalage,
            clip_on=False,
            zorder=5,
        )

        axe.annotate(
            str(numero),
            xy=(date2num(zone["timestamp"]), haut),
            xytext=(0, 18),
            textcoords="offset points",
            ha="center",
            fontsize=8,
            color=couleur,
            fontweight="bold" if detaillee else "normal",
            annotation_clip=False,
        )

    # Légende construite à la main : ni les rectangles ni les marqueurs ne
    # portent de label, et une entrée par saut serait illisible.
    presents = {z.get("type") for z in trouvees}

    poignees = [
        Line2D([], [], color=couleurs[t], marker="v", linestyle="none",
               label="saut transitoire" if t == "transient"
               else "saut permanent")
        for t in ("transient", "permanent") if t in presents
    ]

    if max_details is not None and len(trouvees) > max_details:
        poignees.append(Line2D(
            [], [], color="#6b7280", marker="v", markerfacecolor="none",
            linestyle="none",
            label=f"non détaillé ci-dessous ({len(trouvees) - max_details})",
        ))

    if poignees:
        axe.legend(handles=poignees, loc="best", fontsize=9)

    axe.set_title(
        f"{name} — {len(trouvees)} zone(s) de saut détectée(s) "
        "sur l'ensemble de la série"
    )
    axe.set_ylabel("Variation")
    axe.grid(True, alpha=0.3)

    figure.tight_layout()

    return figure


def plot_detected_shifts(
    data,
    zones,
    name,
    max_plots=None
):
    """
    Zoom automatique sur
    chaque anomalie détectée.

    Returns
    -------
    list of matplotlib.figure.Figure
        Une figure par zone tracée. Les figures sont retournées plutôt
        qu'affichées, afin de pouvoir être placées dans une zone de sortie
        d'interface. Dans un notebook classique, les afficher avec
        `for f in figures: display(f)`.
    """

    series = data[name]

    figures = []

    n = 0

    # Le numéro est celui de la vue d'ensemble : il doit donc compter toutes
    # les zones, dans l'ordre chronologique, et pas seulement les tracées.
    for numero, zone in enumerate(zones[name], start=1):

        if (
            max_plots is not None
            and n >= max_plots
        ):
            break

        subset = series.loc[
            zone["start"]:zone["end"]
        ]

        figure, axe = plt.subplots(figsize=(12, 4))

        axe.plot(
            subset.index,
            subset.values,
            lw=1
        )

        axe.axvline(
            zone["timestamp"],
            color="red",
            ls="--"
        )

        axe.set_title(
            f"Zone {numero} — {name} | "
            f"{zone['type']} | "
            f"{zone['timestamp']}"
        )

        axe.grid(True)

        figure.tight_layout()

        figures.append(figure)

        n += 1

    return figures

def remove_columns(data, columns):
    """
    Supprime des colonnes d'un DataFrame par nom ou indice.
    """

    if not isinstance(columns, list):
        columns = [columns]

    cols_to_drop = []

    for col in columns:

        # par nom
        if isinstance(col, str):

            if col in data.columns:
                cols_to_drop.append(col)
            else:
                raise ValueError(
                    f"Colonne inconnue : {col}"
                )

        # par indice
        elif isinstance(col, int):

            try:
                cols_to_drop.append(
                    data.columns[col]
                )

            except IndexError:
                raise ValueError(
                    f"Indice invalide : {col}"
                )

        else:
            raise TypeError(
                "Les colonnes doivent être des noms ou des indices."
            )


    return data.drop(
        columns=cols_to_drop
    )



def rename_columns(data, mapping):
    """
    Renomme les colonnes d'un DataFrame.
    """

    if not isinstance(mapping, dict):
        raise TypeError(
            "mapping doit être un dictionnaire."
        )

    missing = [
        col for col in mapping
        if col not in data.columns
    ]

    if missing:
        raise ValueError(
            f"Colonnes inconnues : {missing}"
        )

    return data.rename(
        columns=mapping
    )