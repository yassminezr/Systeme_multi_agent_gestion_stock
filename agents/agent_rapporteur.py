"""
StockAgentic — Agent Rapporteur
================================
Rôle :
  - Reçoit les MessageCommande depuis l'Agent Décideur
  - Enregistre chaque commande dans un rapport journalier
  - Génère un résumé : produits commandés, coût total, alertes
  - Sauvegarde le rapport en JSON
  - Alimente le dashboard Streamlit (via fichier partagé)
"""

import sqlite3
import threading
import queue
import logging
import json
from datetime import datetime
from dataclasses import dataclass, asdict
from typing import List
from agent_decideur import MessageCommande
from agent_moniteur import DB_PATH

# ─── Logging ─────────────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(name)s] %(levelname)s — %(message)s",
    datefmt="%H:%M:%S",
)

RAPPORT_JSON = "rapport_journalier.json"


# ═════════════════════════════════════════════════════════════════════════════
# DATACLASS — Rapport journalier
# ═════════════════════════════════════════════════════════════════════════════

@dataclass
class RapportJournalier:
    """Résumé de toutes les commandes et alertes de la journée."""
    date:               str
    nb_commandes:       int
    cout_total_mad:     float
    produits_commandes: List[dict]
    produits_critiques: List[dict]
    genere_a:           str


# ═════════════════════════════════════════════════════════════════════════════
# AGENT RAPPORTEUR
# ═════════════════════════════════════════════════════════════════════════════

class AgentRapporteur(threading.Thread):
    """
    Reçoit les MessageCommande → accumule → génère le rapport journalier.

    À chaque commande reçue :
      1. Loggue la commande
      2. L'ajoute à la liste du jour
      3. Met à jour le fichier rapport_journalier.json

    Le rapport JSON est lu par le dashboard Streamlit en temps réel.
    """

    def __init__(self, queue_in: queue.Queue,
                 db_path: str = DB_PATH,
                 rapport_path: str = RAPPORT_JSON):
        super().__init__(name="AgentRapporteur", daemon=True)
        self.queue_in     = queue_in
        self.db_path      = db_path
        self.rapport_path = rapport_path
        self._stop        = threading.Event()
        self.log          = logging.getLogger("AgentRapporteur")
        self._commandes_du_jour: List[dict] = []

    def stop(self) -> None:
        self._stop.set()

    # ─── Produits critiques depuis SQL ────────────────────────────────────────
    def _lire_produits_critiques(self) -> List[dict]:
        """Lit les produits sous seuil critique depuis la base SQL."""
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        rows = conn.execute("""
            SELECT nom, categorie, stock_actuel,
                   seuil_critique, delai_livraison, unite,
                   ROUND(
                       stock_actuel * 1.0 / MAX(seuil_critique, 1), 2
                   ) AS ratio_stock
            FROM produits
            WHERE stock_actuel <= seuil_critique
            ORDER BY stock_actuel ASC
        """).fetchall()
        conn.close()
        return [dict(r) for r in rows]

    # ─── Statistiques globales du stock ───────────────────────────────────────
    def _stats_globales(self) -> dict:
        """Calcule les stats globales du stock depuis SQL."""
        conn = sqlite3.connect(self.db_path)
        row = conn.execute("""
            SELECT
                COUNT(*)                                     AS nb_produits,
                SUM(stock_actuel)                            AS stock_total,
                SUM(CASE WHEN stock_actuel <= seuil_critique
                         THEN 1 ELSE 0 END)                 AS nb_critiques,
                ROUND(AVG(stock_actuel * 1.0
                      / MAX(stock_initial, 1)) * 100, 1)    AS taux_remplissage_pct
            FROM produits
        """).fetchone()
        conn.close()
        return {
            "nb_produits":          row[0],
            "stock_total_unites":   row[1],
            "nb_critiques":         row[2],
            "taux_remplissage_pct": row[3],
        }

    # ─── Chiffre d'affaires du jour ───────────────────────────────────────────
    def _ca_du_jour(self) -> float:
        """Calcule le chiffre d'affaires d'aujourd'hui depuis la table ventes."""
        conn  = sqlite3.connect(self.db_path)
        today = datetime.now().strftime("%Y-%m-%d")
        row   = conn.execute("""
            SELECT COALESCE(SUM(montant), 0.0)
            FROM ventes
            WHERE date = ?
        """, (today,)).fetchone()
        conn.close()
        return round(row[0], 2)

    # ─── Génération du rapport JSON ───────────────────────────────────────────
    def _generer_rapport(self) -> None:
        """Génère et sauvegarde le rapport journalier en JSON."""
        critiques = self._lire_produits_critiques()
        stats     = self._stats_globales()
        ca        = self._ca_du_jour()

        rapport = {
            "date":               datetime.now().strftime("%Y-%m-%d"),
            "genere_a":           datetime.now().strftime("%H:%M:%S"),
            "stats_stock":        stats,
            "ca_du_jour_mad":     ca,
            "nb_commandes":       len(self._commandes_du_jour),
            "cout_total_mad":     round(
                sum(c["cout_total"] for c in self._commandes_du_jour), 2
            ),
            "produits_commandes": self._commandes_du_jour,
            "produits_critiques": critiques,
        }

        with open(self.rapport_path, "w", encoding="utf-8") as f:
            json.dump(rapport, f, ensure_ascii=False, indent=2)

        self.log.info(
            "[RAP]  Rapport généré — %d commandes | coût total : %.2f MAD | "
            "%d critiques | CA du jour : %.2f MAD",
            len(self._commandes_du_jour),
            rapport["cout_total_mad"],
            len(critiques),
            ca,
        )

    # ─── Traitement d'une commande ────────────────────────────────────────────
    def _traiter_commande(self, commande: MessageCommande) -> None:
        """Enregistre une commande et met à jour le rapport."""
        self.log.info(
            "[RAP]  ✅ Commande reçue : %-30s | %d unités | %s | %.2f MAD",
            commande.nom, commande.quantite_commandee,
            commande.fournisseur, commande.cout_total,
        )

        self._commandes_du_jour.append({
            "produit_id":         commande.produit_id,
            "nom":                commande.nom,
            "quantite_commandee": commande.quantite_commandee,
            "fournisseur":        commande.fournisseur,
            "prix_unitaire":      commande.prix_unitaire,
            "cout_total":         commande.cout_total,
            "date_commande":      commande.date_commande,
            "date_livraison_est": commande.date_livraison_est,
            "jours_restants":     commande.jours_restants,
            "score_fournisseur":  commande.score_fournisseur,
        })

        self._generer_rapport()

    # ─── Boucle principale ────────────────────────────────────────────────────
    def run(self) -> None:
        self.log.info("Agent Rapporteur démarré.")
        while not self._stop.is_set():
            try:
                commande: MessageCommande = self.queue_in.get(timeout=1)
                self._traiter_commande(commande)
                self.queue_in.task_done()
            except queue.Empty:
                continue
            except Exception as exc:
                self.log.error("Erreur : %s", exc, exc_info=True)
        # Générer le rapport final à l'arrêt
        self._generer_rapport()
        self.log.info("Agent Rapporteur arrêté — rapport final sauvegardé.")
