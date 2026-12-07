#!/usr/bin/env bash
#
# Lance l'interface web PiafLVDT dans le navigateur.
#
#   ./lancer_application.sh
#
# Le notebook reste disponible en parallèle : les deux interfaces partagent
# les mêmes modules métier et ne se gênent pas.
#
# L'environnement du projet doit être actif (conda « dendro » ou le venv du
# guide d'installation). On se place dans le dossier de l'application pour
# que Streamlit y trouve son thème, dans .streamlit/config.toml.

set -euo pipefail

cd "$(dirname "$0")/code/application"

if ! python -c "import streamlit" 2>/dev/null; then
    echo "Streamlit n'est pas installé dans l'environnement actif." >&2
    echo "Activez l'environnement du projet, puis :" >&2
    echo "    python -m pip install streamlit plotly" >&2
    exit 1
fi

exec python -m streamlit run app.py "$@"
