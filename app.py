"""Family Tree, Streamlit + Supabase. Run locally: streamlit run app.py"""

from datetime import date
from io import BytesIO
import json

import pandas as pd
import streamlit as st
from supabase import create_client

st.set_page_config(page_title="Family Tree", page_icon="🌳", layout="wide")
MIN_DATE = date(1500, 1, 1)
SEX = ["Unknown", "Male", "Female", "Other"]
PARENT_TYPES = ["Biological", "Adoptive", "Step-parent", "Foster", "Unknown"]
CONFIDENCE = ["Confirmed", "Probable", "Possible"]
PARTNER_TYPES = ["Marriage", "Civil partnership", "Unmarried partnership", "Unknown"]
END_REASONS = ["Not specified", "Divorce", "Separation", "Death", "Annulment", "Unknown"]
FIELDS = ["first_name", "middle_names", "last_name", "birth_surname", "sex",
          "date_of_birth", "place_of_birth", "date_of_death", "place_of_death",
          "burial_place", "occupation", "places_lived", "biography", "notes"]

def db():
    # A separate authenticated client per Streamlit browser session.
    if "client" not in st.session_state:
        st.session_state.client = create_client(st.secrets["SUPABASE_URL"], st.secrets["SUPABASE_KEY"])
    return st.session_state.client

def signed_in():
    try:
        return db().auth.get_user().user is not None
    except Exception:
        return False

def login():
    st.title("🌳 Family Tree")
    with st.form("login"):
        email = st.text_input("Email")
        password = st.text_input("Password", type="password")
        submit = st.form_submit_button("Sign in")
    if submit:
        try:
            db().auth.sign_in_with_password({"email": email.strip(), "password": password})
            st.rerun()
        except Exception as exc:
            st.error(f"Sign in failed: {exc}")

def logout():
    try:
        db().auth.sign_out()
    finally:
        st.session_state.pop("client", None)
        st.rerun()

def fetch(table, columns="*", limit=1000):
    # Initial version is limited to 1,000 rows per table; add server-side paging later.
    return db().table(table).select(columns).limit(limit).execute().data or []

def people():
    return sorted(fetch("people"), key=lambda p: (p["last_name"].casefold(), p["first_name"].casefold(), p["date_of_birth"]))

def person_label(p):
    return f"{p['first_name']} {p['last_name']} ({p['date_of_birth']}) · {p['person_id'][:8]}"

def choose_person(label, entries, key, exclude=None):
    options = [p for p in entries if p["person_id"] != exclude]
    ids = [None] + [p["person_id"] for p in options]
    labels = {p["person_id"]: person_label(p) for p in options}
    return st.selectbox(label, ids, format_func=lambda x: labels.get(x, "Select a person…"), key=key)

def text_or_none(value):
    return value.strip() or None

def date_or_none(value):
    return value.isoformat() if value else None

def parse_date(value):
    return date.fromisoformat(value) if value else None

def person_fields(prefix, existing=None):
    p = existing or {}
    st.markdown("#### Personal details")
    a, b = st.columns(2)
    with a:
        first = st.text_input("First name *", value=p.get("first_name") or "", key=prefix+"first")
        middle = st.text_input("Middle name(s)", value=p.get("middle_names") or "", key=prefix+"middle")
        last = st.text_input("Last name *", value=p.get("last_name") or "", key=prefix+"last")
        birth_surname = st.text_input("Birth surname", value=p.get("birth_surname") or "", key=prefix+"birthsurname")
        sex = st.selectbox("Sex", SEX, index=SEX.index(p.get("sex")) if p.get("sex") in SEX else 0, key=prefix+"sex")
    with b:
        dob = st.date_input("Date of birth *", value=parse_date(p.get("date_of_birth")), min_value=MIN_DATE, max_value=date.today(), format="DD/MM/YYYY", key=prefix+"dob")
        pob = st.text_input("Place of birth", value=p.get("place_of_birth") or "", key=prefix+"pob")
        dod = st.date_input("Date of death", value=parse_date(p.get("date_of_death")), min_value=MIN_DATE, max_value=date.today(), format="DD/MM/YYYY", key=prefix+"dod")
        pod = st.text_input("Place of death", value=p.get("place_of_death") or "", key=prefix+"pod")
        burial = st.text_input("Burial place", value=p.get("burial_place") or "", key=prefix+"burial")
    st.markdown("#### Life history")
    occupation = st.text_input("Occupation(s)", value=p.get("occupation") or "", key=prefix+"occupation")
    places = st.text_area("Places lived", value=p.get("places_lived") or "", key=prefix+"places")
    biography = st.text_area("Biography", value=p.get("biography") or "", key=prefix+"bio", height=130)
    notes = st.text_area("Additional notes", value=p.get("notes") or "", key=prefix+"notes")
    return dict(first_name=first.strip(), middle_names=text_or_none(middle), last_name=last.strip(),
                birth_surname=text_or_none(birth_surname), sex=sex, date_of_birth=date_or_none(dob),
                place_of_birth=text_or_none(pob), date_of_death=date_or_none(dod),
                place_of_death=text_or_none(pod), burial_place=text_or_none(burial),
                occupation=text_or_none(occupation), places_lived=text_or_none(places),
                biography=text_or_none(biography), notes=text_or_none(notes))

def validate_person(record):
    if not record["first_name"] or not record["last_name"] or not record["date_of_birth"]:
        return "First name, last name and date of birth are required."
    if record["date_of_death"] and record["date_of_death"] < record["date_of_birth"]:
        return "Date of death cannot be earlier than date of birth."
    return None

def add_person():
    st.header("➕ Add a person")
    st.caption("Only first name, last name and date of birth are required. Relationships and stories can be added immediately after saving.")
    with st.form("new_person"):
        record = person_fields("new_")
        allow_duplicate = st.checkbox("Save even if an exact name and birth-date match exists")
        submit = st.form_submit_button("Save person", type="primary")
    if submit:
        error = validate_person(record)
        if error:
            st.error(error)
            return
        try:
            matches = db().table("people").select("person_id,first_name,last_name,date_of_birth").eq("date_of_birth", record["date_of_birth"]).ilike("first_name", record["first_name"]).ilike("last_name", record["last_name"]).execute().data or []
            if matches and not allow_duplicate:
                st.warning("Possible duplicate found. Review the People page, or tick the override checkbox if this is a different individual.")
                return
            result = db().table("people").insert(record).execute()
            if result.data:
                st.success(f"Saved {record['first_name']} {record['last_name']}.")
                st.info("Open Relationships or Stories to add more information about this person.")
            else:
                st.warning("No record was returned; check Supabase before trying again.")
        except Exception as exc:
            st.error(f"Could not save person: {exc}")

def view_people(entries):
    st.header("👥 People")
    if not entries:
        st.info("No people yet.")
        return
    query = st.text_input("Search names", key="people_search").strip().casefold()
    rows = [p for p in entries if query in (p["first_name"]+" "+p["last_name"]+" "+(p.get("middle_names") or "")).casefold()]
    cols = ["first_name", "middle_names", "last_name", "birth_surname", "date_of_birth", "date_of_death", "place_of_birth", "sex"]
    st.dataframe(pd.DataFrame(rows, columns=cols), hide_index=True, width='stretch')
    st.caption("Displays up to 1,000 people. Export and server-side search can be expanded later.")

def edit_person(entries):
    st.header("✏️ Edit a person")
    chosen = choose_person("Person to edit", entries, "edit_choose")
    if not chosen:
        return
    original = next(p for p in entries if p["person_id"] == chosen)
    # Keyed form changes when person changes, preventing another person's values carrying over.
    with st.form("edit_"+chosen):
        record = person_fields("edit_"+chosen+"_", original)
        submit = st.form_submit_button("Save changes", type="primary")
    if submit:
        error = validate_person(record)
        if error:
            st.error(error)
            return
        try:
            db().table("people").update(record).eq("person_id", chosen).execute()
            st.success("Changes saved. Refresh the page to see updated labels elsewhere.")
        except Exception as exc:
            st.error(f"Could not update person: {exc}")

def parent_relationship(entries):
    st.subheader("Parent and child")
    with st.form("add_parent_child"):
        parent = choose_person("Parent", entries, "pc_parent")
        child = choose_person("Child", entries, "pc_child")
        kind = st.selectbox("Parent relationship type", PARENT_TYPES)
        confidence = st.selectbox("Confidence", CONFIDENCE, key="pc_confidence")
        submit = st.form_submit_button("Add parent-child relationship")
    if submit:
        if not parent or not child or parent == child:
            st.error("Select two different people.")
            return
        try:
            # Reject an ancestry cycle, including multi-generation loops.
            edges = fetch("parent_child", "parent_id,child_id")
            graph = {}
            for e in edges:
                graph.setdefault(e["parent_id"], set()).add(e["child_id"])
            stack, visited = [child], set()
            while stack:
                node = stack.pop()
                if node == parent:
                    st.error("This would create a cycle in the family tree.")
                    return
                if node not in visited:
                    visited.add(node)
                    stack.extend(graph.get(node, []))
            db().table("parent_child").insert({"parent_id": parent, "child_id": child,
                "relationship_type": kind, "confidence": confidence}).execute()
            st.success("Parent-child relationship saved.")
        except Exception as exc:
            st.error(f"Could not save relationship (it may already exist): {exc}")

def partnership(entries):
    st.subheader("Marriage or partnership")
    st.caption("Add each marriage separately. The same two people may have more than one partnership record.")
    with st.form("add_partnership"):
        a, b = st.columns(2)
        with a:
            person1 = choose_person("First partner", entries, "partner1")
            kind = st.selectbox("Relationship type", PARTNER_TYPES)
            start = st.date_input("Start / marriage date", value=None, min_value=MIN_DATE, max_value=date.today(), format="DD/MM/YYYY")
            location = st.text_input("Start / marriage location")
        with b:
            person2 = choose_person("Second partner", entries, "partner2")
            end = st.date_input("End date", value=None, min_value=MIN_DATE, max_value=date.today(), format="DD/MM/YYYY")
            reason = st.selectbox("End reason", END_REASONS)
            confidence = st.selectbox("Confidence", CONFIDENCE, key="part_confidence")
        notes = st.text_area("Partnership notes")
        submit = st.form_submit_button("Save partnership")
    if submit:
        if not person1 or not person2 or person1 == person2:
            st.error("Select two different people.")
        elif start and end and end < start:
            st.error("End date cannot be before start date.")
        else:
            try:
                db().table("partnerships").insert({"person1_id": person1, "person2_id": person2,
                    "relationship_type": kind, "start_date": date_or_none(start),
                    "start_location": text_or_none(location), "end_date": date_or_none(end),
                    "end_reason": None if reason == "Not specified" else reason,
                    "confidence": confidence, "notes": text_or_none(notes)}).execute()
                st.success("Partnership saved.")
            except Exception as exc:
                st.error(f"Could not save partnership: {exc}")

def relationships(entries):
    st.header("🌳 Relationships")
    if len(entries) < 2:
        st.info("Add at least two people before creating relationships.")
        return
    with st.expander("Add parent-child relationship", expanded=True):
        parent_relationship(entries)
    with st.expander("Add marriage or partnership", expanded=True):
        partnership(entries)
    try:
        labels = {p["person_id"]: person_label(p) for p in entries}
        pcs = fetch("parent_child")
        parts = fetch("partnerships")
        st.subheader("Existing relationships")
        st.write(f"Parent-child links: {len(pcs)} · Partnerships: {len(parts)}")
        if pcs:
            st.dataframe(pd.DataFrame([{"Parent": labels.get(r["parent_id"], r["parent_id"]),
                "Child": labels.get(r["child_id"], r["child_id"]),
                "Type": r["relationship_type"], "Confidence": r["confidence"]} for r in pcs]), hide_index=True)
        if parts:
            st.dataframe(pd.DataFrame([{"Partner 1": labels.get(r["person1_id"], r["person1_id"]),
                "Partner 2": labels.get(r["person2_id"], r["person2_id"]),
                "Type": r["relationship_type"], "Start": r["start_date"],
                "End": r["end_date"], "Confidence": r["confidence"]} for r in parts]), hide_index=True)
    except Exception as exc:
        st.error(f"Could not load relationships: {exc}")

def stories(entries):
    st.header("📖 Stories and memories")
    if not entries:
        st.info("Add a person first.")
        return
    with st.form("add_story"):
        person = choose_person("Story about", entries, "story_person")
        title = st.text_input("Story title")
        body = st.text_area("Story *", height=180)
        submit = st.form_submit_button("Save story")
    if submit:
        if not person or not body.strip():
            st.error("Choose a person and enter a story.")
        else:
            try:
                user = db().auth.get_user().user
                db().table("stories").insert({"person_id": person, "title": text_or_none(title),
                    "story": body.strip(), "contributed_by": user.id}).execute()
                st.success("Story saved.")
            except Exception as exc:
                st.error(f"Could not save story: {exc}")
    try:
        labels = {p["person_id"]: person_label(p) for p in entries}
        for row in sorted(fetch("stories"), key=lambda r: r.get("created_at") or "", reverse=True):
            with st.expander(f"{row.get('title') or 'Untitled story'} · {labels.get(row['person_id'], 'Unknown person')}"):
                st.write(row["story"])
                st.caption(f"Added: {row.get('created_at', '')}")
    except Exception as exc:
        st.error(f"Could not load stories: {exc}")

def exports():
    st.header("⬇️ Export data")
    st.caption("Exports contain personal data. Store and share downloaded files carefully.")
    try:
        data = {name: fetch(name) for name in ["people", "parent_child", "partnerships", "stories"]}
        st.download_button("Download all tables (JSON)", json.dumps(data, indent=2, default=str).encode(),
                           file_name="family_tree.json", mime="application/json")
        workbook = BytesIO()
        with pd.ExcelWriter(workbook, engine="openpyxl") as writer:
            for name, rows in data.items():
                pd.DataFrame(rows).to_excel(writer, sheet_name=name, index=False)
        st.download_button("Download all tables (Excel)", workbook.getvalue(),
                           file_name="family_tree.xlsx", mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        for name, rows in data.items():
            st.download_button(f"Download {name} (CSV)", pd.DataFrame(rows).to_csv(index=False).encode("utf-8-sig"),
                               file_name=f"{name}.csv", mime="text/csv")
        st.caption("Exports currently include up to 1,000 rows per table. Do not treat these as complete backups once your database grows.")
    except Exception as exc:
        st.error(f"Could not prepare exports: {exc}")

def main():
    if not signed_in():
        login()
        return
    st.sidebar.title("🌳 Family Tree")
    page = st.sidebar.radio("Navigation", ["People", "Add person", "Edit person", "Relationships", "Stories", "Export"])
    st.sidebar.divider()
    if st.sidebar.button("Sign out"):
        logout()
    try:
        entries = people() if page != "Export" else []
    except Exception as exc:
        st.error(f"Could not load people: {exc}")
        return
    if page == "People":
        view_people(entries)
    elif page == "Add person":
        add_person()
    elif page == "Edit person":
        edit_person(entries)
    elif page == "Relationships":
        relationships(entries)
    elif page == "Stories":
        stories(entries)
    else:
        exports()

if __name__ == "__main__":
    main()
