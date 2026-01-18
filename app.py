import streamlit as st 
import mysql.connector
import pandas as pd
from generate_exam_schedule import generer_edt  # script de génération de l'EDT

# ---------------------------
# Connexion MySQL
# ---------------------------
def get_connection():
    return mysql.connector.connect(
        host="localhost",
        port=3307,
        user="root",
        password="00000000",
        database="edt_universitaire"
    )

# ---------------------------
# Authentification
# ---------------------------
def authenticate(matricule):
    conn = get_connection()
    cursor = conn.cursor(dictionary=True)
    cursor.execute("SELECT * FROM utilisateurs WHERE matricule=%s", (matricule,))
    user = cursor.fetchone()
    cursor.close()
    conn.close()
    return user

# ---------------------------
# Admin : Génération EDT + optimisation + détection conflits
# ---------------------------
def page_admin(user):
    st.header(f"Bienvenue Admin ({user['matricule']})")
    conn = get_connection()
    cursor = conn.cursor(dictionary=True)

    # Choisir Département
    cursor.execute("SELECT id, nom FROM departements")
    departements = cursor.fetchall()
    dept_options = {d['nom']: d['id'] for d in departements}
    dept_nom = st.selectbox("Choisir un département", list(dept_options.keys()))
    dept_id = dept_options[dept_nom]

    # Choisir Formation
    cursor.execute("SELECT id, nom FROM formations WHERE dept_id=%s", (dept_id,))
    formations = cursor.fetchall()
    formation_options = {f['nom']: f['id'] for f in formations}
    formation_nom = st.selectbox("Choisir une formation", list(formation_options.keys()))
    formation_id = formation_options[formation_nom]

    st.subheader("📝 Génération automatique de l'EDT et optimisation")
    if st.button("Générer EDT"):
        generer_edt(formation_id)
        st.success("✅ EDT généré avec succès !")

        # Récupérer examens
        cursor.execute("""
            SELECT e.id, e.module_id, e.prof_id, e.salle_id, e.date_heure
            FROM examens e
            JOIN modules m ON e.module_id=m.id
            WHERE m.formation_id=%s
        """, (formation_id,))
        examens = cursor.fetchall()

        # Optimisation simple des salles et équilibrage profs
        cursor.execute("SELECT id FROM professeurs")
        profs = [p['id'] for p in cursor.fetchall()]
        nb_examens = len(examens)
        nb_profs = len(profs)
        idx = 0
        for exam in examens:
            prof_id = profs[idx % nb_profs]
            cursor.execute("UPDATE examens SET prof_id=%s WHERE id=%s", (prof_id, exam['id']))
            idx += 1
        conn.commit()
        st.success("✅ Surveillances équilibrées")

        # Vérification contraintes
        st.subheader("⚠ Vérification des contraintes")
        # Étudiants
        cursor.execute("""
            SELECT i.etudiant_id, DATE(e.date_heure) AS date_exam, COUNT(*) AS nb_examens
            FROM examens e
            JOIN inscriptions i ON i.module_id=e.module_id
            GROUP BY i.etudiant_id, DATE(e.date_heure)
            HAVING COUNT(*) > 1
        """)
        df_students = pd.DataFrame(cursor.fetchall())
        if df_students.empty:
            st.success("1 examen/jour par étudiant respecté")
        else:
            st.warning("⚠ Étudiants avec >1 examen/jour :")
            st.dataframe(df_students)

        # Professeurs
        cursor.execute("""
            SELECT e.prof_id, DATE(e.date_heure) AS date_exam, COUNT(*) AS nb_examens
            FROM examens e
            GROUP BY e.prof_id, DATE(e.date_heure)
            HAVING COUNT(*) > 3
        """)
        df_profs = pd.DataFrame(cursor.fetchall())
        if df_profs.empty:
            st.success("Max 3 examens/jour par professeur respecté")
        else:
            st.warning("⚠ Professeurs avec >3 examens/jour :")
            st.dataframe(df_profs)

        # Salles
        cursor.execute("""
            SELECT e.id AS examen_id, COUNT(i.etudiant_id) AS nb_etudiants, s.capacite, s.nom AS salle
            FROM examens e
            JOIN inscriptions i ON i.module_id = e.module_id
            JOIN lieu_examen s ON s.id = e.salle_id
            GROUP BY e.id
            HAVING nb_etudiants > capacite
        """)
        df_salles = pd.DataFrame(cursor.fetchall())
        if df_salles.empty:
            st.success("Capacité des salles respectée")
        else:
            st.warning("⚠ Salles surchargées :")
            st.dataframe(df_salles)

        # Affichage EDT
        cursor.execute("""
            SELECT m.nom AS module, e.date_heure, s.nom AS salle, p.nom AS professeur
            FROM examens e
            JOIN modules m ON e.module_id = m.id
            JOIN lieu_examen s ON e.salle_id = s.id
            JOIN professeurs p ON e.prof_id = p.id
            WHERE m.formation_id=%s
            ORDER BY e.date_heure
        """, (formation_id,))
        edt_df = pd.DataFrame(cursor.fetchall())
        if not edt_df.empty:
            st.subheader(f"📅 Emploi du temps pour {formation_nom}")
            st.dataframe(edt_df)
        else:
            st.warning("Aucun examen trouvé pour cette formation.")

    cursor.close()
    conn.close()

# ---------------------------
# Doyen : Vue stratégique globale
# ---------------------------
def page_doyen(user):
    st.header(f"Bienvenue Doyen ({user['matricule']})")
    st.subheader("📊 Vue stratégique globale")
    conn = get_connection()
    cursor = conn.cursor(dictionary=True)

    # Occupation globale des salles
    cursor.execute("""
        SELECT s.nom AS salle, COUNT(e.id) AS nb_examens
        FROM lieu_examen s
        LEFT JOIN examens e ON e.salle_id = s.id
        GROUP BY s.id
    """)
    df_salles = pd.DataFrame(cursor.fetchall())
    st.subheader("Occupation des salles")
    st.dataframe(df_salles)

    # Nombre examens par département
    cursor.execute("""
        SELECT f.dept_id, COUNT(*) AS nb_examens
        FROM examens e
        JOIN modules m ON e.module_id = m.id
        JOIN formations f ON m.formation_id = f.id
        GROUP BY f.dept_id
    """)
    df_conflicts = pd.DataFrame(cursor.fetchall())
    st.subheader("Nombre d'examens par département")
    st.dataframe(df_conflicts)

    cursor.close()
    conn.close()

# ---------------------------
# Étudiant : consultation planning
# ---------------------------
def page_etudiant(user):
    st.header(f"Bienvenue Étudiant ({user['matricule']})")
    st.subheader("📅 Votre planning des examens")
    conn = get_connection()
    cursor = conn.cursor(dictionary=True)

    cursor.execute("""
        SELECT f.id AS formation_id, f.nom AS formation, d.nom AS dept_nom
        FROM formations f
        JOIN departements d ON f.dept_id=d.id
        WHERE f.id=(SELECT formation_id FROM etudiants WHERE id=%s)
    """, (user['ref_id'],))
    formation = cursor.fetchone()
    st.write(f"**Département :** {formation['dept_nom']}")
    st.write(f"**Formation :** {formation['formation']}")

    cursor.execute("""
        SELECT m.nom AS module, e.date_heure, s.nom AS salle, p.nom AS prof
        FROM examens e
        JOIN modules m ON e.module_id=m.id
        JOIN lieu_examen s ON e.salle_id=s.id
        JOIN professeurs p ON e.prof_id=p.id
        JOIN inscriptions i ON i.module_id=m.id
        WHERE i.etudiant_id=%s
        ORDER BY e.date_heure
    """, (user['ref_id'],))
    df = pd.DataFrame(cursor.fetchall())
    st.dataframe(df)

    cursor.close()
    conn.close()

# ---------------------------
# Professeur : consultation planning
# ---------------------------
def page_professeur(user):
    st.header(f"Bienvenue Professeur ({user['matricule']})")
    st.subheader("📅 Votre planning des examens à surveiller")
    conn = get_connection()
    cursor = conn.cursor(dictionary=True)

    cursor.execute("SELECT id, nom FROM departements")
    departements = cursor.fetchall()
    dept_list = [d['nom'] for d in departements]
    selected_dept = st.selectbox("Filtrer par département (optionnel)", ["Tous"] + dept_list)

    query = """
        SELECT m.nom AS module, e.date_heure, s.nom AS salle, f.nom AS formation
        FROM examens e
        JOIN modules m ON e.module_id=m.id
        JOIN lieu_examen s ON e.salle_id=s.id
        JOIN formations f ON m.formation_id=f.id
        WHERE e.prof_id=%s
    """
    params = [user['ref_id']]
    if selected_dept != "Tous":
        query += " AND f.dept_id=(SELECT id FROM departements WHERE nom=%s)"
        params.append(selected_dept)
    query += " ORDER BY e.date_heure"
    cursor.execute(query, params)
    df = pd.DataFrame(cursor.fetchall())
    st.dataframe(df)

    cursor.close()
    conn.close()

# ---------------------------
# Chef de département : validation + stats + conflits
# ---------------------------
def page_chef_dept(user):
    st.header(f"Bienvenue Chef de département ({user['matricule']})")
    conn = get_connection()
    cursor = conn.cursor(dictionary=True)

    # Récupérer département
    cursor.execute("SELECT dept_id FROM chefs_dept WHERE id=%s", (user['ref_id'],))
    dept_id = cursor.fetchone()['dept_id']

    # Formations du département
    cursor.execute("SELECT id, nom FROM formations WHERE dept_id=%s", (dept_id,))
    formations = cursor.fetchall()
    formation_options = {f['nom']: f['id'] for f in formations}
    formation_nom = st.selectbox("Choisir une formation", list(formation_options.keys()))
    formation_id = formation_options[formation_nom]

    st.subheader("📊 Statistiques et détection des conflits")

    # Examens de la formation
    cursor.execute("""
        SELECT e.id, e.module_id, e.prof_id, e.salle_id, e.date_heure
        FROM examens e
        JOIN modules m ON e.module_id = m.id
        WHERE m.formation_id=%s
    """, (formation_id,))
    examens = cursor.fetchall()

    # Conflits étudiants
    cursor.execute("""
        SELECT i.etudiant_id, DATE(e.date_heure) AS date_exam, COUNT(*) AS nb_examens
        FROM examens e
        JOIN inscriptions i ON i.module_id=e.module_id
        JOIN modules m ON e.module_id = m.id
        WHERE m.formation_id=%s
        GROUP BY i.etudiant_id, DATE(e.date_heure)
        HAVING COUNT(*) > 1
    """, (formation_id,))
    df_students = pd.DataFrame(cursor.fetchall())
    if df_students.empty:
        st.success("✅ 1 examen/jour par étudiant respecté")
    else:
        st.warning("⚠ Étudiants avec >1 examen/jour :")
        st.dataframe(df_students)

    # Conflits professeurs
    cursor.execute("""
        SELECT e.prof_id, DATE(e.date_heure) AS date_exam, COUNT(*) AS nb_examens
        FROM examens e
        JOIN modules m ON e.module_id = m.id
        WHERE m.formation_id=%s
        GROUP BY e.prof_id, DATE(e.date_heure)
        HAVING COUNT(*) > 3
    """, (formation_id,))
    df_profs = pd.DataFrame(cursor.fetchall())
    if df_profs.empty:
        st.success("✅ Max 3 examens/jour par professeur respecté")
    else:
        st.warning("⚠ Professeurs avec >3 examens/jour :")
        st.dataframe(df_profs)

    # Conflits salles
    cursor.execute("""
        SELECT e.id AS examen_id, COUNT(i.etudiant_id) AS nb_etudiants, s.capacite, s.nom AS salle
        FROM examens e
        JOIN inscriptions i ON i.module_id = e.module_id
        JOIN modules m ON e.module_id = m.id
        JOIN lieu_examen s ON e.salle_id = s.id
        WHERE m.formation_id=%s
        GROUP BY e.id
        HAVING nb_etudiants > capacite
    """, (formation_id,))
    df_salles = pd.DataFrame(cursor.fetchall())
    if df_salles.empty:
        st.success("✅ Capacité des salles respectée")
    else:
        st.warning("⚠ Salles surchargées :")
        st.dataframe(df_salles)

    # Affichage EDT
    cursor.execute("""
        SELECT m.nom AS module, e.date_heure, s.nom AS salle, p.nom AS professeur
        FROM examens e
        JOIN modules m ON e.module_id = m.id
        JOIN lieu_examen s ON e.salle_id = s.id
        JOIN professeurs p ON e.prof_id = p.id
        WHERE m.formation_id=%s
        ORDER BY e.date_heure
    """, (formation_id,))
    edt_df = pd.DataFrame(cursor.fetchall())
    if not edt_df.empty:
        st.subheader(f"📅 Emploi du temps pour {formation_nom}")
        st.dataframe(edt_df)
    else:
        st.warning("Aucun examen trouvé pour cette formation.")

    cursor.close()
    conn.close()

# ---------------------------
# Main
# ---------------------------
def main():
    st.title("Plateforme Optimisation Emplois du Temps d'Examens")
    if "user" not in st.session_state:
        st.session_state.user = None

    if st.session_state.user is None:
        st.subheader("🔐 Connexion")
        matricule = st.text_input("Matricule")
        if st.button("Se connecter"):
            user = authenticate(matricule)
            if user:
                st.session_state.user = user
                st.success(f"Connecté en tant que {user['role']}")
            else:
                st.error("Matricule invalide")
    else:
        user = st.session_state.user
        role = user['role']

        if role == "admin":
            page_admin(user)
        elif role == "doyen":
            page_doyen(user)
        elif role == "etudiant":
            page_etudiant(user)
        elif role == "prof":
            page_professeur(user)
        elif role == "chef_dept":
            page_chef_dept(user)

        if st.button("Se déconnecter"):
            st.session_state.user = None
            st.session_state.rerun = True
            st.stop()

if __name__ == "__main__":
    main()
