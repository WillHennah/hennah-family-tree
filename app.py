"""Family Tree: initial Streamlit app backed by Supabase."""
from datetime import date

import pandas as pd
import streamlit as st
from supabase import create_client

st.set_page_config(page_title="Family Tree", page_icon="🌳", layout="wide")


def get_supabase():
    # Never cache an authenticated client globally across users.
    if "supabase_client" not in st.session_state:
        st.session_state.supabase_client = create_client(
            st.secrets["SUPABASE_URL"], st.secrets["SUPABASE_KEY"]
        )
    return st.session_state.supabase_client


supabase = get_supabase()


def is_authenticated():
    try:
        response = supabase.auth.get_user()
        return response.user is not None
    except Exception:
        return False


def login():
    st.title("🌳 Family Tree")
    st.subheader("Sign in")
    with st.form("login_form"):
        email = st.text_input("Email")
        password = st.text_input("Password", type="password")
        submitted = st.form_submit_button("Sign in")
    if submitted:
        if not email.strip() or not password:
            st.error("Enter your email and password.")
            return
        try:
            response = supabase.auth.sign_in_with_password(
                {"email": email.strip(), "password": password}
            )
            if response.user:
                st.rerun()
            else:
                st.error("Sign in was unsuccessful.")
        except Exception as exc:
            st.error(f"Sign in failed: {exc}")


def logout():
    try:
        supabase.auth.sign_out()
    except Exception as exc:
        st.warning(f"Sign-out request failed: {exc}")
    finally:
        st.session_state.pop("supabase_client", None)
        st.rerun()


def add_person():
    st.header("➕ Add a person")
    with st.form("add_person_form", clear_on_submit=True):
        left, right = st.columns(2)
        with left:
            first_name = st.text_input("First name *")
            last_name = st.text_input("Last name *")
            dob = st.date_input(
                "Date of birth *", value=None,
                min_value=date(1500, 1, 1), max_value=date.today(),
                format="DD/MM/YYYY",
            )
        with right:
            dod = st.date_input(
                "Date of death", value=None,
                min_value=date(1500, 1, 1), max_value=date.today(),
                format="DD/MM/YYYY",
            )
            sex = st.selectbox("Sex", ["Unknown", "Male", "Female", "Other"])
            notes = st.text_area("Notes")
        submitted = st.form_submit_button("Save person", type="primary")

    if not submitted:
        return
    if not first_name.strip() or not last_name.strip():
        st.error("First name and last name are required.")
        return
    if dob is None:
        st.error("Date of birth is required.")
        return
    if dod is not None and dod < dob:
        st.error("Date of death cannot be before date of birth.")
        return

    record = {
        "first_name": first_name.strip(),
        "last_name": last_name.strip(),
        "date_of_birth": dob.isoformat(),
        "date_of_death": dod.isoformat() if dod else None,
        "sex": sex,
        "notes": notes.strip() or None,
    }
    try:
        result = supabase.table("people").insert(record).execute()
        if result.data:
            st.success(f"{record['first_name']} {record['last_name']} added successfully!")
        else:
            st.warning("No record was returned. Check the people table in Supabase.")
    except Exception as exc:
        st.error(f"Could not save person: {exc}")


def view_people():
    st.header("👥 People")
    st.caption("Initial view displays up to 1,000 records. Pagination will be added later.")
    try:
        response = (
            supabase.table("people")
            .select("person_id,first_name,last_name,date_of_birth,date_of_death,sex")
            .order("last_name")
            .limit(1000)
            .execute()
        )
        if not response.data:
            st.info("No people have been added yet.")
            return
        df = pd.DataFrame(response.data)
        search = st.text_input("Search by name")
        if search.strip():
            query = search.strip()
            mask = (
                df["first_name"].str.contains(query, case=False, regex=False, na=False)
                | df["last_name"].str.contains(query, case=False, regex=False, na=False)
            )
            df = df.loc[mask]
        st.dataframe(
            df[["first_name", "last_name", "date_of_birth", "date_of_death", "sex"]],
            use_container_width=True,
            hide_index=True,
        )
    except Exception as exc:
        st.error(f"Could not load people: {exc}")


def main():
    if not is_authenticated():
        login()
        return
    st.sidebar.title("🌳 Family Tree")
    page = st.sidebar.radio("Navigation", ["People", "Add person"])
    st.sidebar.divider()
    if st.sidebar.button("Sign out"):
        logout()
    if page == "People":
        view_people()
    else:
        add_person()


if __name__ == "__main__":
    main()
