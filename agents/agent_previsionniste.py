"""
StockAgentic — Agent Prévisionniste
=====================================
Rôle :
  - Reçoit les AlerteProduit depuis l'Agent Moniteur
  - Calcule la vente moyenne journalière depuis la table SQL ventes
  - Calcule le nombre de jours restants avant épuisement
  - Envoie un MessagePrevision à l'Agent Décideur

Formule :
  ventes_moy_par_jour = SUM(ventes.quantite) / nb_jours  (30 derniers jours)
  jours_restants      = stock_actuel / ventes_moy_par_jour
"""

import sqlite3
import threading
import queue
import logging
from dataclasses import dataclass
from agent_moniteur import AlerteProduit, DB_PATH

# ─── Logging ─────────────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(name)s] %(levelname)s — %(message)s",
    datefmt="%H:%M:%S",
)


# ═════════════════════════════════════════════════════════════════════════════
# DATACLASS — Message Prévisionniste → Décideur
# ═════════════════════════════════════════════════════════════════════════════

@dataclass
class MessagePrevision:
    """Message envoyé par l'Agent Prévisionniste à l'Agent Décideur."""
    produit_id:            int
    nom:                   str
    categorie:             str
    stock_actuel:          int
    seuil_critique:        int
    delai_livraison:       int
    ventes_moy_par_jour:   float   # en unités/jour
    jours_restants:        float   # jours avant épuisement


# ═════════════════════════════════════════════════════════════════════════════
# AGENT PRÉVISIONNISTE
# ═════════════════════════════════════════════════════════════════════════════

class AgentPrevisionniste(threading.Thread):
    """
    Reçoit une AlerteProduit → calcule jours_restants → envoie MessagePrevision.

    La vente moyenne est calculée sur les 30 derniers jours depuis la table
    ventes (colonne quantite, en unités) — pas de mélange avec les dirhams.
    """

    NB_JOURS_HISTORIQUE = 30  # fenêtre de calcul de la moyenne

    def __init__(self, queue_in: queue.Queue, queue_out: queue.Queue,
                 db_path: str = DB_PATH):
        super().__init__(name="AgentPrevisionniste", daemon=True)
        self.queue_in  = queue_in
        self.queue_out = queue_out
        self.db_path   = db_path
        self._stop     = threading.Event()
        self.log       = logging.getLogger("AgentPrevisionniste")

    def stop(self) -> None:
        self._stop.set()

    # ─── Calcul de la vente moyenne journalière ───────────────────────────────
    def _ventes_moy_par_jour(self, produit_id: int) -> float:
        """
        Calcule la moyenne des ventes journalières sur les 30 derniers jours.

        SELECT SUM(quantite) / COUNT(DISTINCT date)
        FROM ventes
        WHERE produit_id = ? AND date >= date('now', '-30 days')

        Retourne la moyenne en unités/jour.
        Retourne 1.0 si aucune vente trouvée (évite division par zéro).
        """
        conn = sqlite3.connect(self.db_path)
        row  = conn.execute("""
            SELECT
                COALESCE(SUM(quantite), 0)          AS total_vendu,
                COUNT(DISTINCT date)                AS nb_jours_actifs
            FROM ventes
            WHERE produit_id = ?
              AND date >= DATE('now', ? || ' days')
        """, (produit_id, f"-{self.NB_JOURS_HISTORIQUE}")).fetchone()
        conn.close()

        total_vendu, nb_jours_actifs = row

        if nb_jours_actifs == 0 or total_vendu == 0:
            self.log.warning(
                "  Aucune vente trouvée pour produit_id=%d → moy=1.0/j par défaut",
                produit_id,
            )
            return 1.0

        return round(total_vendu / nb_jours_actifs, 2)

    # ─── Traitement d'une alerte ──────────────────────────────────────────────
    def _traiter_alerte(self, alerte: AlerteProduit) -> None:
        ventes_moy    = self._ventes_moy_par_jour(alerte.produit_id)
        jours_restants = round(alerte.stock_actuel / ventes_moy, 1)

        self.log.info(
            "[PREV] %-30s | stock=%-4d | vente_moy=%.1f unités/j | %.1f jours restants",
            alerte.nom, alerte.stock_actuel, ventes_moy, jours_restants,
        )

        msg = MessagePrevision(
            produit_id=alerte.produit_id,
            nom=alerte.nom,
            categorie=alerte.categorie,
            stock_actuel=alerte.stock_actuel,
            seuil_critique=alerte.seuil_critique,
            delai_livraison=alerte.delai_livraison,
            ventes_moy_par_jour=ventes_moy,
            jours_restants=jours_restants,
        )
        self.queue_out.put(msg)

    # ─── Boucle principale ────────────────────────────────────────────────────
    def run(self) -> None:
        self.log.info("Agent Prévisionniste démarré.")
        while not self._stop.is_set():
            try:
                alerte: AlerteProduit = self.queue_in.get(timeout=1)
                self._traiter_alerte(alerte)
                self.queue_in.task_done()
            except queue.Empty:
                continue
            except Exception as exc:
                self.log.error("Erreur : %s", exc, exc_info=True)
        self.log.info("Agent Prévisionniste arrêté.")
