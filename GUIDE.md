# SIE Gate — Guide d’utilisation

## Démarrer et mettre à jour

Lancer **LANCER_IPBOX.bat** depuis le dossier extrait. Après cette mise à jour, fermer la console de l’application puis relancer ce fichier pour charger aussi les nouvelles règles de suivi. Attendre la fin d’une analyse en cours avant de fermer la console.

Le lanceur indique les étapes de préparation et de diagnostic. En cas d’échec, il affiche le détail et le journal **data/logs/launcher.log**. Le journal de l’application est **data/logs/startup.log** ; **outils/VERIFIER_APPLICATION.bat** permet un contrôle complémentaire.

Avant le diagnostic, le lanceur vérifie la version du service déjà ouvert et la copie de l’application utilisée. Il réutilise uniquement un service compatible. Si une ancienne console est encore ouverte, il indique son adresse, son identifiant de processus et sa date d’ouverture, puis interrompt le lancement sans ouvrir une seconde instance. Fermer cette ancienne console, puis relancer **LANCER_IPBOX.bat**. Dans RPC et CF/DIC, **Réessayer la recherche** recharge les comparables et les apprentissages sans effacer les critères ; le retour dans la fenêtre déclenche aussi cette reprise après un échec.

## Un suivi centré sur l’IP BOX

Le portefeuille suit uniquement l’IP BOX. Les lignes mixtes IP BOX–CIR/CII restent des sources du dossier IP BOX ; elles ne créent aucun suivi annuel CIR/CII. Lorsqu’un contrôle fiscal couvre aussi le CIR ou le CII, la fiche le mentionne et donne accès à sa source.

Tous les motifs IP BOX restent disponibles : CIR/R&D, NEXUS, originalité, revenus, option, procédure et autres motifs documentés. Mentionner le CIR dans un motif ne retire jamais le dossier IP BOX.

## Trouver et traiter un dossier

La navigation propose **Mon espace** et **Cartographie**. Mon espace donne accès à **Nouveau contrôle fiscal / DIC**, **Préparer une RPC**, **Identifier un SIE** et **Actualiser la dataroom**. **Portefeuille** reste accessible depuis chaque mission ; la recherche globale utilise **Ctrl+K** ou **/**.

Dans Mon espace, **Accueil** présente d’abord les deux parcours CF/DIC et RPC. Le panneau de reprise retrouve les dernières visites, puis les favoris ; à défaut, il indique explicitement une sélection du portefeuille par priorité. Les indicateurs restent en dessous des actions. **Portefeuille** ouvre la recherche et les dossiers ; **Filtres avancés** déplie les critères complémentaires, dont le secteur et la sous-activité. Les critères actifs restent visibles même après repli. **Vue complète** retrouve les vues, regroupements et tris détaillés existants.

Chaque dossier s’ouvre sur **Essentiel** et propose six modules :

| Module | Utilisation |
| --- | --- |
| Essentiel | Situation du dossier et prochaine action. |
| Parcours | Voies procédurales, exercices, étapes et pièces liées. |
| Décisions IP BOX | Positions et montants propres à chaque exercice. |
| Documents d’étape | Pièces, affectations, analyses et suivis originaux. |
| Analyse & motifs | Objections, preuves et propositions de connaissances. |
| Notes et corrections | Informations du dossier, corrections et commentaires. |

Les informations complémentaires se déplient à la demande. Les liens depuis une décision, un motif ou une étape ouvrent directement le module et le complément concernés. **Précédent / Suivant** conserve le module actif et le périmètre consulté ; le retour retrouve l’écran d’origine. Les boutons **Corriger**, **Modifier**, **Ajouter** et **Affecter** restent accessibles au consultant. Après enregistrement, le module contenant la modification se recharge.

## Ajouter des documents et préparer une RPC

Dans RPC et CF/DIC, les menus de recherche proposent les régions, secteurs et codes NAF déjà représentés, avec leur nombre de dossiers distincts. Les suggestions de villes et de SIE portent aussi leur volume. Ces comptes suivent la procédure, l’exercice et les autres critères ; ils ne se limitent pas aux cartes chargées. Les boutons **Ajouter une région**, **Ajouter une ville**, **Ajouter un SIE** et **Rechercher un autre code NAF** donnent accès aux valeurs nouvelles. Une valeur saisie manuellement reste sélectionnée même lorsqu’aucun comparable n’existe encore.

Les codes NAF sont recherchés dans le catalogue officiel de la nomenclature choisie. Une recherche ne modifie pas une fiche existante : **Renseigner / corriger le dossier** ouvre la correction habituelle, avec validation explicite. Pour une nouvelle société CF/DIC, le code peut être renseigné dans les informations complémentaires et est vérifié lors de la création. Les informations facultatives et commentaires se déplient ; les saisies restaurées restent visibles. Dans RPC, **Explorer les connaissances** ou l’étape **Argumenter** ouvre les analyses détaillées, repliées au départ pour alléger le parcours.

Un premier rapprochement du 19 novembre 2026 a renseigné les activités de **98 dossiers**, à partir de leurs SIREN et des données officielles. Les codes décrivent l’unité légale ; ils ne constituent pas une conclusion sur un projet ou un motif de rejet. Les autres dossiers restent à qualifier. Le consultant peut toujours modifier ou retirer une activité ; une correction manuelle n’est pas remplacée par le traitement de rapprochement. Le [rapport de ce premier matching](docs/audit-validation/sector-matching/DELIVERY.md) présente les correspondances et les cas restants.

**Nouveau contrôle fiscal / DIC** permet de choisir ou créer un dossier, préciser les exercices et enregistrer une étape. Les fichiers sélectionnés ou glissés sont ensuite ouverts dans la dataroom complète, avec leur affectation préremplie. Vérifier chaque ligne puis cliquer sur **Importer et analyser**. Les champs restent modifiables avant traitement.

La dataroom conserve l’import PDF, XLSX/XLSM et TSV/TXT, l’affectation individuelle ou groupée, la détection des doublons et la relecture d’analyse. Les fichiers en erreur restent prêts à corriger et renvoyer. Un document déjà présent dans le même dossier peut documenter une autre étape sans être dupliqué.

Le suivi des analyses reste disponible pendant la navigation. Une analyse interrompue propose **Relancer** ; un PDF sans texte exploitable indique une erreur explicite. Les analyses revues humainement sont protégées contre cette relance automatique. Les corrections du consultant restent accessibles depuis le dossier et la relecture documentaire.

**Préparer une RPC** rassemble le contexte dossier/exercice, les pièces et les connaissances existantes. **Outils et analyses détaillés** retrouve les autres analyses. Enregistrer la préparation ne vaut pas dépôt. Les contrôles globaux de **Qualité et validation** sont accessibles aux managers et administrateurs depuis la dataroom.

Les deux chemins commencent par les informations du dossier, nouveau ou existant : société, localisation, activité et exercices. Dès le nom ou le SIREN saisi, une recherche locale vérifie les dossiers existants. **Ouvrir le dossier** rejoint directement son historique ; **Utiliser ce dossier** le sélectionne explicitement dans la préparation en conservant les notes, exercices et fichiers. Les ressemblances de nom restent des suggestions. Une vérification fraîche précède toute création ; un doublon certain est bloqué.

- **CF/DIC** : renseigner le courrier reçu et les questions de l’administration, joindre les pièces de l’échange et préparer la réponse.
- **Préparer une démarche** : choisir **Déposer une réclamation** (RPC) ou **Solliciter l’avis de l’administration** (demande d’avis / rescrit), préciser l’objet et la position à présenter, puis préparer les pièces. L’enregistrement crée une étape de préparation, sans dépôt auprès de l’administration.

Sur ordinateur, le formulaire reste à gauche et les comparables s’actualisent dans le panneau de droite, qui possède son défilement. Sur mobile, **Voir les comparables en direct** rejoint ce panneau. **Dans l’activité** est proposé en priorité, avec **Sur le territoire** et **À l’intersection**. Les deux axes restent disponibles si l’intersection est vide. Le brouillon reste inchangé quand on consulte un comparable.

Le **niveau de pertinence** explique les critères communs, les activités voisines, les différences et les données absentes. La sous-activité NAF exacte est prioritaire ; le même SIE, la ville puis la région affinent le rapprochement. Les autres sous-activités du secteur et les autres SIE de la région restent proposés. Le classement est effectué avant la limitation des cartes et ne prédit pas une décision. La qualité documentaire reste indiquée séparément.

Plusieurs exercices peuvent être enregistrés ensemble. **Exercice pour les comparaisons** permet d’en sélectionner un, ou d’explorer tous les exercices du corpus, sans perdre la liste du dossier. Les apprentissages restent limités au périmètre croisé demandé. Le consultant garde la validation finale et peut corriger les données dans le dossier.

Les comparables sont présentés en **cartes** : territoire en bleu, activité en vert, croisement en violet. Le bandeau rappelle les critères réellement appliqués ; chaque carte montre ses points communs, son territoire, son activité, ses exercices et le consultant connu. **Pièces relues**, **Pièces à relire** et **Pièces à compléter** restent distincts. **Voir les pièces et les motifs** ouvre toutes les références et les corrections disponibles.

Les compteurs documentaires portent sur les dossiers **chargés**, dont le nombre est indiqué. Le total correspondant aux critères reste séparé. Trois cartes ouvrent la lecture ; les autres se déplient. **Charger jusqu’à 50 dossiers** conserve les critères en place. Les apprentissages locaux sont regroupés dans un volet à déplier pour garder le choix du dossier à proximité.

Un filtre procédure/exercice exige un rattachement dans ce même contexte : un contrôle d’une année ne devient pas un comparable d’une autre année parce qu’une RPC existe ailleurs dans le dossier. Une étape saisie par le consultant peut justifier ce rattachement sans constituer une pièce relue. Le résumé DigiBot reprend le périmètre comparé, sans lui attribuer les autres années, les autres procédures ou les interlocuteurs du dossier en préparation.

Les secteurs sont proposés depuis les catalogues NAF même si aucun dossier du portefeuille n’a encore été classé. Une recherche sans correspondance affiche zéro résultat ; elle ne revient pas au portefeuille entier. Les critères de recherche n’enregistrent pas de correction dans le dossier : son activité et sa localisation restent modifiables dans la fiche par le consultant.

Le menu **Région** présente les 18 régions, y compris si les options du serveur sont temporairement absentes. Les deux catalogues NAF sont livrés avec l’interface : leurs listes restent disponibles sans appel au service des catalogues. Si le service encore ouvert ne reconnaît pas les nouveaux filtres, la recherche l’indique au lieu de présenter des résultats non filtrés ; relancer **LANCER_IPBOX.bat** charge la version du service correspondante. **Ctrl+F5** recharge les listes dans une fenêtre déjà ouverte.

## Vérifier une lecture OCR

La lecture analyse les pages une par une, y compris une page scannée au milieu d'un PDF contenant du texte natif. **Lecture des pages** indique la couverture et les pages à vérifier. L'indice de lecture ne remplace pas une validation métier.

Les métadonnées proposent leurs **Passages source** lorsqu'un passage a été retrouvé. Les **Montants détectés** affichent la valeur, l'exercice proposé et la page ; **Qualifier dans le dossier** ouvre les décisions et corrections existantes. Un montant peut rester sans exercice : la date du courrier ou l'historique d'un autre dispositif ne fournit pas son année par défaut. Aucune proposition ne confirme automatiquement un montant ou un motif.

**Relancer la lecture du PDF** est disponible pour une analyse non revue. Enregistrer ses corrections avant de relancer ; la commande se désactive pendant la modification d'un champ. Les analyses et propositions déjà revues humainement sont protégées contre cette relance.

## Naviguer entre plusieurs procédures

Dans **Parcours**, **Choisir mon parcours** permet de filtrer par procédure et exercice, puis de choisir l'instance précise. Plusieurs CF ou RPC restent distincts. Si plusieurs instances correspondent au contexte RPC ou CF, le sélecteur attend le choix du consultant.

**Ouvrir l'étape** rejoint la chronologie existante. **Pièces du parcours** présente les documents rattachés à ses étapes ; **Toutes les pièces du dossier** conserve l'accès à la bibliothèque complète. Le retour aux étapes retrouve la sélection. **Joindre une pièce à l'étape** réutilise le formulaire complet, limité aux exercices et étapes de l'instance choisie.

## Carte et indicateurs

**Secteurs d’activité** présente une carte BI : chaque surface représente le nombre de dossiers du secteur. La légende donne les noms complets et ouvre les dossiers comptés. Les activités non renseignées restent visibles dans **Activité à qualifier** ; le consultant peut les compléter dans la fiche du dossier. Déplier **Activités NAF et répartition régionale** pour retrouver les sous-activités et le croisement région/secteur. Choisir une cellule applique ces deux critères ensemble.

Les filtres **Secteur d’activité** et **Sous-activité NAF** suivent le périmètre de la cartographie. L’export reprend le code NAF, sa version, le secteur, l’activité et les critères appliqués. Le code décrit l’activité de l’entité ; il ne remplace pas une qualification métier de son projet.

Dans **Motifs & objections**, les matrices **Par région** et **Par secteur d’activité** distinguent **Technique**, **Financier** et **Procédural**. Chaque observation documentée appartient à un seul axe. Un dossier peut porter plusieurs observations et apparaître dans plusieurs axes ; les nombres de dossiers ne s’additionnent donc pas entre colonnes. Les observations mixtes ou imprécises restent dans **À qualifier**. Cliquer sur un nombre ouvre les observations exactes, leurs dossiers et leurs pièces. Les autres documents sont signalés comme contexte lorsque le rattachement à une preuve précise n’est pas établi.

**Corriger le motif** permet au consultant de préciser son axe, sans changer son identifiant ni effacer ses faits et références. **Automatique** rétablit le classement issu du contenu. **Lecture visuelle** est disponible dans cet onglet, sous les matrices, et retirée de la vue d’ensemble.

Dans **Cartographie**, la vue d’ensemble présente la carte et les indicateurs. Survoler une région, ou la sélectionner au clavier, affiche ses dossiers, ses montants et sa couverture documentaire. Cliquer ouvre la région.

La carte s’ouvre avec les contours et noms des régions. Les couches **Villes**, **SIE**, **Directions** et **TA / CAA** s’activent séparément, sans changer les filtres ni le cadrage. Les villes ont un point bleu, les SIE un carré vert, les directions un losange ocre et les juridictions un triangle violet. **Régions seules** revient à une lecture sans repères supplémentaires.

La couche **Villes** donne accès aux villes dès la vue France. Leur survol affiche uniquement leurs chiffres propres. Le répertoire permet aussi de trouver un SIE, une direction ou une juridiction. Un clic dans la liste présente les liens et les dossiers en commun ; **Explorer ce périmètre** applique la sélection. Un clic sur un repère de la carte ouvre directement ce périmètre. Choisir une ville sélectionne sa région automatiquement, en conservant l’exercice et les autres critères métier compatibles.

En vue régionale, villes et SIE sont proposés ensemble, sauf choix explicite contraire. Le survol ou la sélection d’un repère met en évidence ses liens. Ces liens décrivent des dossiers en commun et ne déterminent pas une compétence territoriale. Les services sont représentés par un repère de ville, pas par une adresse exacte. Si leur localisation reste incertaine, ils restent accessibles dans le répertoire.

Les filtres communs pilotent la carte, les montants et les frises. Les critères propres à **Décisions annuelles** affinent uniquement cet onglet. Le bandeau de périmètre et de dates a été retiré ; les filtres restent consultables et les exports conservent leurs métadonnées.

Les **Directions** disposent aussi d'un repère régional lorsque leur ville n'est pas renseignée : le losange creux indique un rattachement au territoire, pas une adresse de service. Les entrées sans région restent accessibles dans l'encart **Région à préciser**, sous la carte. Les pointillés relient les régions portant exactement le même libellé de direction dans les dossiers ; ils ne constituent pas un répertoire des compétences officielles. Cliquer sur une direction met en évidence ses liens, sans retirer les autres régions.

## Parcourir les étapes

Dans **Parcours**, **Plan du parcours** organise chaque procédure en phases puis en étapes. Le contrôle fiscal distingue engagement, échanges contradictoires, recours et suites. La RPC distingue préparation, dépôt, instruction et décision. Cliquer sur une étape ouvre son contenu dans la chronologie existante : pièces, commentaires et modification restent au même endroit. Les passages vers une autre procédure restent ceux du dossier. Sur mobile, le plan se déplie à la demande ; le swipe reste disponible.

Dans **Nouveau contrôle fiscal / DIC**, le choix de l'étape est regroupé par phase. **Préparer une RPC** propose les accès **Cadrer**, **Documenter**, **Argumenter** et **Suivre la RPC**, en conservant le contexte du dossier lors du retour.

La **Cartographie des étapes** permet de choisir une voie procédurale à la fois. Les étapes sont numérotées ; plusieurs cartes restent visibles sur ordinateur. Faire glisser horizontalement les étapes sur écran tactile, ou les faire défiler à la souris. Les flèches et le clavier permettent aussi de passer d’une étape à l’autre. **Liste** affiche les étapes ensemble ; **Étapes** rétablit le défilement. Les détails ouverts, liens de pièces et commandes de correction du dossier sont conservés.

**Voie identifiée** compte les dossiers associés à une procédure, avec ou sans jalon observé. **Jalon observé** compte les dossiers ayant une trace de cette étape. Chaque clic ouvre les dossiers comptés. L’ordre des jalons ne constitue pas une suite obligatoire ; l’absence d’une trace ne démontre pas l’absence réelle d’une étape.

Les badges distinguent pièce documentaire, suivi, correction humaine et élément à confirmer. Joindre une pièce au suivi ne transforme pas ce suivi en conclusion validée. Les dates divergentes et les exercices incertains restent signalés.

## Corriger et capitaliser

Une correction humaine conserve la source originale et son historique. Pour les décisions annuelles, renseigner la justification et la référence de pièce ou de suivi. Les montants restent distincts des décisions ; les écarts entre sources doivent être arbitrés.

**Motifs & objections** et les apprentissages utilisent trois familles communes : **Technique**, **Financier** et **Procédural**. R&D et lien dépenses-actif sont rapprochés pour la navigation ; chaque observation, sous-motif et pièce reste consultable séparément. Les justificatifs sont rattachés à leur objet réel ; un objet indéterminé reste à qualifier. Un dossier peut relever de plusieurs familles, sans devenir plusieurs dossiers. Dans **Observations et pièces sources**, déplier le dossier donne accès à toutes ses observations et à leur correction ; la comparaison régionale reste disponible à la demande.

Dans **Préparer une RPC**, les connaissances s’appuient sur les pièces validées et les motifs confirmés. Les fiches filtrées par exercice ou procédure doivent disposer de pièces support correspondant à cette sélection. Une observation isolée ne devient pas une règle générale.

**Corriger ce motif** ouvre son formulaire depuis les apprentissages. Un motif peut être confirmé, remis en brouillon ou écarté. Les analyses se rechargent après correction. Le consultant peut aussi proposer une correction d’une connaissance publiée : une nouvelle proposition conserve les références, puis suit la relecture habituelle avant publication.

## Exporter

**Exporter le périmètre affiché** reprend les filtres, définitions, dates et références disponibles. Le CSV BI contient des lignes financières annuelles : ne pas additionner les totaux de dossier répétés entre exercices. Un périmètre vide conserve ses métadonnées.

Dans **Décisions annuelles**, l’export reprend toutes les décisions filtrées chargées, au-delà des 25 lignes de la page visible. Au-delà de 3 000 décisions chargées, l’interface signale une vue partielle. **À fiabiliser** recoupe plusieurs catégories et ne doit pas être additionné à leurs compteurs. **Rapports complets** porte sur le portefeuille entier.

## Données et vérifications

**data/** contient la base, les documents, les sources et les sauvegardes. Préserver ce dossier lors d’un transfert. Ne pas remplacer une autre installation enrichie sans reprendre ses données.

Les contrôles automatiques et les essais de correction sont exécutés sur des copies isolées. Le nettoyage du périmètre réel dispose d’une sauvegarde et d’un journal ; les pièces et motifs ne sont pas supprimés. Le compte rendu courant figure dans **docs/audit-validation/IPBOX_MODULES.md**.

Les commentaires complémentaires se trouvent dans **Notes et corrections** : les versions redondantes sont regroupées, avec conservation de leurs corrections. Les documents d’étape constituent les pièces à consulter depuis le parcours. Le clic sur une région conserve la carte et zoome sur son contour avec ses villes et KPI.

Sélectionner une région sur la carte, dans le répertoire ou dans le filtre cadre automatiquement sa carte. Un second clic sur cette région la recentre ; **France** permet de revenir à la vue nationale. L'indication du zoom est relative à la vue France.

La carte propose les commandes loupe **+**, **−** et **Recentrer**, en vue région et ville. Le zoom change uniquement le cadrage ; les filtres restent identiques. Une carte agrandie peut être déplacée à la souris. Le bloc au survol utilise un fond clair et les KPI de la carte ne sont plus répétés en tête.
# Activités, exercices et mises à jour des suivis

Dans **Mon espace**, recherchez une activité par son libellé ou son code NAF, puis affinez par **Secteur d’activité** et **Sous-activité / code NAF**. « Activité à renseigner » permet de retrouver les dossiers encore non classés. Aucune activité n’est déduite du nom d’une entreprise.

Dans la fiche d’un dossier, **Renseigner l’activité** / **Modifier l’activité** ouvre le catalogue officiel. Vous pouvez choisir la NAF rév. 2 ou la NAF 2025, sélectionner un secteur, rechercher une sous-activité et corriger le code. La recherche par SIREN exact propose un code ; vérifiez la nomenclature et confirmez avec **Enregistrer**. Une proposition ne modifie jamais automatiquement la fiche. La NAF 2025 entre en vigueur en janvier 2027 ; les deux catalogues restent séparés.

Dans **Cartographie → Décisions annuelles**, une carte rassemble les exercices du même dossier. Dépliez une année pour la qualifier ou ouvrir ses rounds. Les décisions et les montants restent distincts par exercice. Les sociétés homonymes ne sont pas regroupées entre elles.

Dans **Nouveau contrôle fiscal / DIC** ou **Je prépare une RPC**, les repères locaux permettent de consulter les dossiers comparables dès la saisie d’une région, d’une ville ou d’un SIE, y compris avant l’enregistrement d’un nouveau dossier. Le filtre permet de passer d’un périmètre à un autre et de choisir une procédure ou un exercice. Les références de pièces et les motifs validés restent séparés des situations à documenter. **Résumer ces cas avec DigiBot** ouvre une synthèse des cas présentés sans perdre le brouillon. Sans connecteur conversationnel configuré, cette synthèse utilise les références locales et ne constitue pas une analyse des pièces par l’agent.

Avec un profil **administrateur**, ouvrez **Dataroom → Mettre à jour les suivis**. Déposez la nouvelle version ONELAW ou LEYTON, choisissez **Analyser les changements**, examinez les valeurs avant/après, puis **Appliquer cette mise à jour**. Le même classeur peut être synchronisé à nouveau sans créer de doublons. Les identités ambiguës ou les SIREN contradictoires bloquent l’application et doivent être corrigés dans le fichier. Les lignes absentes sont conservées ; les versions précédentes sont historisées.

La mise à jour conserve les corrections humaines, les pièces et leurs rattachements. Les montants automatiques appartenant à la ligne synchronisée sont actualisés ; les montants arbitrés par un consultant ou établis sur pièce restent prioritaires. Un montant non ventilé ou un changement de périmètre annuel demande une revue financière. Les noms des trackers, leurs lignes techniques et les classeurs d’origine sont réservés à l’administrateur ; les pièces documentaires restent consultables par les consultants.

Catalogues : [NAF rév. 2 — INSEE](https://www.insee.fr/fr/information/2120875), [NAF 2025 — INSEE](https://www.insee.fr/fr/information/8617910). Recherche : [API Recherche d’entreprises](https://recherche-entreprises.api.gouv.fr/docs/).

