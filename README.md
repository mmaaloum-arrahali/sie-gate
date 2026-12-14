# IP Boussole

Application locale Windows de suivi des procédures fiscales, des échéances et des pièces par exercice. Python 3.10 ou ultérieur est requis. Le point d’entrée utilisateur est LANCER_IPBOX.bat.

## Migration du code

Le dépôt de travail contient le moteur Python dans ipbox, les sources de l’interface dans frontend, les fichiers servis dans static et les outils de construction dans outils. Depuis la racine, exécuter python outils/build_front.py --check pour vérifier la cohérence de l’interface.

La base de travail, les pièces, les fichiers d’import, les résultats OCR et les rapports d’audit sont exclus par le fichier .gitignore. Le déploiement avec un portefeuille existant nécessite la restauration locale de data et des sources privées de seed depuis une sauvegarde autorisée. Les deux référentiels NAF peuvent accompagner le code.

## Avant le premier transfert

Depuis la racine, lancer `python outils/preparer_github.py`. L’inventaire local dans `docs/audit-validation/preparation-github.json` donne les fichiers candidats, les écarts entre la copie de travail et l’index Git, les fichiers encore non suivis et les identifiants de famille à relire. Un fichier déjà indexé malgré les exclusions fait échouer le contrôle. La recherche d’identifiants couvre le format technique `FAM_` suivi de chiffres hexadécimaux. Si la base locale est présente, le contrôle recherche également les libellés de société d’au moins cinq caractères dans le texte des fichiers candidats. Une correspondance peut être fortuite. Les variantes de noms, les commentaires métier et les anciennes versions dans l’index nécessitent une relecture.

Vérifier le front avec `python outils/build_front.py --check`. Les tests JavaScript sous `tests/` utilisent Node.js. La suite Python complète et la recette navigateur utilisent le portefeuille de référence. Les exécuter dans une copie locale isolée avec les sources privées restaurées. Conserver les rapports de recette sous `docs/audit-validation/`. Le lanceur de nettoyage historique traite uniquement le lot décrit dans son manifeste local.

Le code métier et plusieurs tests contiennent encore des cas nominatifs, des identifiants de familles et des exceptions historiques. Examiner en particulier ipbox/identity.py, ipbox/document_intelligence.py, ipbox/analytics.py, les outils de recette et les tests sur dossiers de référence. Examiner aussi les dépendances distribuées avec le projet et leurs notices dans THIRD_PARTY.txt.

Pour préparer le premier commit, inspecter les fichiers candidats avec git status --short --untracked-files=all, sélectionner explicitement les fichiers revus, puis relire git diff --cached. Utiliser un dépôt privé à accès restreint pour toute version contenant des références métier autorisées. Une diffusion publique nécessite une revue de confidentialité et des jeux de tests anonymisés.
