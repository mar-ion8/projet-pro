# Fiche technique pour l'utilisation du processus de photogrammétrie
<img src="assets/img/logos-vf.png" alt="logos"/>

## Table des matières

a la fin lol

## Introduction

### Contexte du besoin de l’entreprise : 

<p align="justify"> 
Soumise par HYDRACOS, filiale Suez, la demande première est d'assurer la modélisation du fonctionnement hydraulique d’un réseau d’assainissement. 
Pour cela, l'entreprise s'occupe de l'ouverture des regards, de l'inspection des ouvrages et de la prise de cotations et vidéos de l’intérieur 
de ces ouvrages à l’aide d’une caméra 360° afin de le reconstruire en 3D. Cette modélisation est au coeur d'une volonté 
d'automatisation du processus, via l'utilisation de librairies ouvertes. 
</p>

### Objectifs : 

1. Production automatique d'un nuage de points géoréférencé à l'aide d'un processus basé sur un ensemble de scripts Python utilisant des librairies Open Source.
2. Génération de produits dérivés (orthophotographie, PDF...)


## Données d'entrée

Le modèle prend deux données en entrée :
- Vidéo Insta360 Dual FishEye, format .INSV (format brut à haute résolution) ; l'utilisateur doit s'assurer que la vidéo 
englobe bien le moment où la caméra descend dans le regard et permet la visualisation complète et claire du support de cible, et
le moment où la caméra s'arrête dans le fond du regard et permet d'identifier la longueur finale de la descente

NB : pour un nuage de points propre, sans dédoublement et avec le moins d'artéfacts possible, il est préférable que 
la vidéo donnée à l'algorithme s'arrête lorsque le capteur atteint le fond du regard, sans inclure le retour, donc le moment 
où la caméra est remontée dans le regard 

- Coordonnées X, Y et Z du centre du regard, format .XLSX (ou .CSV) ; celles-ci seront reprojetées en WGS84 [EPSG:4326] dans
le processus

- Photo nette du support, idéalement prise sur un sol goudronné ou complètement noir/gris foncé, à la parallèle du sol ; cette photo 
sert de référence pour la détection des cibles et la mise à l'échelle du modèle

Pour l'entraînement du processus, la photo ci-contre a été utilisée : 
<img src="assets/img/support.jpg" alt="support de cibles"/>

## Données de sortie

La donnée principale produite par le modèle est le nuage de points géoréférencé, format .LAZ.
L'utilisateur peut également choisir de générer un certain ensemble de données annexes, comme un fichier .PDF permettant
d'obtenir une vue 2D du regard modélisé.

## Méthodologie

### Démarche globale

insérer organigramme global 

Premier nuage de points : très éparse, sert essentiellmeent à positionner les points prinicpaux par rapport au
capteur
-> explique pourquoi il y a peu de points à distance du cpateur 
sur toute la vidéo : 12 heures

Second nuage de points : récupère et construit l'information pour densifier le nuage de points et recontituer
le regard 

### Variables utilisateurs

FPS : paramètre essentiel et à configurer par l'utilisateur dépendemment de la donnée d'entrée : 
- vidéo courte, avec un capteur qui descend rapidement : FPS à augmenter (max : 5 ou 6)
- vidéo longue, avec un capteur qui descend lentement : FPS à réduire (max : 2 ou 3)

NB : avoir un nombre élevé de FPS ne sert à rien si les frames couvrent la même information

### Paramètres importants

Nombre de vues : 5 jeux suffisants

FPS : pas la peine d'aller jusqu'à 10

SIFTS : 

rigs :

### Fonctions principales

#### Conversion de la vidéo en images 

<p align="justify"> 
Le format de la vidéo en entrée n'est pas recevable par COLMAP. Cette librairie ne travaille qu'avec des images (format
JPEG ou PNG), créées à partir des <i>frames</i> de la vidéo 360. Leur nombre dépend des paramètres utilisateurs (FPS). Elles
constituent un ensemble de "vues" qui permettent à l'algorithme de créer des points et de les caler les uns par rapport 
aux autres et par rapport à la distance au capteur. 
</p>

#### Création du nuage de points éparse

<p align="justify"> 
A préciser une fois que décision pano/rigs
Le nuage de points éparse est constitué des points essentiels, ceux qui sont déterminés comme étant les plus déterminants 
dans la construction du modèle, dépendamment de la distance au capteur. 
</p>

#### Création du nuage de points dense

<p align="justify"> 
Ce nuage-ci forme la version finale. Il est construit à partir du nuage éparse et des vues précédentes pour créer des points
similaires à ceux formant la base du nuage. 
</p>

#### Détection des cibles

<p align="justify"> 
La détection des cibles permet de trouver des points de référence pour le calage du nuage depuis des mesures réelles. 
</p>
<img src="assets/img/detection.png" alt="support de cibles"/>

#### Calage et géoréférencement

#### Validation

## Annexes

### Collaborateurs

<p><u>Auteurs :</u></p>

- Marion Bleuse (marion.bleuse8@gmail.com)
- Maxime Gineste (ginestemax@gmail.com)
- Ambrine Ortega (ambrineortega@gmail.com)

<p><u>Encadrants universitaires :</u></p>

- Théo Le Saint (theo.le-saint@univ-rennes2.fr) 
- Laurence Hubert-Moy (laurence.moy@univ-rennes2.fr) 

<p><u>Encadrant Hydracos :</u></p>

- Paul Vrchovsky (paul.vrchovsky@hydracos.fr)

### Sources



### IA

<p align="justify"> 
Pour gérer certaines portions de code, deux modèles d'IA ont principalement été utilisés. Claude (Sonnet 5.5)
en majorité, et Mistral IA. 
Estimer pourcentages de correction et génération
</p>