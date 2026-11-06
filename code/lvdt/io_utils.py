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


def read_csv_safe(
    filepath,
    **kwargs
):
    """
    Essaie plusieurs encodages.
    """

    encodings = [
        "utf-8",
        "cp1252",
        "latin1",
        "ISO-8859-1"
    ]

    last_error = None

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

        parsed = pd.to_datetime(
            s,
            errors="coerce"
        )

        score = parsed.notna().mean()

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

    print("\n===== DATE DETECTEE =====")
    print("Colonne détectée :", date_col)
    print("Type avant conversion :", df[date_col].dtype)
    print("Premières valeurs :", df[date_col].head().tolist())
    print("=========================\n")

    df[date_col] = pd.to_datetime(
        df[date_col],
        errors="coerce"
    )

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