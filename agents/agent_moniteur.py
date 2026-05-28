"""
StockAgentic — Partie Marwa (VERSION CORRIGÉE)
===============================================
Corrections apportées :
  1. Table produits  : ajout colonne stock_initial
  2. Table ventes    : ajout colonnes prix_unitaire + montant
  3. Table commandes : ajout colonne quantite_recue
  4. peupler_produits: stock_initial = stock_actuel au départ
  5. simuler_vente   : enregistre prix_unitaire et montant
  6. Stub AgentPrevisionniste supprimé (→ agent_previsionniste.py)
"""

import sqlite3
import threading
import queue
import time
import random
import logging
from datetime import datetime, timedelta
from dataclasses import dataclass, field
from typing import List, Optional

# ─── Logging ─────────────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(name)s] %(levelname)s — %(message)s",
    datefmt="%H:%M:%S",
)

DB_PATH = "stockagentic.db"


# ═════════════════════════════════════════════════════════════════════════════
# 1. BASE DE DONNÉES
# ═════════════════════════════════════════════════════════════════════════════

def creer_base_de_donnees(db_path: str = DB_PATH) -> None:
    """Initialise la base SQLite et crée les 3 tables si elles n'existent pas."""
    conn = sqlite3.connect(db_path)
    cur  = conn.cursor()

    # ── Table : produits ──────────────────────────────────────────────────────
    cur.execute("""
        CREATE TABLE IF NOT EXISTS produits (
            id               INTEGER PRIMARY KEY AUTOINCREMENT,
            nom              TEXT    NOT NULL,
            categorie        TEXT    NOT NULL DEFAULT 'general',
            stock_initial    INTEGER NOT NULL DEFAULT 0,
            stock_actuel     INTEGER NOT NULL DEFAULT 0,
            seuil_critique   INTEGER NOT NULL DEFAULT 10,
            delai_livraison  INTEGER NOT NULL DEFAULT 3,
            unite            TEXT    NOT NULL DEFAULT 'pièce'
        )
    """)

    # ── Table : ventes ────────────────────────────────────────────────────────
    # quantite     → en unités  (pour le calcul de stock)
    # prix_unitaire→ en dirhams (pour le chiffre d'affaires)
    # montant      → quantite × prix_unitaire (en dirhams)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS ventes (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            produit_id    INTEGER NOT NULL,
            quantite      INTEGER NOT NULL,
            prix_unitaire REAL    NOT NULL DEFAULT 0.0,
            montant       REAL    NOT NULL DEFAULT 0.0,
            date          TEXT    NOT NULL,
            magasin_id    INTEGER NOT NULL DEFAULT 1,
            FOREIGN KEY (produit_id) REFERENCES produits(id)
        )
    """)

    # ── Table : commandes ─────────────────────────────────────────────────────
    # quantite_commandee → ce qu'on a demandé au fournisseur (unités)
    # quantite_recue     → ce qui est physiquement arrivé    (unités)
    # stock_reel = stock_initial - SUM(ventes.quantite) + SUM(commandes.quantite_recue)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS commandes (
            id                  INTEGER PRIMARY KEY AUTOINCREMENT,
            produit_id          INTEGER NOT NULL,
            quantite_commandee  INTEGER NOT NULL,
            quantite_recue      INTEGER NOT NULL DEFAULT 0,
            fournisseur         TEXT    NOT NULL,
            date_commande       TEXT    NOT NULL,
            date_livraison_est  TEXT,
            statut              TEXT    NOT NULL DEFAULT 'en_attente',
            FOREIGN KEY (produit_id) REFERENCES produits(id)
        )
    """)

    conn.commit()
    conn.close()
    logging.getLogger("DB").info("Base de données initialisée → %s", db_path)


def peupler_produits(db_path: str = DB_PATH) -> None:
    """Insère un catalogue de 50 produits si la table est vide."""
    conn = sqlite3.connect(db_path)
    cur  = conn.cursor()

    if cur.execute("SELECT COUNT(*) FROM produits").fetchone()[0] > 0:
        conn.close()
        return

    # (nom, categorie, stock_initial, stock_actuel, seuil_critique,
    #  delai_livraison, unite, prix_unitaire)
    catalogue = [
        # ── Épicerie ──────────────────────────────────────────────────────────
        ("Huile d'olive 1L",     "epicerie",   80,  80, 15, 3, "bouteille", 35.0),
        ("Farine de blé 1kg",    "epicerie",  120, 120, 20, 2, "sac",        8.5),
        ("Sucre roux 1kg",       "epicerie",   95,  95, 20, 2, "paquet",     9.0),
        ("Sel fin 500g",         "epicerie",   60,  60, 10, 3, "boîte",      4.0),
        ("Riz basmati 5kg",      "epicerie",   45,  45, 10, 4, "sac",       42.0),
        ("Pâtes spaghetti 500g", "epicerie",   70,  70, 15, 2, "paquet",     7.5),
        ("Couscous 1kg",         "epicerie",   55,  55, 12, 2, "paquet",    12.0),
        ("Lentilles 500g",       "epicerie",   40,  40, 10, 3, "paquet",     8.0),
        ("Pois chiches 500g",    "epicerie",   35,  35,  8, 3, "boîte",      9.5),
        ("Harissa 135g",         "epicerie",   25,  25,  5, 4, "tube",       6.0),
        # ── Boissons ──────────────────────────────────────────────────────────
        ("Eau minérale 1.5L",    "boisson",   200, 200, 40, 1, "bouteille",  4.5),
        ("Jus orange 1L",        "boisson",    90,  90, 20, 2, "brique",    12.0),
        ("Lait entier 1L",       "boisson",   150, 150, 30, 1, "brique",     7.5),
        ("Café moulu 250g",      "boisson",    60,  60, 12, 3, "paquet",    28.0),
        ("Thé vert 100 sachets", "boisson",    45,  45, 10, 3, "boîte",     18.0),
        ("Soda cola 33cl",       "boisson",   180, 180, 35, 1, "canette",    5.0),
        ("Eau gazeuse 1L",       "boisson",   110, 110, 25, 2, "bouteille",  5.5),
        ("Sirop grenadine 75cl", "boisson",    30,  30,  6, 4, "bouteille", 22.0),
        ("Chocolat chaud 400g",  "boisson",    40,  40,  8, 3, "boîte",     25.0),
        ("Lait végétal 1L",      "boisson",    35,  35,  8, 4, "brique",    14.0),
        # ── Produits frais ────────────────────────────────────────────────────
        ("Yaourt nature x4",     "frais",      80,  80, 20, 1, "pack",      11.0),
        ("Fromage frais 200g",   "frais",      50,  50, 12, 1, "pot",       16.0),
        ("Beurre 250g",          "frais",      70,  70, 15, 1, "plaquette", 18.0),
        ("Oeufs x12",            "frais",     100, 100, 20, 1, "boîte",     14.0),
        ("Poulet entier ~1.5kg", "frais",      30,  30,  8, 1, "pièce",     55.0),
        ("Viande hachée 500g",   "frais",      40,  40, 10, 1, "barquette", 38.0),
        ("Saumon 200g",          "frais",      25,  25,  6, 2, "tranche",   45.0),
        ("Tomates 1kg",          "frais",      60,  60, 15, 1, "filet",      8.0),
        ("Pommes de terre 2kg",  "frais",      75,  75, 15, 1, "sac",       12.0),
        ("Carottes 1kg",         "frais",      55,  55, 12, 1, "filet",      6.5),
        # ── Hygiène ───────────────────────────────────────────────────────────
        ("Savon liquide 500ml",  "hygiene",    55,  55, 10, 3, "flacon",    22.0),
        ("Shampoing 250ml",      "hygiene",    45,  45, 10, 3, "flacon",    28.0),
        ("Dentifrice 75ml",      "hygiene",    60,  60, 12, 3, "tube",      18.0),
        ("Brosse à dents",       "hygiene",    35,  35,  8, 4, "pièce",     12.0),
        ("Gel douche 400ml",     "hygiene",    50,  50, 10, 3, "flacon",    25.0),
        ("Déodorant 150ml",      "hygiene",    40,  40,  8, 3, "flacon",    32.0),
        ("Coton-tiges 100pcs",   "hygiene",    30,  30,  6, 4, "boîte",     10.0),
        ("Rasoirs jetables x5",  "hygiene",    25,  25,  5, 4, "paquet",    20.0),
        ("Mouchoirs x10",        "hygiene",    70,  70, 15, 2, "paquet",     8.0),
        ("Gel hydroalcoolique",  "hygiene",    45,  45, 10, 3, "flacon",    18.0),
        # ── Entretien ─────────────────────────────────────────────────────────
        ("Lessive liquide 3L",   "entretien",  40,  40,  8, 3, "bidon",     55.0),
        ("Liquide vaisselle 1L", "entretien",  55,  55, 12, 2, "flacon",    15.0),
        ("Nettoyant multi-surf.","entretien",  35,  35,  8, 3, "flacon",    18.0),
        ("Éponges x5",           "entretien",  30,  30,  6, 4, "paquet",    10.0),
        ("Sacs poubelle x20",    "entretien",  45,  45, 10, 3, "rouleau",   12.0),
        ("Papier toilette x6",   "entretien",  90,  90, 20, 2, "pack",      22.0),
        ("Essuie-tout x3",       "entretien",  55,  55, 12, 2, "pack",      16.0),
        ("Désinfectant sol 1L",  "entretien",  30,  30,  6, 4, "flacon",    20.0),
        ("Gants ménage M",       "entretien",  20,  20,  5, 4, "paire",      9.0),
        ("Cire parquet 500ml",   "entretien",  15,  15,  4, 5, "boîte",     28.0),
    ]

    cur.executemany(
        "INSERT INTO produits "
        "(nom, categorie, stock_initial, stock_actuel, seuil_critique, "
        "delai_livraison, unite) VALUES (?,?,?,?,?,?,?)",
        [c[:7] for c in catalogue],   # sans prix_unitaire (pas dans produits)
    )

    # Stocker les prix dans un dict pour le simulateur
    global PRIX_CATALOGUE
    PRIX_CATALOGUE = {c[0]: c[7] for c in catalogue}

    conn.commit()
    conn.close()
    logging.getLogger("DB").info("Catalogue de %d produits inséré.", len(catalogue))


# Prix par défaut si produit non trouvé dans le catalogue
PRIX_CATALOGUE: dict = {}


# ═════════════════════════════════════════════════════════════════════════════
# 2. SIMULATEUR DE VENTES
# ═════════════════════════════════════════════════════════════════════════════

class SimulateurVentes:
    """
    Génère des ventes réalistes pour tous les produits.
    - Variations weekend (+45%)
    - Distribution gaussienne
    - Enregistre quantite, prix_unitaire et montant dans ventes
    - Décrémente stock_actuel à chaque vente
    """

    CONSOMMATION_BASE = {
        "epicerie":  6,
        "boisson":  10,
        "frais":     8,
        "hygiene":   3,
        "entretien": 2,
        "general":   4,
    }
    FACTEUR_WEEKEND = 1.45

    def __init__(self, db_path: str = DB_PATH, nb_magasins: int = 10):
        self.db_path     = db_path
        self.nb_magasins = nb_magasins
        self.log         = logging.getLogger("Simulateur")

    def _facteur_jour(self, date: datetime) -> float:
        return self.FACTEUR_WEEKEND if date.weekday() >= 5 else 1.0

    def _prix_produit(self, produit_id: int, conn) -> float:
        """Retourne un prix unitaire simulé pour un produit."""
        row = conn.execute(
            "SELECT nom FROM produits WHERE id=?", (produit_id,)
        ).fetchone()
        if row and row[0] in PRIX_CATALOGUE:
            return PRIX_CATALOGUE[row[0]]
        return round(random.uniform(5.0, 50.0), 2)  # prix aléatoire si inconnu

    def generer_historique(self, nb_jours: int = 90) -> None:
        """Insère nb_jours de ventes historiques dans la base (si vide)."""
        conn = sqlite3.connect(self.db_path)
        cur  = conn.cursor()

        if cur.execute("SELECT COUNT(*) FROM ventes").fetchone()[0] > 0:
            conn.close()
            self.log.info("Historique déjà présent — simulation ignorée.")
            return

        produits    = cur.execute(
            "SELECT id, categorie FROM produits"
        ).fetchall()
        date_debut  = datetime.now() - timedelta(days=nb_jours)
        lignes: List[tuple] = []

        for jour in range(nb_jours):
            date_courante = date_debut + timedelta(days=jour)
            date_str      = date_courante.strftime("%Y-%m-%d")
            facteur       = self._facteur_jour(date_courante)

            for produit_id, categorie in produits:
                base = self.CONSOMMATION_BASE.get(categorie, 4)
                for magasin in range(1, self.nb_magasins + 1):
                    qte = max(0, int(random.gauss(base * facteur, base * 0.3)))
                    if qte > 0:
                        prix    = self._prix_produit(produit_id, conn)
                        montant = round(qte * prix, 2)
                        lignes.append((produit_id, qte, prix, montant, date_str, magasin))

        cur.executemany(
            "INSERT INTO ventes "
            "(produit_id, quantite, prix_unitaire, montant, date, magasin_id) "
            "VALUES (?,?,?,?,?,?)",
            lignes,
        )

        # Mettre à jour stock_actuel en déduisant seulement les 7 derniers jours.
        # Les 90 jours d'historique servent UNIQUEMENT à calculer ventes_moy_par_jour.
        # Déduire 90 jours viderait tout stock → tous critiques, ce qui est faux.
        cur.execute("""
            UPDATE produits
            SET stock_actuel = MAX(0, stock_initial - (
                SELECT COALESCE(SUM(v.quantite), 0)
                FROM ventes v
                WHERE v.produit_id = produits.id
                  AND v.date >= DATE('now', '-7 days')
            ))
        """)

        conn.commit()
        conn.close()
        self.log.info(
            "Historique généré : %d lignes sur %d jours, %d magasins.",
            len(lignes), nb_jours, self.nb_magasins,
        )

    def simuler_vente_temps_reel(self) -> None:
        """
        Simule les ventes en cours (appelé à chaque cycle du Moniteur).
        Enregistre quantite, prix_unitaire, montant dans ventes.
        Décrémente stock_actuel.
        """
        conn    = sqlite3.connect(self.db_path)
        cur     = conn.cursor()
        today   = datetime.now().strftime("%Y-%m-%d")
        facteur = self._facteur_jour(datetime.now())

        produits = cur.execute(
            "SELECT id, categorie, stock_actuel FROM produits"
        ).fetchall()

        for produit_id, categorie, stock in produits:
            if stock <= 0:
                continue
            base     = self.CONSOMMATION_BASE.get(categorie, 4)
            fraction = 30 / 86400      # 30s sur une journée de 86400s
            qte      = max(0, int(random.gauss(base * facteur * fraction * 10, 0.5)))
            if qte == 0:
                continue
            qte     = min(qte, stock)
            prix    = self._prix_produit(produit_id, conn)
            montant = round(qte * prix, 2)

            cur.execute(
                "INSERT INTO ventes "
                "(produit_id, quantite, prix_unitaire, montant, date, magasin_id) "
                "VALUES (?,?,?,?,?,?)",
                (produit_id, qte, prix, montant, today, random.randint(1, 10)),
            )
            cur.execute(
                "UPDATE produits SET stock_actuel = stock_actuel - ? WHERE id = ?",
                (qte, produit_id),
            )

        conn.commit()
        conn.close()


# ═════════════════════════════════════════════════════════════════════════════
# 3. DATACLASS — MESSAGE MONITEUR → PRÉVISIONNISTE
# ═════════════════════════════════════════════════════════════════════════════

@dataclass
class AlerteProduit:
    """Message envoyé par l'Agent Moniteur à l'Agent Prévisionniste."""
    produit_id:       int
    nom:              str
    categorie:        str
    stock_actuel:     int
    seuil_critique:   int
    delai_livraison:  int
    timestamp:        str = field(default_factory=lambda: datetime.now().isoformat())


# ═════════════════════════════════════════════════════════════════════════════
# 4. AGENT MONITEUR
# ═════════════════════════════════════════════════════════════════════════════

class AgentMoniteur(threading.Thread):
    """
    Cycle toutes les `intervalle` secondes :
      1. Simule des ventes en temps réel
      2. Lit stock_actuel depuis SQL
      3. Détecte les produits sous seuil critique
      4. Envoie une AlerteProduit dans la queue → Agent Prévisionniste
    """

    def __init__(
        self,
        queue_out:   queue.Queue,
        db_path:     str = DB_PATH,
        intervalle:  int = 30,
        simulateur:  Optional[SimulateurVentes] = None,
    ):
        super().__init__(name="AgentMoniteur", daemon=True)
        self.queue_out  = queue_out
        self.db_path    = db_path
        self.intervalle = intervalle
        self.simulateur = simulateur
        self._stop      = threading.Event()
        self.log        = logging.getLogger("AgentMoniteur")

    def stop(self) -> None:
        self._stop.set()

    def _lire_produits_critiques(self) -> List[dict]:
        """Retourne les produits dont stock_actuel ≤ seuil_critique."""
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        rows = conn.execute("""
            SELECT id, nom, categorie, stock_actuel,
                   seuil_critique, delai_livraison
            FROM   produits
            WHERE  stock_actuel <= seuil_critique
            ORDER  BY stock_actuel ASC
        """).fetchall()
        conn.close()
        return [dict(r) for r in rows]

    def _un_cycle(self) -> None:
        if self.simulateur:
            self.simulateur.simuler_vente_temps_reel()

        critiques = self._lire_produits_critiques()

        if not critiques:
            self.log.info("✅  Aucun produit sous seuil critique.")
            return

        self.log.warning("⚠️  %d produit(s) critique(s) détecté(s) !", len(critiques))

        for p in critiques:
            alerte = AlerteProduit(
                produit_id=p["id"],
                nom=p["nom"],
                categorie=p["categorie"],
                stock_actuel=p["stock_actuel"],
                seuil_critique=p["seuil_critique"],
                delai_livraison=p["delai_livraison"],
            )
            self.queue_out.put(alerte)
            self.log.warning(
                "  → ALERTE : [%-30s] stock=%d / seuil=%d",
                alerte.nom, alerte.stock_actuel, alerte.seuil_critique,
            )

    def run(self) -> None:
        self.log.info("Agent Moniteur démarré (intervalle=%ds)", self.intervalle)
        while not self._stop.is_set():
            try:
                self._un_cycle()
            except Exception as exc:
                self.log.error("Erreur : %s", exc, exc_info=True)
            self._stop.wait(timeout=self.intervalle)
        self.log.info("Agent Moniteur arrêté.")


# ═════════════════════════════════════════════════════════════════════════════
# 5. POINT D'ENTRÉE — TEST AUTONOME
# ═════════════════════════════════════════════════════════════════════════════

def main():
    print("\n" + "=" * 60)
    print("  StockAgentic — Partie Marwa (version corrigée)")
    print("=" * 60 + "\n")

    creer_base_de_donnees()
    peupler_produits()

    simulateur = SimulateurVentes(nb_magasins=10)
    simulateur.generer_historique(nb_jours=90)

    q = queue.Queue()
    agent = AgentMoniteur(queue_out=q, intervalle=30, simulateur=simulateur)
    agent.start()

    print("✅  Agent Moniteur démarré. Ctrl+C pour arrêter.\n")
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        print("\n🛑  Arrêt…")
        agent.stop()
        agent.join()
        print("Arrêt propre.")


if __name__ == "__main__":
    main()
