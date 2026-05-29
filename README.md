# StockAgentic – Système Multi-Agents de Gestion Intelligente de Stock

## Présentation

StockAgentic est un système multi-agents (MAS) développé en Python permettant d’automatiser la gestion intelligente des stocks d’une chaîne de magasins.

Le système surveille les niveaux de stock en temps réel, prédit les ruptures imminentes, déclenche automatiquement les commandes fournisseurs et génère des rapports journaliers sans intervention humaine.

Ce projet a été réalisé dans le cadre du module **IA & Applications – ENSIAS 2025-2026**.

---

# Objectifs du projet

Les principaux objectifs du système sont :

* Surveiller les niveaux de stock en temps réel
* Détecter automatiquement les situations critiques
* Anticiper les ruptures de stock
* Déclencher automatiquement les commandes fournisseurs
* Générer des rapports opérationnels automatiques
* Réduire le taux de rupture de stock à 0%

---

# Architecture Multi-Agents

Le système repose sur quatre agents autonomes communiquant séquentiellement via des files de messages Python (`queue.Queue`).

## Agents du système

### 1. Agent Moniteur (`agent_moniteur.py`)

* Surveille les niveaux de stock depuis la base SQL
* Détecte les produits critiques
* Envoie les produits à risque à l’agent prévisionniste

### 2. Agent Prévisionniste (`agent_previsionniste.py`)

* Analyse l’historique des ventes
* Estime les jours restants avant rupture
* Transmet les prévisions à l’agent décideur

### 3. Agent Décideur (`agent_decideur.py`)

* Évalue les fournisseurs disponibles
* Génère automatiquement les commandes
* Met à jour la base de données

### 4. Agent Rapporteur (`agent_rapporteur.py`)

* Génère les rapports journaliers au format JSON
* Alimente le dashboard Streamlit
* Résume les alertes et commandes effectuées

---

# Structure du projet

```bash
StockAgentic/
│
├── agents/
│   ├── agent_moniteur.py
│   ├── agent_previsionniste.py
│   ├── agent_decideur.py
│   └── agent_rapporteur.py
│
├── data/
│   ├── rapport_journalier.json
│   └── stockagentic.db
│
├── app.py
├── main.py
├── README.md
```

---

# Technologies utilisées

* Python 3.11
* SQLite
* pandas
* threading
* queue.Queue
* Streamlit
* Faker

---

# Modèle de données

Le système utilise une base de données SQLite contenant principalement :

* `produits`
* `ventes`
* `commandes`

La base de données constitue la source de vérité partagée entre tous les agents.

---

# Fonctionnalités

* Surveillance temps réel des stocks
* Détection automatique des ruptures
* Analyse prédictive des stocks
* Génération automatique des commandes fournisseurs
* Génération automatique des rapports
* Dashboard interactif avec Streamlit

---

# Résultats obtenus

Le prototype a été testé sur :

* 10 magasins simulés
* 50 produits
* 90 jours d’historique de ventes

## Performances

| Métrique                         | Avant MAS  | Avec MAS |
| -------------------------------- | ---------- | -------- |
| Taux de rupture de stock         | ~18%       | 0%       |
| Délai de détection               | 24h        | < 30 sec |
| Coût des commandes urgentes      | Élevé      | Nul      |
| Temps de génération des rapports | 2–3 heures | < 5 sec  |

---



# Exécution du projet

Lancer le système multi-agents :

```bash
python main.py
```

Lancer le dashboard Streamlit :

```bash
streamlit run app.py
```

# Perspectives d’amélioration

Les améliorations possibles incluent :

* Intégration de vraies APIs fournisseurs
* Utilisation de modèles avancés de prévision (ARIMA, Prophet)
* Déploiement avec Docker
* Amélioration de la scalabilité
* Intégration avec un ERP

# Contribution par membre du groupe
Le projet a été réalisé en collaboration entre 4 membres :
* Marwa : Développement de l’Agent Moniteur (agent_moniteur.py)
* Yassmine : Développement de l’Agent Rapporteur (agent_rapporteur.py) 
* Leila : Développement de l’Agent Décideur (agent_decideur.py) et de l’Agent Prévisionniste (agent_previsionniste.py)
* Chaymae : Conception et développement du dashboard Streamlit

#

#
