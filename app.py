"""
StockAgentic — Dashboard de test d'intégrité
=============================================
Lance avec : streamlit run app.py
"""

import streamlit as st
import sqlite3
import queue
import threading
import time
import pandas as pd
from datetime import datetime

from agent_moniteur import (
    creer_base_de_donnees, peupler_produits,
    SimulateurVentes, AgentMoniteur, DB_PATH
)
from agent_previsionniste import AgentPrevisionniste
from agent_decideur import AgentDecideur

# ─── Config page ─────────────────────────────────────────────────────────────
st.set_page_config(
    page_title="StockAgents — Test Intégrité",
    page_icon="🏪",
    layout="wide",
)

# ─── CSS ─────────────────────────────────────────────────────────────────────
st.markdown("""
<style>
    .main { background-color: #0f1923; }
    .stApp { background-color: #0f1923; color: #e8edf2; }
    .metric-card {
        background: #1a2e3b;
        border-radius: 10px;
        padding: 16px;
        border-left: 4px solid #00c4b4;
        margin-bottom: 10px;
    }
    .agent-card {
        background: #1a2e3b;
        border-radius: 10px;
        padding: 12px;
        margin: 6px 0;
    }
    .ok    { color: #00c4b4; font-weight: bold; }
    .warn  { color: #f0a500; font-weight: bold; }
    .error { color: #e74c3c; font-weight: bold; }
</style>
""", unsafe_allow_html=True)

# ─── Helpers SQL ─────────────────────────────────────────────────────────────
def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def table_existe(nom):
    conn = get_conn()
    res = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name=?", (nom,)
    ).fetchone()
    conn.close()
    return res is not None

def df_produits():
    conn = get_conn()
    df = pd.read_sql_query("""
        SELECT id, nom, categorie, stock_initial, stock_actuel,
               seuil_critique, delai_livraison, unite,
               CASE WHEN stock_actuel <= seuil_critique
                    THEN '🔴 CRITIQUE' ELSE '🟢 OK' END AS statut
        FROM produits ORDER BY stock_actuel ASC
    """, conn)
    conn.close()
    return df

def df_ventes():
    conn = get_conn()
    df = pd.read_sql_query("""
        SELECT v.id, p.nom, v.quantite, v.prix_unitaire, v.montant,
               v.date, v.magasin_id
        FROM ventes v JOIN produits p ON p.id = v.produit_id
        ORDER BY v.id DESC LIMIT 100
    """, conn)
    conn.close()
    return df

def df_commandes():
    conn = get_conn()
    df = pd.read_sql_query("""
        SELECT c.id, p.nom, c.quantite_commandee, c.quantite_recue,
               c.fournisseur, c.date_commande,
               c.date_livraison_est, c.statut
        FROM commandes c JOIN produits p ON p.id = c.produit_id
        ORDER BY c.id DESC
    """, conn)
    conn.close()
    return df

def compter(table):
    if not table_existe(table):
        return 0
    conn = get_conn()
    n = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
    conn.close()
    return n

def produits_critiques():
    if not table_existe("produits"):
        return 0
    conn = get_conn()
    n = conn.execute(
        "SELECT COUNT(*) FROM produits WHERE stock_actuel <= seuil_critique"
    ).fetchone()[0]
    conn.close()
    return n

# ─── Logs en mémoire ─────────────────────────────────────────────────────────
if "logs" not in st.session_state:
    st.session_state.logs = []

def ajouter_log(msg, niveau="info"):
    icone = {"info": "ℹ️", "ok": "✅", "warn": "⚠️", "error": "❌"}.get(niveau, "ℹ️")
    ts = datetime.now().strftime("%H:%M:%S")
    st.session_state.logs.insert(0, f"`{ts}` {icone} {msg}")
    if len(st.session_state.logs) > 50:
        st.session_state.logs = st.session_state.logs[:50]


# ═════════════════════════════════════════════════════════════════════════════
# TITRE
# ═════════════════════════════════════════════════════════════════════════════
st.markdown("## 🏪 StockAgents — Test d'Intégrité du Système")
st.markdown("Vérifiez que chaque agent fonctionne correctement et que les données sont cohérentes.")
st.divider()

# ═════════════════════════════════════════════════════════════════════════════
# SECTION 1 — INITIALISATION
# ═════════════════════════════════════════════════════════════════════════════
st.markdown("### 1️⃣ Initialisation de la Base de Données")

col1, col2, col3 = st.columns(3)

with col1:
    if st.button("🗄️ Créer la base + peupler", use_container_width=True):
        creer_base_de_donnees()
        peupler_produits()
        ajouter_log("Base créée + 50 produits insérés", "ok")
        st.success("Base initialisée !")

with col2:
    if st.button("📅 Générer historique 90 jours", use_container_width=True):
        if not table_existe("produits"):
            st.error("Créez d'abord la base.")
        else:
            sim = SimulateurVentes(nb_magasins=10)
            sim.generer_historique(nb_jours=90)
            ajouter_log("Historique 90 jours généré", "ok")
            st.success("Historique généré !")

with col3:
    if st.button("🗑️ Réinitialiser tout", use_container_width=True, type="secondary"):
        import os
        if os.path.exists(DB_PATH):
            os.remove(DB_PATH)
        st.session_state.logs = []
        ajouter_log("Base supprimée", "warn")
        st.warning("Base supprimée. Recréez-la.")

# ─── Métriques ────────────────────────────────────────────────────────────────
st.divider()
st.markdown("### 📊 État de la Base de Données")

m1, m2, m3, m4, m5 = st.columns(5)
m1.metric("🏷️ Produits",         compter("produits"))
m2.metric("🛒 Ventes",            compter("ventes"))
m3.metric("📦 Commandes",         compter("commandes"))
m4.metric("🔴 Produits critiques", produits_critiques())
m5.metric("⏳ Commandes en attente",
          0 if not table_existe("commandes") else
          get_conn().execute(
              "SELECT COUNT(*) FROM commandes WHERE statut='en_attente'"
          ).fetchone()[0])

# ═════════════════════════════════════════════════════════════════════════════
# SECTION 2 — TEST DES AGENTS
# ═════════════════════════════════════════════════════════════════════════════
st.divider()
st.markdown("### 2️⃣ Test des Agents")

col_a, col_b, col_c = st.columns(3)

# ── Agent Moniteur ────────────────────────────────────────────────────────────
with col_a:
    st.markdown("#### 🔍 Agent Moniteur")
    st.caption("Détecte les produits sous seuil critique")
    if st.button("▶ Lancer 1 cycle Moniteur", use_container_width=True):
        if not table_existe("produits"):
            st.error("Initialisez d'abord la base.")
        else:
            q_out = queue.Queue()
            sim   = SimulateurVentes(nb_magasins=10)
            agent = AgentMoniteur(queue_out=q_out, intervalle=999, simulateur=sim)
            agent._un_cycle()
            alertes = []
            while not q_out.empty():
                alertes.append(q_out.get())
            if alertes:
                ajouter_log(f"Moniteur : {len(alertes)} alertes générées", "warn")
                for a in alertes:
                    st.warning(f"⚠️ **{a.nom}** — stock={a.stock_actuel} / seuil={a.seuil_critique}")
            else:
                ajouter_log("Moniteur : aucun produit critique", "ok")
                st.success("✅ Aucun produit critique détecté")

# ── Agent Prévisionniste ──────────────────────────────────────────────────────
with col_b:
    st.markdown("#### 📈 Agent Prévisionniste")
    st.caption("Calcule les jours restants avant épuisement")
    if st.button("▶ Lancer Prévisionniste", use_container_width=True):
        if not table_existe("ventes"):
            st.error("Générez d'abord l'historique.")
        else:
            q_in  = queue.Queue()
            q_out = queue.Queue()

            # Charger les produits critiques
            conn = get_conn()
            critiques = conn.execute("""
                SELECT id, nom, categorie, stock_actuel,
                       seuil_critique, delai_livraison
                FROM produits WHERE stock_actuel <= seuil_critique
                LIMIT 5
            """).fetchall()
            conn.close()

            from agent_moniteur import AlerteProduit
            for p in critiques:
                q_in.put(AlerteProduit(
                    produit_id=p["id"], nom=p["nom"],
                    categorie=p["categorie"], stock_actuel=p["stock_actuel"],
                    seuil_critique=p["seuil_critique"],
                    delai_livraison=p["delai_livraison"],
                ))

            prev = AgentPrevisionniste(queue_in=q_in, queue_out=q_out)
            prev.start()
            time.sleep(1)
            prev.stop()

            previsions = []
            while not q_out.empty():
                previsions.append(q_out.get())

            if previsions:
                ajouter_log(f"Prévisionniste : {len(previsions)} prévisions", "ok")
                for p in previsions:
                    couleur = "🔴" if p.jours_restants < p.delai_livraison else "🟡"
                    st.info(
                        f"{couleur} **{p.nom}**\n\n"
                        f"Jours restants : **{p.jours_restants}j** | "
                        f"Vente moy : {p.ventes_moy_par_jour} unités/j"
                    )
            else:
                st.warning("Aucune prévision — pas de produits critiques")

# ── Agent Décideur ────────────────────────────────────────────────────────────
with col_c:
    st.markdown("#### 🛒 Agent Décideur")
    st.caption("Commande chez le meilleur fournisseur")
    if st.button("▶ Lancer Pipeline Complet", use_container_width=True, type="primary"):
        if not table_existe("ventes"):
            st.error("Générez d'abord l'historique.")
        else:
            q1 = queue.Queue()
            q2 = queue.Queue()
            q3 = queue.Queue()

            sim   = SimulateurVentes(nb_magasins=10)
            moniteur = AgentMoniteur(queue_out=q1, intervalle=999, simulateur=sim)
            prev     = AgentPrevisionniste(queue_in=q1, queue_out=q2)
            dec      = AgentDecideur(queue_in=q2, queue_out=q3)

            moniteur._un_cycle()
            prev.start()
            dec.start()
            time.sleep(2)
            prev.stop()
            dec.stop()

            commandes = []
            while not q3.empty():
                commandes.append(q3.get())

            if commandes:
                ajouter_log(f"Pipeline complet : {len(commandes)} commandes passées", "ok")
                for c in commandes:
                    st.success(
                        f"✅ **{c.nom}** → {c.quantite_commandee} unités "
                        f"chez **{c.fournisseur}** | "
                        f"{c.cout_total} MAD | livraison {c.date_livraison_est}"
                    )
            else:
                st.info("Aucune commande passée (pas de critique ou déjà commandé)")

# ═════════════════════════════════════════════════════════════════════════════
# SECTION 3 — VÉRIFICATION DES TABLES
# ═════════════════════════════════════════════════════════════════════════════
st.divider()
st.markdown("### 3️⃣ Vérification des Tables SQL")

tab1, tab2, tab3 = st.tabs(["🏷️ Produits", "🛒 Ventes (100 dernières)", "📦 Commandes"])

with tab1:
    if table_existe("produits") and compter("produits") > 0:
        df = df_produits()
        # Mettre en rouge les lignes critiques
        st.dataframe(
            df,
            use_container_width=True,
            column_config={
                "statut": st.column_config.TextColumn("Statut"),
                "stock_actuel": st.column_config.NumberColumn("Stock actuel", format="%d"),
                "stock_initial": st.column_config.NumberColumn("Stock initial", format="%d"),
            }
        )
        # Intégrité : stock_actuel <= stock_initial
        invalides = df[df["stock_actuel"] > df["stock_initial"]]
        if len(invalides) > 0:
            st.error(f"❌ {len(invalides)} produits avec stock_actuel > stock_initial !")
        else:
            st.success("✅ stock_actuel ≤ stock_initial pour tous les produits")
    else:
        st.info("Table vide — initialisez d'abord la base.")

with tab2:
    if table_existe("ventes") and compter("ventes") > 0:
        df = df_ventes()
        st.dataframe(df, use_container_width=True)
        # Intégrité : montant = quantite × prix_unitaire
        df["montant_calc"] = (df["quantite"] * df["prix_unitaire"]).round(2)
        erreurs = df[abs(df["montant"] - df["montant_calc"]) > 0.01]
        if len(erreurs) > 0:
            st.error(f"❌ {len(erreurs)} lignes avec montant ≠ quantite × prix_unitaire")
        else:
            st.success("✅ montant = quantite × prix_unitaire pour toutes les ventes")
    else:
        st.info("Table vide — générez l'historique.")

with tab3:
    if table_existe("commandes") and compter("commandes") > 0:
        df = df_commandes()
        st.dataframe(df, use_container_width=True)
        # Intégrité : quantite_recue <= quantite_commandee
        erreurs = df[df["quantite_recue"] > df["quantite_commandee"]]
        if len(erreurs) > 0:
            st.error(f"❌ {len(erreurs)} commandes avec quantite_recue > quantite_commandee")
        else:
            st.success("✅ quantite_recue ≤ quantite_commandee pour toutes les commandes")
    else:
        st.info("Aucune commande — lancez le pipeline complet.")

# ═════════════════════════════════════════════════════════════════════════════
# SECTION 4 — LOGS
# ═════════════════════════════════════════════════════════════════════════════
st.divider()
st.markdown("### 4️⃣ Journal des Actions")

if st.session_state.logs:
    for log in st.session_state.logs:
        st.markdown(log)
else:
    st.caption("Aucune action effectuée pour l'instant.")
