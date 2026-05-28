"""
StockAgentic — Point d'entrée principal
========================================
Lance les 4 agents ensemble en une seule commande :
    python main.py
"""

import queue
import time
import logging
from agent_moniteur import (
    creer_base_de_donnees, peupler_produits,
    SimulateurVentes, AgentMoniteur, DB_PATH
)
from agent_previsionniste import AgentPrevisionniste
from agent_decideur       import AgentDecideur
from agent_rapporteur     import AgentRapporteur

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(name)s] %(levelname)s — %(message)s",
    datefmt="%H:%M:%S",
)

def main():
    print("\n" + "=" * 60)
    print("       StockAgents — Système Multi-Agents")
    print("=" * 60)

    # ── 1. Initialisation ────────────────────────────────────────
    print("\n[1/3] Initialisation de la base de données...")
    creer_base_de_donnees()
    peupler_produits()

    # ── 2. Historique des ventes ─────────────────────────────────
    print("[2/3] Génération de l'historique (90 jours)...")
    simulateur = SimulateurVentes(nb_magasins=10)
    simulateur.generer_historique(nb_jours=90)

    # ── 3. Files de messages entre agents ────────────────────────
    q1 = queue.Queue()   # Moniteur      → Prévisionniste
    q2 = queue.Queue()   # Prévisionniste → Décideur
    q3 = queue.Queue()   # Décideur       → Rapporteur

    # ── 4. Création des agents ───────────────────────────────────
    moniteur      = AgentMoniteur(queue_out=q1, intervalle=30, simulateur=simulateur)
    previsionniste = AgentPrevisionniste(queue_in=q1, queue_out=q2)
    decideur       = AgentDecideur(queue_in=q2, queue_out=q3)
    rapporteur     = AgentRapporteur(queue_in=q3)

    # ── 5. Démarrage ─────────────────────────────────────────────
    print("[3/3] Démarrage des 4 agents...\n")
    moniteur.start()
    previsionniste.start()
    decideur.start()
    rapporteur.start()

    print("✅  Système démarré.")
    print("📄  Rapport mis à jour dans : rapport_journalier.json")
    print("🛑  Appuyez sur Ctrl+C pour arrêter.\n")

    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        print("\n🛑  Arrêt en cours...")
        for agent in [moniteur, previsionniste, decideur, rapporteur]:
            agent.stop()
        for agent in [moniteur, previsionniste, decideur, rapporteur]:
            agent.join()
        print("✅  Arrêt propre. Rapport final sauvegardé.")

if __name__ == "__main__":
    main()