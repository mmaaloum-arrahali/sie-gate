from __future__ import annotations

import re
from collections import defaultdict
from typing import Any, Dict, Iterable, List

from .canonical import parse_date
from .storage import db

OPEN_STAGES={
    'dic_en_cours','rpc_deposee','instruction','controle_en_cours','proposition_rectification',
    'recours_hierarchique','ta_contentieux','saisine_ta','requete_introductive','memoire_contribuable',
    'memoire_administration','controle_fiscal','audit_start','proposal','suivi','rescrit','rescrit_instruction',
    'cf_rh1','cf_rh2','cf_collection_notice','ordonnance_cloture','audience','caa_filing','caa_memoir'
}
FINAL_STAGES={'clos_accepte','decision','jugement_ta','execution','remboursement','rejet_rpc'}
CONTENTIOUS_STAGES={'ta_contentieux','saisine_ta','requete_introductive','memoire_contribuable','memoire_administration','appel_caa','caa_filing','caa_memoir','ordonnance_cloture','audience','pourvoi_ce'}
FINAL_OUTCOMES={'favorable','favorable_partiel','defavorable'}

RULE_VERSION='2026.10.08-R13'

# Référentiel unique : les écrans, la qualification, l'analyse territoriale et les
# apprentissages doivent consommer les mêmes règles plutôt que redéfinir leurs seuils.
RULE_CATALOG=[
    {'id':'BR01','category':'Identité','rule':'Identité canonique','trigger':'nouveau libellé société','decision':'fusion seulement sur alias validé ou clé forte','validation':'humaine si rapprochement non déterministe','detail':'Un alias validé fusionne vers une entité canonique ; une similarité de nom seule ne fusionne jamais deux sociétés.'},
    {'id':'BR02','category':'Identité','rule':'SIREN et dénomination','trigger':'SIREN déjà connu','decision':'rattacher le libellé comme alias sans renommer automatiquement l’entité','validation':'requise si conflit de dénomination','detail':'Un SIREN commun rattache le libellé à la famille existante mais ne remplace pas silencieusement la dénomination de référence.'},
    {'id':'BR03','category':'Structure','rule':'Groupe économique ≠ intégration fiscale','trigger':'relation entre plusieurs entités','decision':'conserver les entités juridiques séparées et qualifier la nature du lien','validation':'preuve explicite requise pour l’intégration fiscale','detail':'Groupe économique, intégration fiscale et relation mère/filiale sont trois objets différents.'},
    {'id':'BR04','category':'Structure','rule':'Rôles fiscaux et économiques','trigger':'mère / filiale / exploitante / porteuse IP','decision':'afficher séparément porteuse du dossier, redevable IS et entité exploitante/commercialisatrice','validation':'rôle déduit = à confirmer','detail':'Aucun rôle n’est propagé d’une entité à l’autre sans source ; le gain d’IS reste rattaché à l’entité/exercice documenté.'},
    {'id':'BR05','category':'Périmètre','rule':'Autonomie des exercices','trigger':'plusieurs exercices','decision':'calculer statut, procédure et finance exercice par exercice avant agrégation','validation':'aucune propagation inter-exercices','detail':'Un refus, contrôle ou contentieux sur un exercice ne requalifie jamais automatiquement un autre exercice.'},
    {'id':'BR06','category':'Périmètre','rule':'Dispositif fiscal','trigger':'une pièce mentionne plusieurs dispositifs','decision':'ne rattacher un fait à IP BOX que si le dispositif est explicite ou validé','validation':'humaine si ambigu','detail':'Les mentions CIR/CII/JEI ou autres dispositifs restent du contexte et ne deviennent pas un fait IP BOX sans rattachement explicite.'},
    {'id':'BR07','category':'Administration','rule':'Région / SIE / inspecteur historisés','trigger':'plusieurs valeurs administratives','decision':'conserver toutes les valeurs sourcées ; une seule valeur canonique pilote les KPI','validation':'arbitrage si sources fortes concurrentes','detail':'Un ancien SIE ou inspecteur reste visible historiquement sans dupliquer les enjeux financiers.'},
    {'id':'BR08','category':'Procédure','rule':'Instance procédurale distincte','trigger':'DIC, RPC, CF ou contentieux coexistants','decision':'créer des voies séparées par exercice et type de procédure','validation':'ne jamais aplatir en un statut unique','detail':'DIC/RPC, contrôle fiscal et contentieux peuvent coexister ; chacun garde sa propre chronologie.'},
    {'id':'BR09','category':'Procédure','rule':'Étape ouverte ≠ décision','trigger':'demande, échange, PR, observations, recours','decision':'lifecycle en cours','validation':'aucune issue définitive déduite','detail':'Une DIC, RPC déposée, proposition de rectification, observations ou recours ne vaut pas décision définitive.'},
    {'id':'BR10','category':'Procédure','rule':'Position provisoire ≠ issue définitive','trigger':'projet/rejet provisoire/réponse administration non terminale','decision':'conserver la position administrative séparée de l’issue','validation':'document terminal requis pour clôturer','detail':'Un texte défavorable dans une étape provisoire peut qualifier la posture, jamais l’issue finale.'},
    {'id':'BR11','category':'Procédure','rule':'Contentieux ouvert','trigger':'TA/CAA/CE sans jugement terminal','decision':'procédure ouverte et montant potentiellement contesté','validation':'jugement/acte terminal requis pour clôture','detail':'La saisine ou l’instruction contentieuse reste ouverte tant qu’aucun jugement ou acte terminal postérieur n’est documenté.'},
    {'id':'BR12','category':'Procédure','rule':'Chronologie probante','trigger':'faits contradictoires de dates différentes','decision':'à qualité comparable, le fait le plus récent prévaut','validation':'date impossible ou absente = confiance réduite','detail':'Une saisine TA postérieure à un rejet garde la procédure ouverte ; une date incohérente ne peut devenir le dernier jalon.'},
    {'id':'BR13','category':'Procédure','rule':'Transitions cohérentes','trigger':'séquence d’étapes atypique','decision':'signaler régression/saut de phase sans supprimer les faits','validation':'consultant','detail':'Une incohérence de séquence devient une anomalie à revoir, pas une correction automatique du dossier.'},
    {'id':'BR14','category':'Preuve','rule':'Hiérarchie des preuves','trigger':'plusieurs sources pour un même fait','decision':'correction humaine > décision/jugement validé > autre document validé > tracker structuré > finance de rapprochement > texte inféré','validation':'conserver toutes les sources','detail':'La source la plus forte pilote la qualification mais les sources concurrentes restent visibles.'},
    {'id':'BR15','category':'Preuve','rule':'Finalité probante','trigger':'issue favorable/défavorable','decision':'une issue définitive nécessite un acte décisif ou une validation humaine','validation':'obligatoire si issue uniquement inférée du texte','detail':'Les mots « rejet », « acceptation » ou « remboursement » dans une pièce non décisive ne suffisent pas à clôturer le dossier.'},
    {'id':'BR16','category':'Preuve','rule':'Contradictions visibles','trigger':'deux sources fortes incompatibles','decision':'statut = à arbitrer ; aucune fusion silencieuse','validation':'humaine obligatoire','detail':'Un conflit sur SIE, issue, exercice, montant ou identité bloque la publication d’une conclusion automatique.'},
    {'id':'BR17','category':'Documents','rule':'Affectation documentaire','trigger':'import multi-documents','decision':'auto-affectation seulement si dossier + exercice + voie sont suffisamment certains','validation':'sinon file “à affecter”','detail':'Une affectation incertaine ne doit jamais enrichir automatiquement un apprentissage ou une conclusion.'},
    {'id':'BR18','category':'Finance','rule':'Conservation financière','trigger':'toute ligne financière annuelle','decision':'actif + sécurisé + refusé/redressé = total suivi','validation':'écart > 0,01 = anomalie','detail':'Les trois compartiments principaux sont mutuellement exclusifs.'},
    {'id':'BR19','category':'Finance','rule':'Sous-ensembles financiers','trigger':'remboursement ou contestation','decision':'remboursé ⊂ sécurisé ; contesté ⊂ refusé/redressé','validation':'ne jamais additionner comme compartiment principal','detail':'Les sous-ensembles servent à expliquer le portefeuille sans gonfler le total.'},
    {'id':'BR20','category':'Finance','rule':'Montants multi-source','trigger':'même montant/exercice présent dans plusieurs sources','decision':'dédupliquer, neutraliser les valeurs explicitement invalidées, exposer les vrais conflits','validation':'humaine sur conflit réel','detail':'Une période multi-exercices identique à une ventilation annuelle n’est jamais comptée deux fois.'},
    {'id':'BR21','category':'Finance','rule':'Admission partielle','trigger':'issue favorable partielle','decision':'sécurisé = part admise ; solde = adverse seulement si la source l’établit, sinon à qualifier','validation':'montant ventilé requis pour une précision totale','detail':'Une admission partielle ne permet pas d’inventer la ventilation entre part sécurisée et part refusée.'},
    {'id':'BR22','category':'Finance','rule':'Pas de propagation groupe','trigger':'entités d’un même groupe','decision':'aucun montant/statut ne passe d’une entité à l’autre','validation':'agrégation groupe uniquement comme somme de lignes entité/exercice','detail':'Le groupe est une vue de consolidation, pas une unité fiscale implicite.'},
    {'id':'BR23','category':'Qualification','rule':'Garde-fous de complétude','trigger':'score de dossier','decision':'un score ne peut contourner un blocage critique','validation':'pièce probante requise pour “Documenté”','detail':'Exercice, voie, issue et preuve requise sont des portes de passage ; le score seul ne rend jamais un dossier fiable.'},
    {'id':'BR24','category':'Apprentissage','rule':'Indépendance des dossiers','trigger':'motif récurrent','decision':'compter au maximum une fois une famille indépendante par motif','validation':'répétitions dans un même PDF = une seule famille','detail':'La répétition textuelle ou multi-pages ne crée jamais artificiellement une récurrence.'},
    {'id':'BR25','category':'Apprentissage','rule':'Seuils de généralisation','trigger':'conclusion région/SIE/inspecteur','decision':'petits échantillons = descriptif ; généralisation seulement au-delà des seuils et avec décisions documentées','validation':'publication manager','detail':'2 dossiers peuvent établir une récurrence inspecteur, mais pas une pratique générale ; SIE/région exigent davantage de dossiers indépendants.'},
    {'id':'BR26','category':'Apprentissage','rule':'Contre-exemples et contradictions','trigger':'signal d’apprentissage','decision':'réduire la robustesse et afficher les contre-exemples','validation':'aucun apprentissage “fort” si contradictions non résolues','detail':'Un motif récurrent ne devient pas une règle si des cas comparables documentés le contredisent.'},
    {'id':'BR27','category':'Apprentissage','rule':'Validation humaine avant publication','trigger':'candidat d’apprentissage','decision':'détecté → à revoir → validé/rejeté → publié','validation':'manager/admin pour publication','detail':'Le moteur peut proposer et documenter ; il ne publie jamais seul une connaissance.'},
    {'id':'BR28','category':'Apprentissage','rule':'Évolution temporelle','trigger':'posture SIE/inspecteur sur plusieurs années','decision':'comparer les périodes sans fusionner les anciennes et nouvelles postures','validation':'au moins deux périodes documentées','detail':'Une évolution de posture doit être montrée comme changement dans le temps, pas comme caractéristique permanente.'},
    {'id':'BR29','category':'Données','rule':'Dédoublonnage auditable','trigger':'faits strictement identiques','decision':'regrouper seulement dans la vue canonique','validation':'les lignes brutes restent intactes','detail':'Le dédoublonnage améliore la lecture sans supprimer la traçabilité source.'},
    {'id':'BR30','category':'Données','rule':'Absence de donnée ≠ conclusion négative','trigger':'champ manquant / pièce absente','decision':'statut à compléter, jamais défavorable par défaut','validation':'aucune','detail':'Un SIE, inspecteur, montant ou document manquant signale une lacune de données, pas une position de l’administration.'},
    {'id':'BR31','category':'Données','rule':'Suivi prioritaire = vérité opérationnelle','trigger':'nouvel export du tableau de suivi','decision':'dernier jalon, étape en cours et deadline proviennent de la dernière version courante','validation':'le tracker ne devient jamais une preuve juridique décisive','detail':'Le suivi prioritaire commande l’action à date ; les conclusions fiscales continuent de dépendre des pièces et validations probantes.'},
    {'id':'BR32','category':'Données','rule':'Upsert métier sans doublon','trigger':'ligne déjà connue dans un export actualisé','decision':'mettre à jour le même objet logique par dossier + exercices + voie','validation':'création uniquement si aucune identité métier stable ne correspond','detail':'Un changement de numéro de ligne, d’ordre ou de fichier ne crée jamais un nouveau dossier opérationnel.'},
    {'id':'BR33','category':'Données','rule':'Historique non destructif des versions','trigger':'une ligne prioritaire change','decision':'archiver l’ancien snapshot avant mise à jour','validation':'une seule version courante pilote le suivi','detail':'Les anciens jalons restent auditables mais ne concurrencent pas la tâche ou la deadline actuelles.'},
    {'id':'BR34','category':'Échéance','rule':'Impérative ≠ indicative','trigger':'deadline issue du suivi','decision':'conserver la nature de l’échéance et la rendre visible','validation':'aucune conversion automatique','detail':'Une échéance indicative ne doit pas être présentée comme impérative ; une échéance impérative doit rester prioritaire dans la file d’actions.'},
    {'id':'BR35','category':'Procédure','rule':'TA puis CAA sans écrasement','trigger':'appel / RIA / CTX-CAA après jugement TA','decision':'ajouter la voie CAA à la chronologie sans supprimer le TA','validation':'le jugement TA reste un jalon historique distinct','detail':'L’appel est une nouvelle étape contentieuse ; il ne transforme pas rétroactivement les mémoires, audience et jugement de première instance.'},
    {'id':'BR36','category':'Procédure','rule':'Rescrit autonome','trigger':'RESCRIT','decision':'ouvrir une voie RESCRIT distincte de DIC, RPC, contrôle fiscal et contentieux','validation':'aucune issue défavorable n’est inférée de son existence','detail':'Le rescrit est une démarche de sécurisation préalable et conserve sa propre chronologie.'},
    {'id':'BR37','category':'Procédure','rule':'Processus mère multi-exercices','trigger':'mêmes étapes rapprochées sur plusieurs exercices avec même administration/intervenant','decision':'regrouper les exercices sous une même instance procédurale','validation':'les montants et issues restent strictement annuels','detail':'Deux lignes 2019 et 2020 peuvent appartenir au même contrôle fiscal ; elles ne doivent pas devenir deux blocs de procédure si les signaux de campagne convergent.'},
    {'id':'BR38','category':'Procédure','rule':'Contentieux = continuité quand origine identifiable','trigger':'TA/CAA postérieur à une DIC, RPC ou CF portant le même périmètre','decision':'rattacher le contentieux à son processus d’origine dans une chaîne parent → recours','validation':'ne jamais inventer une origine si plusieurs candidats restent équivalents','detail':'Le TA ou la CAA reste une composante analytique distincte mais s’affiche comme la suite du processus administratif qui l’a généré.'},
    {'id':'BR39','category':'Finance','rule':'Regroupement procédural sans fusion financière','trigger':'processus mère couvrant plusieurs exercices','decision':'conserver une ligne financière autonome par exercice','validation':'aucune compensation inter-exercices automatique','detail':'Regrouper 2019–2020 sous un même contrôle ne permet jamais d’additionner, compenser ou propager leurs enjeux, issues ou montants.'},
    {'id':'BR40','category':'Procédure','rule':'Chaîne liée ≠ voies parallèles','trigger':'plusieurs processus sur un même dossier','decision':'présenter dans une même chaîne uniquement les processus reliés par une origine explicable ; garder les autres en parallèle','validation':'relation d’origine obligatoire pour l’affichage lié','detail':'CF → RPC → TA peut être une chaîne ; un rescrit autonome ou une DIC sans lien démontré reste un autre processus.'},
    {'id':'BR41','category':'Gouvernance','rule':'Fusion manuelle gouvernée','trigger':'Manager/Admin identifie un doublon de dossier','decision':'afficher l’impact, choisir un dossier maître, transférer les objets puis supprimer uniquement la coquille source','validation':'confirmation explicite + snapshot base + journal d’audit','detail':'Aucune fusion n’est déclenchée automatiquement par un score de similarité.'},
    {'id':'BR42','category':'Gouvernance','rule':'Conflit financier lors d’une fusion','trigger':'mêmes clés financières avec valeurs différentes dans les deux dossiers','decision':'ne jamais sommer automatiquement ; conserver la valeur du maître par défaut et exposer le conflit','validation':'arbitrage Manager/Admin','detail':'La fusion d’identités ne transforme jamais deux montants concurrents en montant cumulé.'},
    {'id':'BR43','category':'Gouvernance','rule':'Suppression dossier + documents sécurisée','trigger':'suppression définitive par Manager/Admin','decision':'supprimer données propres et fichiers physiques uniquement s’ils ne sont plus référencés ailleurs','validation':'confirmation nominative + snapshot base + journal d’audit','detail':'Un fichier partagé par plusieurs objets ou situé hors du répertoire documentaire applicatif n’est jamais effacé silencieusement.'},
    {'id':'BR44','category':'Gouvernance','rule':'Radar de doublons explicable','trigger':'recherche de dossiers potentiellement dupliqués','decision':'classer les candidats par signaux explicables (SIREN, nom, exercices, SIE, inspecteur) sans exécuter de fusion','validation':'décision humaine obligatoire','detail':'Le score sert à prioriser la revue et doit toujours afficher les signaux qui le composent.'},
    {'id':'BR45','category':'Périmètre','rule':'Couverture annuelle non régressive','trigger':'un exercice existe dans une source canonique, un parcours ou la finance','decision':'maintenir cet exercice visible dans la fiche même si aucun suivi prioritaire courant ne le mentionne','validation':'écart de couverture = anomalie applicative bloquante au vérificateur','detail':'Une mise à jour du tableau de suivi ne peut jamais faire disparaître un exercice historique du dossier.'},
    {'id':'BR46','category':'Robustesse','rule':'Enrichissement secondaire non bloquant','trigger':'échec d’une analyse complémentaire du workspace','decision':'charger le cœur du dossier et signaler uniquement la brique indisponible','validation':'le parcours, les sources et la couverture annuelle restent accessibles','detail':'Une analyse territoriale, un playbook ou une lecture documentaire ne doit jamais transformer tout le dossier en écran de chargement impossible.'},
    {'id':'BR47','category':'Gouvernance','rule':'Fusion manuelle accessible','trigger':'Manager/Admin connaît un doublon non remonté par le radar','decision':'autoriser la recherche explicite de n’importe quel autre dossier puis imposer comparaison, choix du maître et confirmation','validation':'aucune fusion directe depuis la recherche','detail':'Le radar aide à détecter ; il ne limite pas les possibilités de consolidation contrôlée.'},
    {'id':'BR48','category':'Données','rule':'Commentaire opérationnel structuré sans surinterprétation','trigger':'texte libre du suivi Excel/TXT','decision':'extraire jalon, action, attente et pièce mentionnée tout en conservant le texte source','validation':'un commentaire ne devient jamais une preuve fiscale ou juridique','detail':'La structuration sert au suivi opérationnel ; les conclusions de fond restent fondées sur les pièces validées.'},
    {'id':'BR49','category':'Données','rule':'Étape en cours prioritaire','trigger':'étape courante/deadline explicite dans le suivi prioritaire','decision':'la faire remonter avant les actions déduites de commentaires anciens','validation':'la source prioritaire courante prévaut pour l’action à date','detail':'Une action textuelle historique ne doit jamais masquer la tâche courante du tableau actualisé.'},
    {'id':'BR50','category':'Qualité','rule':'Date malformée = anomalie visible','trigger':'date impossible, année tronquée ou séparateurs incohérents dans un commentaire','decision':'signaler la ligne à revoir sans corriger silencieusement la date','validation':'correction utilisateur ou pièce source','detail':'Une date ambiguë ne peut pas devenir le dernier jalon ni influer sur la chronologie sans validation.'},
    {'id':'BR51','category':'Administration','rule':'Compétence SIE via référentiel DILA','trigger':'recherche adresse/code postal','decision':'résoudre commune/code INSEE puis interroger l’API officielle de compétence géographique avec le type de service SIE ; la recherche par proximité n’est qu’un repli explicitement étiqueté','validation':'aucun écrasement automatique du SIE canonique du dossier ; confirmation utilisateur/pièce requise pour modifier le dossier','detail':'La compétence géographique officielle et la proximité sont deux niveaux de preuve différents et ne doivent jamais être confondus.'},
    {'id':'BR52','category':'Cartographie','rule':'Carte SIE sans double compte financier','trigger':'plusieurs SIE historiques associés à une même famille','decision':'afficher les associations historiques mais attribuer l’enjeu au SIE canonique uniquement','validation':'mêmes règles de conservation financière que la BI','detail':'La dispersion géographique ne doit jamais dupliquer l’enjeu d’un dossier entre plusieurs points.'},
    {'id':'BR53','category':'Cartographie','rule':'Précision géographique explicitée','trigger':'SIE sans adresse ou ville exploitable','decision':'utiliser au maximum une position régionale approximative et l’étiqueter comme telle','validation':'adresse/ville officielle nécessaire pour une précision supérieure','detail':'Un point approximatif sert à la navigation visuelle et ne doit jamais être présenté comme l’adresse exacte du service.'},
    {'id':'BR54','category':'Données','rule':'Acte procédural prioritaire sur la catégorie opérationnelle','trigger':'une ligne de commentaire contient à la fois un acte fiscal/contentieux et un vocabulaire générique de suivi','decision':'conserver l’acte procédural comme jalon principal et utiliser réunion/envoi/revue/attente uniquement comme méta-catégorie','validation':'la taxonomie opérationnelle ne réécrit jamais la nature juridique du jalon','detail':'Ex. une OC envoyée reste une observation du contribuable, même si la ligne contient aussi « envoi au client ».'},
    {'id':'BR55','category':'Cartographie','rule':'Filtre SIE = focus cartographique','trigger':'sélection ou clic sur un SIE','decision':'centrer la carte sur le SIE sélectionné et conserver les SIE proches comme contexte de dispersion','validation':'le SIE sélectionné est visuellement distinct et le périmètre financier ne change que selon les filtres actifs','detail':'Le zoom sert à se situer et à comparer le voisinage, pas à déduire une compétence par distance.'},
    {'id':'BR56','category':'BI','rule':'Agrégat financier traçable','trigger':'clic sur enjeu suivi, défavorable ou sécurisé dans une vue Région/SIE/Inspecteur','decision':'ouvrir la décomposition par dossiers avec montant et exercices avant tout accès au détail','validation':'la somme de la décomposition reste cohérente avec le KPI du périmètre','detail':'Un KPI ne doit jamais être une valeur terminale non explicable.'},
    {'id':'BR57','category':'BI','rule':'Acteur cliquable et navigable','trigger':'SIE, inspecteur ou région affiché dans un détail territorial','decision':'rendre l’acteur cliquable ; un SIE propose directement la localisation cartographique, un inspecteur ouvre son périmètre dossiers/pièces','validation':'aucun libellé d’acteur affiché comme simple texte lorsqu’un drill-down existe','detail':'La BI doit permettre de descendre de Région → SIE/Inspecteur → dossiers → pièces sans rupture de contexte.'},
    {'id':'BR58','category':'Cartographie','rule':'Zoom territorial dans une carte unique','trigger':'clic Région, Ville ou SIE depuis la Carte & BI','decision':'transformer la carte principale en zoom territorial au même emplacement au lieu d’ajouter une seconde carte plus bas','validation':'retour France explicite et contexte de région conservé','detail':'La navigation géographique reste dans un même espace visuel : France → Région → Ville/SIE.'},
    {'id':'BR59','category':'BI','rule':'Filtres territoriaux hiérarchiques synchronisés','trigger':'modification Région, Ville ou SIE','decision':'synchroniser carte, KPI, dossiers et listes ; le changement d’un parent réinitialise les descendants incompatibles','validation':'Région → Ville → SIE utilise le même ensemble canonique de familles','detail':'Un filtre de ville ou SIE ne doit jamais afficher des KPI calculés sur un périmètre régional plus large.'},
    {'id':'BR60','category':'Suivi','rule':'Alerte opérationnelle décomposable','trigger':'clic sur une alerte issue du suivi structuré','decision':'afficher la décomposition par région, SIE et dossier puis permettre l’ouverture du dossier source','validation':'les compteurs et le détail reposent sur les mêmes faits structurés dédupliqués','detail':'Aucun compteur d’alerte ne doit être terminal ou non explicable ; le commentaire source reste traçable.'},
    {'id':'BR61','category':'UX','rule':'Langage territorial homogène','trigger':'navigation Région, Ville ou SIE','decision':'utiliser le même composant visuel et les mêmes KPI à chaque niveau territorial','validation':'dossier, enjeu suivi, défavorable, sécurisé et couverture documentaire sont présentés avec la même structure','detail':'Changer de granularité territoriale ne doit pas donner l’impression de changer d’application ou de logique de lecture.'},
    {'id':'BR62','category':'Finance','rule':'Ventilation annuelle sans duplication','trigger':'affichage détaillé des chiffres BI','decision':'ventiler les montants à partir des lignes financières annuelles canoniques du périmètre exact','validation':'la somme annuelle de l’enjeu suivi se réconcilie avec le KPI courant','detail':'Un dossier multi-exercices ne peut pas voir son montant global recopié artificiellement sur chaque exercice.'},
    {'id':'BR63','category':'BI','rule':'Chiffre synthétique accompagné de sa composition','trigger':'affichage d’un KPI financier','decision':'montrer montant exact, part du total, nombre de dossiers concernés et accès au détail lorsque disponible','validation':'les chiffres affichés sont recalculés sur les filtres actifs','detail':'La BI doit permettre de comprendre immédiatement la taille, le poids et la composition d’un indicateur sans ouvrir plusieurs écrans.'},
    {'id':'BR64','category':'UX','rule':'Composant territorial strictement unique','trigger':'affichage Région, Ville ou SIE sous la carte','decision':'rendre les trois niveaux avec le même composant, les mêmes dimensions et les mêmes KPI','validation':'aucun style spécifique Ville/SIE ne change la forme ou la hiérarchie visuelle','detail':'La différence de granularité est portée par le libellé du niveau, jamais par une nouvelle interface.'},
    {'id':'BR65','category':'Données','rule':'Dates courtes valides normalisées','trigger':'date de suivi au format jj/mm/aa ou jj.mm.aa','decision':'normaliser en AAAA-MM-JJ si jour/mois/année sont valides','validation':'une suite d’exercices 20/21/22 ne doit jamais être lue comme une date','detail':'Les dates courtes courantes du tracker ne doivent pas alimenter artificiellement la file des anomalies.'},
    {'id':'BR66','category':'Données','rule':'Anomalie de date restrictive','trigger':'token de date réellement malformé','decision':'signaler uniquement les formes impossibles ou ambiguës sans correction silencieuse','validation':'27/041/2026, 15//06/2026 ou année à trois chiffres restent à revoir','detail':'Une alerte de qualité doit signaler une vraie anomalie, pas une convention de saisie acceptable.'},
    {'id':'BR67','category':'Suivi','rule':'Nature du commentaire avant chronologie','trigger':'ligne libre du suivi','decision':'qualifier d’abord acte procédural, action, attente, pièce, décision, vigilance ou contexte avant de décider s’il s’agit d’un jalon','validation':'la présence d’une date seule ne suffit pas à créer un acte juridique','detail':'Le moteur doit préserver la nature métier du texte avant toute construction de timeline.'},
    {'id':'BR68','category':'Suivi','rule':'Pièce manquante ≠ pièce reçue à vérifier','trigger':'commentaire documentaire','decision':'séparer besoin de collecte et revue d’une pièce déjà reçue','validation':'« reçu ... à vérifier » n’alimente pas le compteur des pièces manquantes','detail':'Le plan d’action doit distinguer collecte, revue et validation documentaire.'},
    {'id':'BR69','category':'Suivi','rule':'Dédoublonnage sémantique des commentaires','trigger':'même fait répété sur plusieurs exercices ou sources courantes','decision':'regrouper les occurrences sans supprimer les exercices ni la trace source','validation':'les compteurs d’alertes et de jalons reposent sur les faits dédupliqués','detail':'Une répétition du même événement dans deux lignes multi-exercices ne doit pas doubler artificiellement les alertes.'},
    {'id':'BR70','category':'Suivi','rule':'Étape structurée prioritaire sur commentaire libre','trigger':'une action apparaît dans les commentaires alors qu’une étape courante existe dans le suivi structuré','decision':'l’étape structurée reste la seule situation opérationnelle certaine ; le commentaire devient un signal à confirmer','validation':'aucun texte libre ne crée une seconde étape courante concurrente','detail':'Le commentaire enrichit le suivi mais ne remplace jamais l’étape courante issue de la colonne source du tableau prioritaire.'},
    {'id':'BR71','category':'Suivi','rule':'Instruction historique neutralisée par progression','trigger':'un ancien « à faire », attente ou besoin documentaire est suivi d’étapes ultérieures','decision':'conserver le texte en historique et le retirer des alertes ouvertes','validation':'raison de neutralisation et étape postérieure restent traçables','detail':'Une instruction de 2024/2025 ne doit pas apparaître comme action actuelle si la chronologie démontre que le dossier a progressé.'},
    {'id':'BR72','category':'Chronologie','rule':'Date planifiée ≠ date de réalisation','trigger':'prochain RDV, clôture fixée, échéance ou événement futur mentionné avec une date','decision':'stocker la date comme borne planifiée sans la présenter comme jalon réalisé','validation':'une date de réception/acte distincte garde la priorité comme date d’observation','detail':'« RDV fixé au 22/10 » et « RDV tenu le 22/10 » sont deux faits différents.'},
    {'id':'BR73','category':'Données','rule':'Date préfixe indissociable de son acte','trigger':'forme « 18/12/2024 - rejet ... »','decision':'conserver date et acte dans le même fait lors du découpage du commentaire','validation':'aucun jalon « date seule » créé par un séparateur typographique','detail':'Le nettoyage du texte ne doit pas fabriquer un faux événement à partir de la date seule.'},
    {'id':'BR74','category':'Données','rule':'LASTDATE multiligne conservé ligne par ligne','trigger':'champ dernier jalon contenant plusieurs lignes','decision':'parser chaque ligne séparément et dédupliquer ensuite','validation':'ne jamais fusionner artificiellement une demande de pièces et un mémoire, une audience ou une autre étape','detail':'Le champ LASTDATE peut contenir plusieurs faits hérités du tableur ; ils restent distincts.'},
    {'id':'BR75','category':'Suivi','rule':'Action exécutée ≠ action à faire','trigger':'mail envoyé, dépôt, transmission ou réception contenant aussi un verbe comme demander/communiquer','decision':'classer comme fait réalisé, pas comme action ouverte','validation':'les verbes d’exécution priment sur les mots génériques de demande','detail':'« Mail envoyé pour demander… » matérialise un envoi déjà fait ; il ne doit pas rester dans la file des actions.'},
    {'id':'BR76','category':'UX','rule':'Région sélectionnée = périmètre exclusif','trigger':'clic sur une région','decision':'masquer les autres régions des blocs de composition et n’afficher que les unités du périmètre actif','validation':'aucune carte à zéro d’une autre région ne subsiste dans le niveau Région','detail':'Après sélection d’une région, la BI doit lire sa composition interne et non répéter la France avec des zéros.'},
    {'id':'BR77','category':'Cartographie','rule':'Composition régionale par blocs de villes','trigger':'région sélectionnée','decision':'remplacer la dispersion de points par une composition exhaustive des villes puis des SIE dans le même espace','validation':'toutes les villes canoniques du filtre sont visibles et cliquables','detail':'La carte devient un navigateur territorial : France → blocs villes → blocs SIE, sans seconde interface sous la carte.'},
    {'id':'BR78','category':'Administration','rule':'Direction de contrôle explicitement sourcée','trigger':'champ administration mentionnant DIRCOFI/DSCF/DCF/DVNI/PCE/brigade','decision':'normaliser la direction et conserver l’unité/brigade séparément','validation':'un SIE ordinaire ne devient jamais une direction de contrôle','detail':'La normalisation rapproche les variantes textuelles sans inventer une compétence administrative.'},
    {'id':'BR79','category':'Contentieux','rule':'Juridiction explicite ou à qualifier','trigger':'TA/CAA dans le suivi contentieux','decision':'normaliser uniquement une juridiction explicitement nommée ; si un appel CAA existe sans cour nommée, afficher « CAA · juridiction à qualifier »','validation':'aucune CAA n’est déduite du seul TA de première instance','detail':'Le moteur conserve la chaîne TA → CAA sans inférer automatiquement la juridiction d’appel.'},
    {'id':'BR80','category':'Finance','rule':'Acteurs historiques sans double compte financier','trigger':'un dossier a connu plusieurs directions ou juridictions','decision':'conserver toutes les associations historiques mais attribuer l’enjeu au périmètre canonique courant pour les agrégats','validation':'une même ligne financière n’est jamais additionnée dans deux acteurs historiques','detail':'Les vues acteur peuvent documenter l’historique sans gonfler les montants du portefeuille.'},
    {'id':'BR81','category':'BI','rule':'Filtres administration et juridiction synchronisés','trigger':'sélection Direction de contrôle ou Tribunal/CAA','decision':'recalculer dossiers, KPI, exercices, alertes et blocs territoriaux sur le même ensemble de familles','validation':'le filtre actif est visible et réversible sans perte du contexte Région/Ville/SIE','detail':'Les directions et juridictions deviennent des dimensions analytiques de premier rang, pas des libellés isolés.'},
    {'id':'BR82','category':'Document','rule':'Date du document distincte des exercices fiscaux','trigger':'courrier daté et exercices fiscaux différents','decision':'extraire les exercices depuis le périmètre fiscal explicite et conserver la date de courrier séparément','validation':'la seule année de réception/édition ne peut pas devenir exercice fiscal sans contexte fiscal','detail':'Un rejet daté de 2024 peut concerner les exercices 2020, 2021 et 2022.'},
    {'id':'BR83','category':'Administration','rule':'En-tête DGFiP générique exclu du service opérationnel','trigger':'entête « Direction générale des Finances publiques » avec adresse postale','decision':'ne pas qualifier ce bloc comme SIE/direction ; rechercher une unité explicite (DDFIP, DRFIP, DIRCOFI, brigade, SIE...)','validation':'aucune adresse CEDEX générique n’est promue comme direction de contrôle','detail':'Le moteur préfère une absence à confirmer à un faux rattachement administratif.'},
    {'id':'BR84','category':'Document','rule':'Étape documentaire canonique et sélectionnable','trigger':'analyse d’une pièce fiscale','decision':'proposer une étape du référentiel procédural sous forme de liste déroulante modifiable','validation':'aucun code technique brut ne doit être présenté comme choix utilisateur','detail':'Le consultant peut corriger immédiatement RPC, DIC, CF, TA/CAA, rescrit et leurs rounds.'},
    {'id':'BR85','category':'Apprentissage','rule':'Motif défavorable obligatoirement sourcé','trigger':'motif de rejet/rectification proposé ou ajouté','decision':'exiger une page et un passage précis du document avant confirmation','validation':'le passage doit être rapprochable du texte de la page ; doctrine neutre et boilerplate conditionnel exclus','detail':'Un motif ne devient jamais un apprentissage sur la seule présence de mots-clés.'},
    {'id':'BR86','category':'Apprentissage','rule':'Passage alternatif et motif personnalisé','trigger':'proposition documentaire incomplète ou mal ciblée','decision':'permettre au reviewer de rechercher un autre passage et de choisir « Autre motif » avec libellé personnalisé','validation':'la source originale, la page et le choix humain restent traçables','detail':'Le corpus peut s’enrichir de nouveaux motifs sans forcer les dossiers dans une taxonomie figée.'},
    {'id':'BR87','category':'Finance','rule':'Rejet RPC distinct du redressement','trigger':'décision défavorable sur réclamation contentieuse','decision':'qualifier l’enjeu comme gain/restitution non obtenu(e), sans décaissement créé par le rejet','validation':'ne jamais alimenter automatiquement « redressé » depuis un rejet RPC','detail':'La RPC porte sur une créance/restitution revendiquée ; son rejet n’est pas, par lui-même, un rappel d’impôt à payer.'},
    {'id':'BR88','category':'Finance','rule':'CF/DIC = exposition de redressement à qualifier','trigger':'contrôle fiscal ou DIC hors rejet RPC','decision':'distinguer risque de redressement, redressement proposé/maintenu et mise en recouvrement ; isoler pénalités/intérêts lorsqu’ils sont mentionnés','validation':'aucun décaissement n’est présumé avant matérialisation de la créance fiscale','detail':'PR/ROC/RH décrivent une exposition ; AMR/mise en demeure matérialisent un niveau plus avancé.'},
    {'id':'BR89','category':'Documentation','rule':'Chaque itération documentable','trigger':'jalon réel ou étape synthétique du parcours','decision':'proposer « Ajouter un document » et rattacher la pièce au round correspondant','validation':'les étapes issues du suivi restent identifiées comme à confirmer tant qu’aucune pièce n’est rattachée','detail':'La documentation complète progressivement la chronologie sans supprimer les repères opérationnels.'},
    {'id':'BR90','category':'Qualité des données','rule':'Compteur de couverture actionnable','trigger':'une dimension territoriale ou administrative est incomplète','decision':'le compteur x/n ouvre prioritairement les dossiers manquants et permet leur qualification humaine','validation':'une valeur saisie par l’utilisateur est conservée comme correction explicite et ne modifie pas la source brute','detail':'Un indicateur de qualité doit conduire directement au dossier qui empêche d’atteindre n/n.'},
    {'id':'BR91','category':'UX','rule':'Rendu asynchrone non bloquant','trigger':'navigation pendant une requête secondaire encore en cours','decision':'ignorer le rendu devenu obsolète et ne jamais remplacer le nouvel écran par une erreur provenant de l’ancien','validation':'les modules secondaires vérifient la présence de leur cible DOM avant écriture','detail':'Une réponse tardive de qualité, carte ou analyse ne doit jamais casser la navigation courante.'},
    {'id':'BR92','category':'BI','rule':'Drill-down financier = périmètre BI exact','trigger':'clic sur un KPI financier depuis Carte & BI','decision':'transmettre l’ensemble exact des dossiers filtrés, ainsi que l’exercice actif, au détail financier','validation':'le total du détail doit se réconcilier avec le KPI cliqué avant affichage','detail':'Un KPI Ville, SIE, Inspecteur, Direction ou Tribunal ne peut jamais ouvrir par défaut le total de la Région parente.'},
    {'id':'BR93','category':'UX','rule':'Étape en cours comme libellé canonique','trigger':'affichage du suivi opérationnel','decision':'présenter la situation courante comme une étape en cours ; réserver le vocabulaire d’action à une vraie étape suivante','validation':'les libellés source peuvent rester historisés mais ne sont pas repris tels quels dans l’IHM','detail':'L’application suit des procédures fiscales et contentieuses ; elle ne doit pas donner l’impression d’être un gestionnaire de tâches avocat.'},
    {'id':'BR94','category':'Administration','rule':'Direction de contrôle ≠ SIE','trigger':'DVNI/DIRCOFI/DSCF/DCF/DRFIP/DDFIP/brigade détecté dans un champ service','decision':'retirer de la dimension SIE et classer dans Direction de contrôle lorsque le libellé le permet','validation':'aucune direction nationale/régionale ne peut apparaître comme SIE','detail':'La donnée brute reste conservée ; seule la dimension analytique est corrigée.'},
    {'id':'BR95','category':'Administration','rule':'SIE proposé, jamais imposé','trigger':'SIE absent et adresse/ville/code postal disponible','decision':'proposer le SIE compétent DILA ou, à défaut, les SIE proches','validation':'confirmation humaine obligatoire avant enregistrement','detail':'La proximité géographique n’est jamais assimilée automatiquement à une compétence territoriale.'},
    {'id':'BR96','category':'Gouvernance','rule':'Export filtré réutilisable','trigger':'utilisateur exporte depuis Carte & BI','decision':'exporter uniquement le périmètre filtré avec corrections manuelles et lignes financières annuelles','validation':'les filtres actifs sont appliqués à l’export','detail':'Un export gouvernance séparé conserve les corrections humaines et les données financières pour archivage/reprise.'},
    {'id':'BR97','category':'Finance','rule':'Nature de l’enjeu explicite','trigger':'un montant IP BOX est affiché','decision':'distinguer résultat IP BOX contesté/suivi et enjeu de gain d’IS','validation':'les deux natures ne sont jamais présentées comme interchangeables','detail':'Le résultat IP BOX est une base/résultat fiscal ; le gain d’IS est le bénéfice ou l’exposition d’impôt associé.'},
]

# Qualité des sources : cette table est utilisée par les règles exécutables et documente
# explicitement ce qu’une source peut ou ne peut pas prouver.
EVIDENCE_POLICY={
    'human_correction': {'rank':100,'decisive':True,'learning':True,'label':'Correction humaine validée'},
    'human_validated': {'rank':98,'decisive':True,'learning':True,'label':'Analyse humaine validée'},
    'decision_judiciaire': {'rank':96,'decisive':True,'learning':True,'label':'Décision juridictionnelle validée'},
    'decision_admin': {'rank':94,'decisive':True,'learning':True,'label':'Décision administrative validée'},
    'human_validated_document': {'rank':92,'decisive':True,'learning':True,'label':'Document validé par un consultant'},
    'administration': {'rank':82,'decisive':False,'learning':True,'label':'Document administratif'},
    'procedure_admin': {'rank':72,'decisive':False,'learning':False,'label':'Acte procédural administratif'},
    'taxpayer_submission': {'rank':62,'decisive':False,'learning':False,'label':'Position du contribuable'},
    'tracker_curated': {'rank':58,'decisive':False,'learning':False,'label':'Suivi structuré revu'},
    'tracker_financial_curated': {'rank':54,'decisive':False,'learning':False,'label':'Suivi financier structuré'},
    'tracker_operational_priority': {'rank':60,'decisive':False,'learning':False,'label':'Suivi opérationnel prioritaire'},
    'tracker_operational': {'rank':50,'decisive':False,'learning':False,'label':'Suivi opérationnel'},
    'imported_unreviewed': {'rank':25,'decisive':False,'learning':False,'label':'Import non revu'},
    'heuristic': {'rank':10,'decisive':False,'learning':False,'label':'Inférence automatique'},
    'unknown': {'rank':0,'decisive':False,'learning':False,'label':'Source à qualifier'},
}

ACTOR_THRESHOLDS={
    'inspector': {'recurrence':2,'generalize':3,'decision_docs':2,'coverage':60},
    'sie': {'recurrence':2,'generalize':4,'decision_docs':2,'coverage':55},
    'region': {'recurrence':3,'generalize':6,'decision_docs':3,'coverage':50},
    'control_direction': {'recurrence':2,'generalize':5,'decision_docs':2,'coverage':50},
    'tribunal': {'recurrence':2,'generalize':5,'decision_docs':2,'coverage':55},
}


def evidence_profile(source_quality='', *, manual=False)->Dict[str,Any]:
    if manual:
        return dict(EVIDENCE_POLICY['human_correction'])
    q=str(source_quality or '').strip().lower()
    return dict(EVIDENCE_POLICY.get(q,EVIDENCE_POLICY['unknown']))


def actor_robustness(kind: str, families: int, documented_families: int=0, decision_documents: int=0, contradictions: int=0)->Dict[str,Any]:
    kind=kind if kind in ACTOR_THRESHOLDS else 'region'
    t=ACTOR_THRESHOLDS[kind]
    n=max(0,int(families or 0)); documented=max(0,int(documented_families or 0)); decisions=max(0,int(decision_documents or 0))
    coverage=round(100*documented/max(1,n)) if n else 0
    if n < t['recurrence']:
        level='cas_isole'; label='Cas documenté isolé'; can_generalize=False
    elif n < t['generalize']:
        level='recurrence'; label='Récurrence documentée'; can_generalize=False
    elif decisions < t['decision_docs'] or coverage < t['coverage'] or contradictions:
        level='signal_consolide'; label='Signal consolidé à confirmer'; can_generalize=False
    else:
        level='tendance_documentee'; label='Tendance documentée'; can_generalize=True
    return {
        'level':level,'label':label,'can_generalize':can_generalize,'families':n,
        'documented_families':documented,'decision_documents':decisions,'coverage':coverage,
        'thresholds':dict(t),'contradictions':int(contradictions or 0),
        'publication_requires_manager':True,
    }


def learning_publishability(scope_type: str, support_families: int, scope_families: int, decision_documents: int=0, contradictions: int=0, validated_human=False)->Dict[str,Any]:
    """Retourne le niveau autorisé d'une connaissance, jamais une probabilité fiscale."""
    kind={'inspector':'inspector','sie':'sie','service':'sie','region':'region'}.get(scope_type,'region')
    r=actor_robustness(kind,scope_families,scope_families,decision_documents,contradictions)
    support=max(0,int(support_families or 0))
    ratio=support/max(1,int(scope_families or 0))
    publish=bool(validated_human and r['can_generalize'] and support>=r['thresholds']['recurrence'] and contradictions==0)
    return {
        **r,'support_families':support,'support_ratio':round(ratio,4),'publishable':publish,
        'status':'publiable' if publish else ('validation_manager_requise' if r['can_generalize'] else 'descriptif_uniquement'),
    }


def document_assignment_policy(confidence: float=0.0, *, has_family=True, has_year=True, has_procedure=True, conflicting=False)->Dict[str,Any]:
    c=max(0.0,min(1.0,float(confidence or 0.0)))
    complete=bool(has_family and has_year and has_procedure)
    automatic=bool(c>=0.86 and complete and not conflicting)
    return {
        'automatic':automatic,
        'status':'automatic' if automatic else 'review_required',
        'confidence':round(c,3),
        'reason':('affectation suffisamment certaine' if automatic else 'affectation à confirmer par un consultant'),
    }



def _years(v: Any)->List[str]:
    return sorted(set(re.findall(r'(?<!\d)(20\d{2})(?!\d)',str(v or ''))))


def _date(v: Any)->str:
    return parse_date(v) or ''


def _state_from_fact(stage='',outcome='',procedure='',financial_status='', *, source='unknown', source_rank=0, fact_date='')->Dict[str,Any]:
    """Classify the *procedural* meaning of one fact.

    ``financial_status`` is accepted for backward compatibility but intentionally does not close
    the procedure.  Financial closure is handled by :func:`_financial_state_from_line`.
    """
    s=str(stage or '').strip().lower(); o=str(outcome or '').strip().lower(); p=str(procedure or '').strip().lower()
    base={'source':source,'source_rank':int(source_rank or 0),'date':_date(fact_date),'stage':s or 'suivi','procedure':p or 'non_qualifie'}

    # Litigation is open unless the same fact is explicitly a terminal judgment/decision.
    if s in CONTENTIOUS_STAGES or p=='contentieux' or o=='contentieux':
        if s in {'jugement_ta','decision'} and o in FINAL_OUTCOMES:
            return {**base,'kind':'closed','outcome':o,'terminal':True}
        return {**base,'kind':'open','outcome':'contentieux','terminal':False}

    # Explicit non-final procedural steps remain open even if the text/outcome elsewhere is adverse.
    if s in OPEN_STAGES or o=='en_cours':
        return {**base,'kind':'open','outcome':'en_cours','terminal':False}

    if s in FINAL_STAGES and o in FINAL_OUTCOMES:
        return {**base,'kind':'closed','outcome':o,'terminal':True}
    if o in FINAL_OUTCOMES:
        # Final outcome without an explicit terminal stage is usable but weaker.
        return {**base,'kind':'closed','outcome':o,'terminal':False}
    return {**base,'kind':'unknown','outcome':'non_qualifie','terminal':False}


def _financial_state_from_line(r: Dict[str,Any])->Dict[str,Any]:
    fs=str(r.get('financial_status') or '').strip().lower()
    o=str(r.get('issue_outcome') or '').strip().lower()
    if 'cloture_favorable' in fs or 'clôture_favorable' in fs or o=='favorable':
        return {'kind':'secured','outcome':'favorable','source':'finance'}
    if 'cloture_defavorable' in fs or 'clôture_defavorable' in fs or o=='defavorable':
        return {'kind':'adverse','outcome':'defavorable','source':'finance'}
    if o=='favorable_partiel':
        return {'kind':'secured','outcome':'favorable_partiel','source':'finance'}
    if o=='contentieux':
        return {'kind':'adverse','outcome':'contentieux','source':'finance'}
    # A tracked amount with no terminal qualification is active/monitoring.
    return {'kind':'active','outcome':'en_cours','source':'finance'}


def _pick_procedure_state(facts: Iterable[Dict[str,Any]])->Dict[str,Any]:
    fs=[dict(x) for x in facts if x and x.get('kind')!='unknown']
    if not fs:
        return {'kind':'unknown','outcome':'non_qualifie','stage':'À qualifier','procedure':'non_qualifie','source':'none','source_rank':0,'date':''}

    # Explicit dates model the real process sequence.  A later structured appeal/TA fact can
    # legitimately reopen the procedural lifecycle after an earlier rejection.  When dates are
    # absent/equal, documentary/source quality and terminality resolve the tie.
    dated=[x for x in fs if x.get('date')]
    pool=dated if dated else fs
    latest=max((x.get('date') or '') for x in pool)
    if latest:
        pool=[x for x in pool if (x.get('date') or '')==latest]
    return max(pool,key=lambda x:(int(x.get('source_rank') or 0),1 if x.get('terminal') else 0,1 if x.get('kind')=='open' else 0))


def _aggregate_family(year_states: Dict[str,Dict[str,Any]])->Dict[str,str]:
    vals=list(year_states.values())
    proc=[x.get('procedural') or {} for x in vals]
    open_contentieux=any(x.get('kind')=='open' and x.get('outcome')=='contentieux' for x in proc)
    open_other=any(x.get('kind')=='open' and x.get('outcome')!='contentieux' for x in proc)
    closed={x.get('outcome') for x in proc if x.get('kind')=='closed' and x.get('outcome') in FINAL_OUTCOMES}

    # Procedure drives lifecycle. Financial state is retained separately and only provides a
    # fallback outcome when there is no procedural evidence at all.
    if open_contentieux:return {'lifecycle':'en_cours','outcome':'contentieux','current_stage':'Contentieux / TA en cours'}
    if open_other:return {'lifecycle':'en_cours','outcome':'en_cours','current_stage':'Procédure en cours'}
    if 'defavorable' in closed and ({'favorable','favorable_partiel'} & closed):return {'lifecycle':'cloture','outcome':'mixte','current_stage':'Issues différentes selon exercice'}
    if 'defavorable' in closed:return {'lifecycle':'cloture','outcome':'defavorable','current_stage':'Décision défavorable'}
    if 'favorable_partiel' in closed:return {'lifecycle':'cloture','outcome':'favorable_partiel','current_stage':'Admission partielle'}
    if 'favorable' in closed:return {'lifecycle':'cloture','outcome':'favorable','current_stage':'Acceptation / dégrèvement'}

    fin=[x.get('financial') or {} for x in vals]
    kinds={x.get('kind') for x in fin}
    if 'adverse' in kinds and 'secured' in kinds:return {'lifecycle':'cloture','outcome':'mixte','current_stage':'Situation financière mixte · procédure à qualifier'}
    if 'adverse' in kinds:return {'lifecycle':'cloture','outcome':'defavorable','current_stage':'Position financière défavorable · procédure à qualifier'}
    if 'secured' in kinds:return {'lifecycle':'cloture','outcome':'favorable','current_stage':'Position financière sécurisée · procédure à qualifier'}
    if 'active' in kinds:return {'lifecycle':'en_cours','outcome':'en_cours','current_stage':'Enjeu financier actif · procédure à qualifier'}
    return {'lifecycle':'non_qualifie','outcome':'non_qualifie','current_stage':'À qualifier'}


def bulk_family_business_states(fids=None)->Dict[str,Dict[str,Any]]:
    from .scope_policy import is_ipbox_record
    from .portfolio_scope import scope_registry
    wanted=set(fids or []) if fids is not None else None
    with db() as con:
        fams=[dict(r) for r in con.execute('SELECT id,manual_stage,manual_outcome FROM case_families').fetchall()]
        fin=[dict(r) for r in con.execute('SELECT family_id,fiscal_year,current_stage,issue_outcome,procedure_type,financial_status,claim_date,decision_date,refund_date,source_quality,source_record_id FROM case_year_financials').fetchall()]
        src=[dict(r) for r in con.execute('SELECT * FROM source_records WHERE family_id IS NOT NULL').fetchall()]
        docs=[dict(r) for r in con.execute("SELECT family_id,fiscal_years,phase stage_code,outcome issue_outcome,procedure_type,doc_date,source_quality FROM cases WHERE validated=1 AND family_id IS NOT NULL").fetchall()]

    tracking=scope_registry(src)
    src=tracking['records']
    fin=[r for r in fin if r.get('source_record_id') not in tracking['excluded_record_ids']]
    fams=[f for f in fams if f['id'] not in tracking['excluded_family_ids']]
    proc_by=defaultdict(lambda:defaultdict(list))
    fin_by=defaultdict(dict)

    # Validated fiscal documents/decisions are the strongest non-manual evidence tier.
    for r in docs:
        fid=r.get('family_id')
        if wanted is not None and fid not in wanted:continue
        ys=_years(r.get('fiscal_years')) or ['Non précisé']
        q=str(r.get('source_quality') or '').lower()
        prof=evidence_profile(q)
        rank=prof['rank']
        st=_state_from_fact(r.get('stage_code'),r.get('issue_outcome'),r.get('procedure_type'),source=prof['label'],source_rank=rank,fact_date=r.get('doc_date'))
        if st['kind']!='unknown':
            for y in ys:proc_by[fid][y].append(st)

    # Structured operational tracker is strong enough to describe the live path, especially a
    # later appeal/TA after an earlier decision.
    for r in src:
        fid=r.get('family_id')
        if wanted is not None and fid not in wanted:continue
        ys=_years(r.get('fiscal_years')) or ['Non précisé']
        dt=r.get('lastdate') or r.get('refund_date') or r.get('dic_date') or r.get('claim_date') or ''
        prof=evidence_profile(r.get('source_quality') or 'tracker_operational')
        st=_state_from_fact(r.get('stage_code'),r.get('issue_outcome'),r.get('procedure_type'),source=prof['label'],source_rank=prof['rank'],fact_date=dt)
        if st['kind']!='unknown':
            for y in ys:proc_by[fid][y].append(st)

    # Finance is a separate dimension. Its structured procedure/stage is used only as a fallback
    # anchor when documentary/tracker evidence is sparse.
    for r in fin:
        fid=r.get('family_id')
        if wanted is not None and fid not in wanted:continue
        y=str(r.get('fiscal_year') or '').strip() or 'Non précisé'
        fin_by[fid][y]=_financial_state_from_line(r)
        dt=r.get('decision_date') or r.get('refund_date') or r.get('claim_date') or ''
        prof=evidence_profile(r.get('source_quality') or 'tracker_financial_curated')
        st=_state_from_fact(r.get('current_stage'),r.get('issue_outcome'),r.get('procedure_type'),source=prof['label'],source_rank=min(prof['rank'],54),fact_date=dt)
        if st['kind']!='unknown':proc_by[fid][y].append(st)

    result={}
    for f in fams:
        fid=f['id']
        if wanted is not None and fid not in wanted:continue
        years=sorted(set(proc_by[fid])|set(fin_by[fid]))
        year_states={}
        for y in years:
            lane_facts=defaultdict(list)
            for fact in proc_by[fid].get(y,[]):
                if fact.get('procedure'):
                    lane_facts[fact['procedure']].append(fact)
            year_states[y]={
                'by_procedure':{lane:_pick_procedure_state(facts) for lane,facts in lane_facts.items()},
                'procedural':_pick_procedure_state(proc_by[fid].get(y,[])),
                'financial':fin_by[fid].get(y,{'kind':'unknown','outcome':'non_qualifie','source':'none'}),
            }
        agg=_aggregate_family(year_states)

        # Explicit user correction is the only family-level override allowed. It never mutates
        # the underlying year-scoped facts and is therefore auditable/reversible.
        mo=str(f.get('manual_outcome') or '').strip();ms=str(f.get('manual_stage') or '').strip()
        if mo:
            agg['outcome']=mo
            agg['lifecycle']='cloture' if mo in FINAL_OUTCOMES|{'mixte'} else ('en_cours' if mo in {'en_cours','contentieux'} else agg['lifecycle'])
        if ms:agg['current_stage']=ms
        result[fid]={**agg,'year_states':year_states,'rule_version':RULE_VERSION}
    return result


def self_test()->Dict[str,Any]:
    tests=[]
    def add(name,got,expected):tests.append({'name':name,'ok':got==expected,'got':got,'expected':expected})

    add('PR non finale',_state_from_fact('proposition_rectification','defavorable','controle_fiscal')['kind'],'open')
    add('TA reste contentieux',_state_from_fact('ta_contentieux','contentieux','contentieux')['outcome'],'contentieux')
    add('Acceptation clôture',_state_from_fact('clos_accepte','favorable','reclamation_contentieuse')['kind'],'closed')
    add('Rejet RPC final',_state_from_fact('rejet_rpc','defavorable','reclamation_contentieuse')['outcome'],'defavorable')
    add('Statut financier ne clôt pas la procédure',_state_from_fact('suivi','non_qualifie','dic','cloture_favorable')['kind'],'open')
    add('TA ouvert malgré refus financier',_state_from_fact('ta_contentieux','contentieux','contentieux','cloture_defavorable')['kind'],'open')
    add('Refus financier distinct',_financial_state_from_line({'financial_status':'cloture_defavorable','issue_outcome':'defavorable'})['kind'],'adverse')
    add('Succès financier distinct',_financial_state_from_line({'financial_status':'cloture_favorable','issue_outcome':'favorable'})['kind'],'secured')
    # Chronology: later TA must keep the procedure open even after an earlier rejection.
    earlier=_state_from_fact('rejet_rpc','defavorable','reclamation_contentieuse',source='decision',source_rank=90,fact_date='2025-05-12')
    later=_state_from_fact('ta_contentieux','contentieux','contentieux',source='tracker',source_rank=70,fact_date='2025-07-23')
    add('Chronologie TA postérieure au rejet',_pick_procedure_state([earlier,later])['kind'],'open')
    add('97 règles publiées',len(RULE_CATALOG),97)
    add('Décision admin peut être décisive',evidence_profile('decision_admin')['decisive'],True)
    add('Tracker ne clôture jamais seul',evidence_profile('tracker_operational')['decisive'],False)
    add('Inspecteur sur 2 dossiers = récurrence sans généralisation',actor_robustness('inspector',2,2,1)['can_generalize'],False)
    add('Inspecteur documenté sur 3 dossiers peut généraliser',actor_robustness('inspector',3,3,2)['can_generalize'],True)
    add('SIE avec couverture faible reste à confirmer',actor_robustness('sie',5,2,3)['can_generalize'],False)
    add('Auto-affectation document exige dossier+année+voie',document_assignment_policy(.95,has_family=True,has_year=False,has_procedure=True)['automatic'],False)
    add('Auto-affectation document forte et complète',document_assignment_policy(.92,has_family=True,has_year=True,has_procedure=True)['automatic'],True)
    add('Apprentissage non publié sans validation humaine',learning_publishability('region',4,7,4,0,False)['publishable'],False)
    add('SIE robuste avec 4 dossiers documentés',actor_robustness('sie',4,4,2)['can_generalize'],True)
    add('Région robuste à 6 dossiers avec couverture 50%',actor_robustness('region',6,3,3)['can_generalize'],True)
    add('Contradiction bloque généralisation',actor_robustness('region',8,8,4,1)['can_generalize'],False)
    add('Apprentissage robuste validé devient publiable',learning_publishability('region',4,7,4,0,True)['publishable'],True)
    add('Conflit bloque auto-affectation',document_assignment_policy(.99,has_family=True,has_year=True,has_procedure=True,conflicting=True)['automatic'],False)
    add('Soumission contribuable exclue apprentissage',evidence_profile('taxpayer_submission')['learning'],False)
    add('Acte procédural ne clôture pas seul',evidence_profile('procedure_admin')['decisive'],False)
    add('Hiérarchie preuve cohérente',evidence_profile('decision_admin')['rank']>evidence_profile('tracker_operational')['rank'],True)
    add('Identifiants règles uniques',len({r['id'] for r in RULE_CATALOG}),len(RULE_CATALOG))
    return {'ok':all(x['ok'] for x in tests),'version':RULE_VERSION,'passed':sum(x['ok'] for x in tests),'total':len(tests),'checks':tests,'catalog':RULE_CATALOG}
