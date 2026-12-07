"""
Une étape par module, dans l'ordre du parcours.

Chaque module expose une fonction `afficher()` sans argument, qui construit
l'étape dans la zone principale. L'état partagé passe par `etat.session()`,
jamais par des arguments : c'est ce qui permet à `app.py` de n'être qu'un
aiguillage.
"""
