import streamlit as st
from supabase import create_client
from datetime import date
import pandas as pd

# ==========================================
# PAGE CONFIGURATION
# ==========================================

st.set_page_config(
    page_title="Family Tree",
    page_icon="🌳",
    layout="wide"
)

# ==========================================
# SUPABASE CONNECTION
# ==========================================

@st.cache_resource
def init_supabase():
    return create_client(
        st.secrets["SUPABASE_URL"],
        st.secrets["SUPABASE_KEY"]
    )


def get_supabase():
    # Each Streamlit session gets its own client.
    # This prevents authentication sessions being
    # shared between different users.
    if "supabase" not in st.session_state:
        st.session_state.supabase = create_client(
            st.secrets["SUPABASE_URL"],
            st.secrets["SUPABASE_KEY"]
        )

    return st.session_state.supabase


supabase = get_supabase()


# ==========================================
# AUTHENTICATION
# ==========================================

def login():

    st.title("🌳 Family Tree")
    st.subheader("Login")

    with st.form("login_form"):

        email = st.text_input("Email")
        password = st.text_input(
            "Password",
            type="password"
        )

        submitted = st.form_submit_button("Login")

        if submitted:

            try:
                response = supabase.auth.sign_in_with_password({
                    "email": email,
                    "password": password
                })

                if response.user:
                    st.session_state.logged_in = True
                    st.rerun()

            except Exception as e:
                st.error(f"Login failed: {e}")


def logout():

    supabase.auth.sign_out()

    st.session_state.logged_in = False
    st.rerun()


# ==========================================
# ADD PERSON
# ==========================================

def add_person():

    st.header("➕ Add a person")

    with st.form("add_person_form"):

        col1, col2 = st.columns(2)

        with col1:
            first_name = st.text_input("First name *")
            last_name = st.text_input("Last name *")
            dob = st.date_input(
                "Date of birth *",
                value=None,
                min_value=date(1500, 1, 1),
                max_value=date.today(),
                format="DD/MM/YYYY"
            )

        with col2:
            dod = st.date_input(
                "Date of death",
                value=None,
                min_value=date(1500, 1, 1),
                max_value=date.today(),
                format="DD/MM/YYYY"
            )

            sex = st.selectbox(
                "Sex",
                ["Unknown", "Male", "Female", "Other"]
            )

            notes = st.text_area("Notes")

        submitted = st.form_submit_button(
            "Save person",
            type="primary"
        )

        if submitted:

            if not first_name.strip():
                st.error("First name is required.")
                return

            if not last_name.strip():
                st.error("Last name is required.")
                return

            if dob is None:
                st.error("Date of birth is required.")
                return

            if dod is not None and dod < dob:
                st.error(
                    "Date of death cannot be before date of birth."
                )
                return

            person = {
                "first_name": first_name.strip(),
                "last_name": last_name.strip(),
                "date_of_birth": dob.isoformat(),
                "date_of_death": (
                    dod.isoformat() if dod else None
                ),
                "sex": sex,
                "notes": notes.strip() or None
            }

            try:

                response = (
                    supabase.table("people")
                    .insert(person)
                    .execute()
                )

                if response.data:
                    st.success(
                        f"{first_name} {last_name} added successfully!"
                    )

            except Exception as e:
                st.error(f"Could not save person: {e}")


# ==========================================
# VIEW PEOPLE
# ==========================================

def view_people():

    st.header("👥 People")

    try:

        response = (
            supabase.table("people")
            .select("*")
            .order("last_name")
            .execute()
        )

        if not response.data:
            st.info("No people have been added yet.")
            return

        df = pd.DataFrame(response.data)

        search = st.text_input(
            "Search by name",
            placeholder="Enter a first or last name"
        )

        if search:

            mask = (
                df["first_name"]
                .str.contains(search, case=False, regex=False, na=False)
                |
                df["last_name"]
                .str.contains(search, case=False, regex=False, na=False)
            )

            df = df[mask]

        display_columns = [
            "first_name",
            "last_name",
            "date_of_birth",
            "date_of_death",
            "sex"
        ]

        st.dataframe(
            df[display_columns],
            use_container_width=True,
            hide_index=True
        )

    except Exception as e:
        st.error(f"Could not load people: {e}")


# ==========================================
# MAIN APPLICATION
# ==========================================

def main():

    if not st.session_state.get("logged_in", False):
        login()
        return

    st.sidebar.title("🌳 Family Tree")

    page = st.sidebar.radio(
        "Navigation",
        ["People", "Add person"]
    )

    st.sidebar.divider()

    if st.sidebar.button("Logout"):
        logout()

    if page == "People":
        view_people()

    elif page == "Add person":
        add_person