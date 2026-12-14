import pandas as pd
from pathlib import Path
import shutil
import numpy as np

def convert_numeric_string_columns(df):
    """
    Convertit les colonnes de type texte en numérique lorsqu'elles
    contiennent majoritairement des valeurs numériques.
    """

    for col in df.columns:

        # On ne teste que les colonnes de type texte
        if not pd.api.types.is_string_dtype(df[col]):
            continue

        converted = pd.to_numeric(
            df[col].astype(str).str.replace(",", ".", regex=False),
            errors="coerce"
        )

        # Proportion de valeurs convertibles en numérique
        score = converted.notna().mean()

        # Si au moins 80 % des valeurs sont numériques,
        # on considère que la colonne est numérique.
        if score >= 0.8:
            print(
                f"Conversion de la colonne numérique : "
                f"{col} (score = {score:.3f})"
            )

            df[col] = converted

    return df

def deduce_points_per_day(data, defaut=96):
    """
    Déduit le nombre de points par jour à partir de l'index temporel.

    Ce nombre sert d'unité aux fenêtres glissantes et met les dérivées à
    l'échelle du jour. S'il ne correspond pas au pas de temps réel du fichier,
    les taux de croissance sont faux d'un facteur constant, sans message
    d'erreur : un fichier au pas de 30 min traité comme du 15 min donne des
    vitesses deux fois trop grandes.

    On prend le pas de temps médian, robuste aux trous et aux doublons.

    Parameters
    ----------
    data : pandas.DataFrame ou pandas.Series
        Données indexées par le temps.
    defaut : int, default 96
        Valeur de repli (96 = pas de 15 minutes) si le pas est indéterminable.

    Returns
    -------
    int
        Nombre de points par jour, au minimum 1.
    """

    index = getattr(data, "index", None)

    if not isinstance(index, pd.DatetimeIndex) or len(index) < 3:
        return defaut

    pas = pd.Series(index).diff().median()

    if pd.isna(pas) or pas <= pd.Timedelta(0):
        return defaut

    points = round(pd.Timedelta(days=1) / pas)

    return max(int(points), 1)


def detect_metadata_skiprows(
    filepath,
    max_scan=500,
    candidate_delims=";,|\t"
):
    """
    Détecte le nombre de lignes de métadonnées initiales à ignorer.

    Certains fichiers de capteur (p. ex. export « e-PépiPIAF ») commencent
    par une ou plusieurs lignes de badge — nom de la carte, horodatage,
    tension de pile… — qui n'ont pas la même structure que les lignes de
    données. Placées avant l'en-tête, elles faussent la détection du
    séparateur et la lecture par pandas.

    Principe : on parcourt les premières lignes du fichier et, pour chaque
    séparateur candidat, on compte le nombre de champs par ligne non vide.
    Le vrai séparateur est celui qui rend le nombre de champs le plus
    régulier d'une ligne à l'autre (les lignes de données partagent toutes la
    même largeur). Un séparateur absent du fichier donnerait « 1 champ »
    partout : il est écarté en exigeant au moins 2 champs.

    On renvoie l'indice 0-based de la première ligne non vide dont la largeur
    correspond à la largeur modale : c'est l'en-tête (ou la première ligne
    homogène). Tout ce qui précède est traité comme métadonnées.

    Parameters
    ----------
    filepath : str or Path
        Fichier à inspecter.
    max_scan : int, default 500
        Nombre maximal de lignes lues pour établir la largeur modale.
    candidate_delims : str, default ";,|\\t"
        Caractères séparateurs candidats.

    Returns
    -------
    int
        Nombre de lignes à sauter, 0 si le fichier commence directement par
        un en-tête homogène (ou si aucune structure tabulaire n'est détectée).
    """

    from collections import Counter

    # 1. Lecture des premières lignes, en multi-encodages. Les séparateurs
    #    candidats sont tous ASCII, le comptage de champs ne dépend donc pas
    #    de l'encodage retenu.
    lines = None

    for encoding in ("utf-8", "cp1252", "latin1"):

        try:

            lines = []

            with open(
                filepath,
                encoding=encoding
            ) as fh:

                for line in fh:

                    lines.append(
                        line.rstrip("\r\n")
                    )

                    if len(lines) >= max_scan:
                        break

            break

        except UnicodeDecodeError:

            continue

    if not lines:
        return 0

    non_empty = [
        line for line in lines if line.strip()
    ]

    if not non_empty:
        return 0

    # 2. Pour chaque séparateur : largeur modale et régularité (consistance).
    best_consistency = -1.0
    best_width = None
    best_delim = None

    for delim in candidate_delims:

        widths = [
            len(line.split(delim))
            for line in non_empty
        ]

        mode_width, mode_count = Counter(
            widths
        ).most_common(1)[0]

        # Un séparateur absent du fichier donne 1 champ partout : ce n'est
        # pas un vrai séparateur, on l'écarte.
        if mode_width < 2:
            continue

        consistency = mode_count / len(widths)

        if consistency > best_consistency:
            best_consistency = consistency
            best_width = mode_width
            best_delim = delim

    if best_delim is None:

        # Aucune structure tabulaire homogène (p. ex. fichier à une colonne)
        # : on ne saute rien.
        return 0

    # 3. Première ligne non vide de largeur modale = en-tête. L'indice compte
    #    toutes les lignes du début de fichier (métadonnées et vides
    #    comprises), ce qui correspond exactement à `skiprows` de pandas.
    for i, line in enumerate(lines):

        if line.strip() and len(
            line.split(best_delim)
        ) == best_width:

            return i

    return 0


def read_csv_safe(
    filepath,
    **kwargs
):
    """
    Essaie plusieurs encodages.
    Ignore les éventuelles lignes de métadonnées initiales (badge de la
    carte, horodatage, tension de pile…), à moins que l'appelant ait déjà
    fourni `skiprows`.
    """

    encodings = [
        "utf-8",
        "cp1252",
        "latin1",
        "ISO-8859-1"
    ]

    last_error = None

    if "skiprows" not in kwargs:

        skiprows = detect_metadata_skiprows(
            filepath
        )

        if skiprows:

            print(
                f"Ignoration de {skiprows} ligne(s) de "
                f"métadonnées initiale(s)."
            )

            kwargs["skiprows"] = skiprows

    for encoding in encodings:

        try:

            return pd.read_csv(
                filepath,
                encoding=encoding,
                **kwargs
            )

        except UnicodeDecodeError as e:

            last_error = e

    raise last_error


def parse_datetime_series(s):
    """
    Parse une colonne de dates en essayant les deux ordres
    jour-avant-mois (J/M/A) et mois-avant-jour (M/J/A).

    Sans cela, pandas déduit le format de la première valeur :
    un fichier qui commence au 09/10/2025 (9 octobre) serait lu
    comme le 10 septembre, et toutes les lignes dont le jour
    dépasse 12 seraient devenues des NaN.

    Returns
    -------
    tuple (pandas.Series, float, bool)
        Colonne parseée, proportion de valeurs valides et
        ordre jour-avant-mois retenu.
    """

    best = None

    for dayfirst in (True, False):

        parsed = pd.to_datetime(
            s,
            errors="coerce",
            dayfirst=dayfirst
        )

        score = parsed.notna().mean()

        if best is None or score > best[1]:

            best = (
                parsed,
                score,
                dayfirst
            )

    return best


def detect_datetime_column(df):
    """
    Détecte automatiquement la colonne date.
    Ignore les colonnes numeric
    Ignore les colonnes qui ressemblent à un index incrémental.
    """

    best_col = None
    best_score = 0

    for col in df.columns:

        s = df[col]
        if pd.api.types.is_datetime64_any_dtype(s):
            return col
        # Les colonnes numériques ne sont pas candidates
        if pd.api.types.is_numeric_dtype(s):
            continue

        # -------------------------------------------------
        # Scoring datetime
        # -------------------------------------------------

        parsed, score, _ = parse_datetime_series(s)

        if score > best_score:
            best_score = score
            best_col = col

    if best_score < 0.8:
        raise ValueError("Aucune colonne date détectée.")

    return best_col


def prepare_dataframe(df):
    """
    Prépare le DataFrame :
    - détecte la colonne date
    - convertit les dates
    - supprime les dates invalides
    - met la date en index
    - trie les données
    """
    for col in list(df.columns):

        numeric = pd.to_numeric(df[col], errors="coerce")

        if numeric.notna().all():

            values = numeric.to_numpy()

            expected = np.arange(values[0], values[0] + len(values))

            if np.array_equal(values, expected):

                print(f"Suppression colonne index : {col}")

                df = df.drop(columns=[col])

    date_col = detect_datetime_column(df)

    parsed, score, dayfirst = parse_datetime_series(
        df[date_col]
    )

    print("\n===== DATE DETECTEE =====")
    print("Colonne détectée :", date_col)
    print("Type avant conversion :", df[date_col].dtype)
    print("Premières valeurs :", df[date_col].head().tolist())
    print("Ordre jour-avant-mois :", dayfirst)
    print("Proportion de dates valides :", f"{score:.3f}")
    print("=========================\n")

    df[date_col] = parsed

    df = df.dropna(
        subset=[date_col]
    )

    df = df.set_index(
        date_col
    )
    print("\n===== INDEX APRES SET_INDEX =====")
    print("Index :", df.index[:5])
    print("Index type :", type(df.index))
    print("Index dtype :", df.index.dtype)
    print("Index name :", df.index.name)
    print("Colonnes :", df.columns.tolist())
    print("===============================\n")

    df = df.sort_index()

    return df






'''def convert_to_project_csv(
    source_file,
    parcelle,
    placette,
    year,
    data_type
):
    """
    Convertit n'importe quel fichier vers le format attendu
    par read_csv().
    """

    target_folder = (
        Path(data_folder)
        / f"parcelle_{parcelle}"
        / str(year)
        / data_type
    )

    target_folder.mkdir(
        parents=True,
        exist_ok=True
    )

    target_file = (
        target_folder
        / f"placette_{placette}_{data_type}_{year}.csv"
    )

    ext = Path(source_file).suffix.lower()

    if ext == ".csv":

        shutil.copy(
            source_file,
            target_file
        )

    elif ext in [".xlsx", ".xls"]:

        df = pd.read_excel(source_file)

        df.to_csv(
            target_file,
            sep=";",
            decimal=",",
            index=False
        )

    elif ext in [".txt", ".dat"]:

        df = pd.read_csv(source_file)

        df.to_csv(
            target_file,
            sep=";",
            decimal=",",
            index=False
        )

    else:

        raise ValueError(
            f"Format non supporté : {ext}"
        )

    print("Fichier créé :")
    print(target_file)

    return str(target_file)'''