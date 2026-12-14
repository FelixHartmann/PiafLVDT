import pandas as pd

def write_dict_in_csv(d, col1, col2, file_name):
    # Préparation d'un dictionnaire pour écriture dans un fichier csv
    d_out = {col1: [], col2: []}
    for name, value in d.items():
        d_out[col1].append(name)
        d_out[col2].append(value)
    # Écriture dans un fichier csv
    df = pd.DataFrame(d_out)
    df.to_csv(file_name, sep=';', index=False)