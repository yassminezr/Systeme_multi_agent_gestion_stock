"""
StockAgentic — Agent Décideur
================================
Rôle :
  - Reçoit un MessagePrevision depuis l'Agent Prévisionniste
  - Vérifie qu'aucune commande n'est déjà en cours pour ce produit
  - Sélectionne le meilleur fournisseur par scoring pondéré
  - Calcule la quantité à commander (couverture 30 jours)
  - Insère le bon de commande dans la table SQL commandes
  - Envoie un MessageCommande à l'Agent Rapporteur
"""

import sqlite3
import threading
import queue
import logging
from datetime import datetime, timedelta
from dataclasses import dataclass
from agent_previsionniste import MessagePrevision
from agent_moniteur import DB_PATH

# ─── Logging ─────────────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(name)s] %(levelname)s — %(message)s",
    datefmt="%H:%M:%S",
)

# ─── Catalogue des fournisseurs ───────────────────────────────────────────────
FOURNISSEURS = [
    {"nom": "FournisseurA", "prix_unitaire": 10.0, "delai_jours": 3,  "fiabilite": 95},
    {"nom": "FournisseurB", "prix_unitaire":  8.0, "delai_jours": 7,  "fiabilite": 80},
    {"nom": "FournisseurC", "prix_unitaire": 12.0, "delai_jours": 1,  "fiabilite": 99},
]


# ═════════════════════════════════════════════════════════════════════════════
# DATACLASS — Message Décideur → Rapporteur
# ═════════════════════════════════════════════════════════════════════════════

@dataclass
class MessageCommande:
    """Message envoyé par l'Agent Décideur à l'Agent Rapporteur."""
    produit_id:          int
    nom:                 str
    quantite_commandee:  int
    fournisseur:         str
    prix_unitaire:       float
    cout_total:          float      # en dirhams
    date_commande:       str
    date_livraison_est:  str
    jours_restants:      float
    score_fournisseur:   float


# ═════════════════════════════════════════════════════════════════════════════
# AGENT DÉCIDEUR
# ═════════════════════════════════════════════════════════════════════════════

class AgentDecideur(threading.Thread):
    """
    Reçoit un MessagePrevision → choisit fournisseur → insère commande SQL
    → envoie MessageCommande au Rapporteur.
    """

    # Poids du scoring fournisseur (total = 1.0)
    POIDS_PRIX      = 0.40
    POIDS_DELAI     = 0.35
    POIDS_FIABILITE = 0.25

    # Couverture visée : 30 jours de ventes
    JOURS_COUVERTURE = 30

    def __init__(self, queue_in: queue.Queue, queue_out: queue.Queue,
                 db_path: str = DB_PATH):
        super().__init__(name="AgentDecideur", daemon=True)
        self.queue_in  = queue_in
        self.queue_out = queue_out
        self.db_path   = db_path
        self._stop     = threading.Event()
        self.log       = logging.getLogger("AgentDecideur")

    def stop(self) -> None:
        self._stop.set()

    # ─── Vérification commande existante ─────────────────────────────────────
    def _commande_en_cours(self, produit_id: int) -> bool:
        """
        Retourne True si une commande 'en_attente' existe déjà pour ce produit.
        Evite de passer une double commande.
        """
        conn = sqlite3.connect(self.db_path)
        count = conn.execute("""
            SELECT COUNT(*) FROM commandes
            WHERE produit_id = ? AND statut = 'en_attente'
        """, (produit_id,)).fetchone()[0]
        conn.close()
        return count > 0

    # ─── Scoring des fournisseurs ─────────────────────────────────────────────
    def _meilleur_fournisseur(self) -> dict:
        """
        Score chaque fournisseur sur 3 critères pondérés :
          - Prix      (40%) : plus bas = meilleur
          - Délai     (35%) : plus court = meilleur
          - Fiabilité (25%) : plus élevée = meilleure
        Retourne le fournisseur avec le score le plus élevé.
        """
        prix_max  = max(f["prix_unitaire"] for f in FOURNISSEURS)
        delai_max = max(f["delai_jours"]   for f in FOURNISSEURS)

        meilleur       = None
        meilleur_score = -1.0

        for f in FOURNISSEURS:
            score = (
                self.POIDS_PRIX      * (prix_max - f["prix_unitaire"]) / prix_max +
                self.POIDS_DELAI     * (delai_max - f["delai_jours"])  / delai_max +
                self.POIDS_FIABILITE * (f["fiabilite"] / 100.0)
            )
            self.log.debug(
                "  %-15s | prix=%.0f | délai=%dj | fiab=%d%% | score=%.3f",
                f["nom"], f["prix_unitaire"], f["delai_jours"],
                f["fiabilite"], score,
            )
            if score > meilleur_score:
                meilleur_score = score
                meilleur = {**f, "score": round(score, 3)}

        return meilleur

    # ─── Calcul de la quantité à commander ───────────────────────────────────
    def _calculer_quantite(self, prevision: MessagePrevision) -> int:
        """
        Quantité = (JOURS_COUVERTURE × ventes_moy_par_jour) - stock_actuel
        Minimum : 1 unité.
        """
        stock_cible = self.JOURS_COUVERTURE * prevision.ventes_moy_par_jour
        quantite    = max(1, int(stock_cible - prevision.stock_actuel))
        return quantite

    # ─── Insertion en SQL ─────────────────────────────────────────────────────
    def _inserer_commande(self, produit_id: int, quantite: int,
                          fournisseur: dict, date_livraison: str) -> None:
        conn = sqlite3.connect(self.db_path)
        conn.execute("""
            INSERT INTO commandes
                (produit_id, quantite_commandee, quantite_recue,
                 fournisseur, date_commande, date_livraison_est, statut)
            VALUES (?, ?, 0, ?, ?, ?, 'en_attente')
        """, (
            produit_id, quantite, fournisseur["nom"],
            datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            date_livraison,
        ))
        conn.commit()
        conn.close()

    # ─── Traitement d'un message de prévision ─────────────────────────────────
    def _traiter_prevision(self, prevision: MessagePrevision) -> None:

        # 1. Vérifier si commande déjà en cours
        if self._commande_en_cours(prevision.produit_id):
            self.log.info(
                "[DEC]  %-30s | Commande déjà en attente → ignoré",
                prevision.nom,
            )
            return

        # 2. Choisir le meilleur fournisseur
        fournisseur = self._meilleur_fournisseur()

        # 3. Calculer la quantité
        quantite = self._calculer_quantite(prevision)

        # 4. Calculer les dates et coût
        date_livraison = (
            datetime.now() + timedelta(days=fournisseur["delai_jours"])
        ).strftime("%Y-%m-%d")
        cout_total = round(quantite * fournisseur["prix_unitaire"], 2)

        # 5. Insérer en SQL
        self._inserer_commande(prevision.produit_id, quantite,
                               fournisseur, date_livraison)

        self.log.info(
            "[DEC]  %-30s | %d unités chez %-15s | "
            "%.2f MAD | livraison le %s",
            prevision.nom, quantite, fournisseur["nom"],
            cout_total, date_livraison,
        )

        # 6. Envoyer au Rapporteur
        msg = MessageCommande(
            produit_id=prevision.produit_id,
            nom=prevision.nom,
            quantite_commandee=quantite,
            fournisseur=fournisseur["nom"],
            prix_unitaire=fournisseur["prix_unitaire"],
            cout_total=cout_total,
            date_commande=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            date_livraison_est=date_livraison,
            jours_restants=prevision.jours_restants,
            score_fournisseur=fournisseur["score"],
        )
        self.queue_out.put(msg)

    # ─── Boucle principale ────────────────────────────────────────────────────
    def run(self) -> None:
        self.log.info("Agent Décideur démarré.")
        while not self._stop.is_set():
            try:
                prevision: MessagePrevision = self.queue_in.get(timeout=1)
                self._traiter_prevision(prevision)
                self.queue_in.task_done()
            except queue.Empty:
                continue
            except Exception as exc:
                self.log.error("Erreur : %s", exc, exc_info=True)
        self.log.info("Agent Décideur arrêté.")
