"""Family Tree v2.1. Run with: streamlit run app.py"""
from datetime import date
from io import BytesIO
import json

import pandas as pd
import streamlit as st
from supabase import create_client

st.set_page_config(page_title="Family Tree", page_icon="🌳", layout="wide")
EARLIEST = date(1500, 1, 1)
SEXES = ["Unknown", "Male", "Female", "Other"]
PARENT_TYPES = ["Biological", "Adoptive", "Step-parent", "Foster", "Unknown"]
CONFIDENCE = ["Confirmed", "Probable", "Possible"]
PARTNER_TYPES = ["Marriage", "Civil partnership", "Unmarried partnership", "Unknown"]
END_REASONS = ["Not specified", "Divorce", "Separation", "Death", "Annulment", "Unknown"]


def client():
    # Authentication must never be shared across Streamlit sessions.
    if "supabase_client" not in st.session_state:
        st.session_state.supabase_client = create_client(
            st.secrets["SUPABASE_URL"], st.secrets["SUPABASE_KEY"]
        )
    return st.session_state.supabase_client


def get_rows(table, columns="*", limit=1000):
    return client().table(table).select(columns).limit(limit).execute().data or []


def get_people():
    return sorted(get_rows("people"), key=lambda p: (
        (p.get("last_name") or "").casefold(),
        (p.get("first_name") or "").casefold(), p.get("date_of_birth") or ""))


def get_countries():
    return sorted(get_rows("countries", "country_code,country_name", 300),
                  key=lambda c: c["country_name"])


def country_field(label, countries, value=None, key=None):
    codes = [None] + [c["country_code"] for c in countries]
    names = {c["country_code"]: c["country_name"] for c in countries}
    return st.selectbox(label, codes, index=codes.index(value) if value in codes else 0,
                        format_func=lambda x: names.get(x, "Unknown / not recorded"), key=key)


def person_label(p):
    middle = (p.get("middle_names") or "").strip()
    name = " ".join(x for x in [p["first_name"], middle, p["last_name"]] if x)
    dob = p.get("date_of_birth") or "birth unknown"
    place = p.get("place_of_birth") or ""
    return f"{name} ({dob})" + (f" · {place}" if place else "")


def pick_person(label, entries, key, exclude=None):
    candidates = [p for p in entries if p["person_id"] != exclude]
    choices = [None] + [p["person_id"] for p in candidates]
    labels = {p["person_id"]: person_label(p) for p in candidates}
    return st.selectbox(label, choices, format_func=lambda x: labels.get(x, "Select a person"), key=key)


def text(value):
    return value.strip() or None


def iso(value):
    return value.isoformat() if value else None


def as_date(value):
    return date.fromisoformat(value) if value else None


def authenticated():
    try:
        return client().auth.get_user().user is not None
    except Exception:
        return False


def login():
    st.title("🌳 Family Tree")
    st.write("Explore and preserve our family history. Sign in to browse or contribute.")
    with st.form("login"):
        email = st.text_input("Email")
        password = st.text_input("Password", type="password")
        submit = st.form_submit_button("Sign in")
    if submit:
        try:
            client().auth.sign_in_with_password({"email": email.strip(), "password": password})
            st.rerun()
        except Exception as exc:
            st.error(f"Sign in failed: {exc}")


def logout():
    try:
        client().auth.sign_out()
    finally:
        st.session_state.pop("supabase_client", None)
        st.rerun()


def person_form(prefix, countries, existing=None):
    p = existing or {}
    st.subheader("Personal information")
    a, b = st.columns(2)
    with a:
        first = st.text_input("First name *", value=p.get("first_name") or "", key=prefix+"first")
        middle = st.text_input("Middle names", value=p.get("middle_names") or "", key=prefix+"middle")
        last = st.text_input("Last name *", value=p.get("last_name") or "", key=prefix+"last")
        birth_surname = st.text_input("Birth surname", value=p.get("birth_surname") or "", key=prefix+"birthsurname")
        current_sex = p.get("sex") if p.get("sex") in SEXES else "Unknown"
        sex = st.selectbox("Sex", SEXES, index=SEXES.index(current_sex), key=prefix+"sex")
        dob = st.date_input("Date of birth *", value=as_date(p.get("date_of_birth")),
                            min_value=EARLIEST, max_value=date.today(), format="DD/MM/YYYY", key=prefix+"dob")
        pob = st.text_input("Place of birth", value=p.get("place_of_birth") or "", key=prefix+"pob")
        birth_region = st.text_input("Birth region (e.g. England)", value=p.get("birth_region") or "", key=prefix+"bregion")
        birth_country = country_field("Country of birth", countries, p.get("birth_country_code"), prefix+"bcountry")
    with b:
        dod = st.date_input("Date of death", value=as_date(p.get("date_of_death")),
                            min_value=EARLIEST, max_value=date.today(), format="DD/MM/YYYY", key=prefix+"dod")
        pod = st.text_input("Place of death", value=p.get("place_of_death") or "", key=prefix+"pod")
        death_region = st.text_input("Death region", value=p.get("death_region") or "", key=prefix+"dregion")
        death_country = country_field("Country of death", countries, p.get("death_country_code"), prefix+"dcountry")
        burial = st.text_input("Burial place", value=p.get("burial_place") or "", key=prefix+"burial")
        burial_region = st.text_input("Burial region", value=p.get("burial_region") or "", key=prefix+"buregion")
        burial_country = country_field("Country of burial", countries, p.get("burial_country_code"), prefix+"bucountry")
    st.subheader("Life history")
    occupation = st.text_input("Occupation(s)", value=p.get("occupation") or "", key=prefix+"occupation")
    places = st.text_area("Places lived (legacy notes)", value=p.get("places_lived") or "", key=prefix+"places")
    st.caption("For structured residences with countries and dates, use the Residences page.")
    bio = st.text_area("Biography", value=p.get("biography") or "", key=prefix+"bio")
    notes = st.text_area("Additional notes", value=p.get("notes") or "", key=prefix+"notes")
    return dict(first_name=first.strip(), middle_names=text(middle), last_name=last.strip(),
                birth_surname=text(birth_surname), sex=sex, date_of_birth=iso(dob),
                place_of_birth=text(pob), birth_region=text(birth_region), birth_country_code=birth_country,
                date_of_death=iso(dod), place_of_death=text(pod), death_region=text(death_region),
                death_country_code=death_country, burial_place=text(burial),
                burial_region=text(burial_region), burial_country_code=burial_country,
                occupation=text(occupation), places_lived=text(places), biography=text(bio), notes=text(notes))


def person_error(p):
    if not p["first_name"] or not p["last_name"] or not p["date_of_birth"]:
        return "First name, last name and date of birth are required."
    if p["date_of_death"] and p["date_of_death"] < p["date_of_birth"]:
        return "Date of death cannot precede birth."
    return None


def add_person(countries):
    st.header("➕ Add a person")
    st.caption("Only first name, last name and date of birth are required.")
    with st.form("add_person"):
        record = person_form("new_", countries)
        override = st.checkbox("Save even if an exact name and birth date already exist")
        submit = st.form_submit_button("Save person", type="primary")
    if submit:
        error = person_error(record)
        if error:
            st.error(error)
            return
        try:
            matches = (client().table("people")
                       .select("person_id").eq("date_of_birth", record["date_of_birth"])
                       .ilike("first_name", record["first_name"])
                       .ilike("last_name", record["last_name"]).execute().data or [])
            if matches and not override:
                st.warning("Possible duplicate. Check People first, or tick the override to save anyway.")
                return
            result = client().table("people").insert(record).execute()
            if result.data:
                st.success("Person saved. You can now add relationships, residences and stories.")
        except Exception as exc:
            st.error(f"Could not save person: {exc}")


def edit_person(entries, countries):
    st.header("✏️ Edit a person")
    selected = pick_person("Person", entries, "edit_person_id")
    if not selected:
        return
    existing = next(p for p in entries if p["person_id"] == selected)
    with st.form("edit_form_"+selected):
        record = person_form("edit_"+selected+"_", countries, existing)
        submit = st.form_submit_button("Save changes", type="primary")
    if submit:
        error = person_error(record)
        if error:
            st.error(error)
            return
        try:
            client().table("people").update(record).eq("person_id", selected).execute()
            st.success("Person updated.")
        except Exception as exc:
            st.error(f"Could not update person: {exc}")


def people_page(entries):
    st.header("👥 People")
    query = st.text_input("Search people").strip().casefold()
    matched = [p for p in entries if query in person_label(p).casefold()]
    if not matched:
        st.info("No matching people.")
        return
    columns = ["first_name", "middle_names", "last_name", "date_of_birth", "place_of_birth", "birth_region", "birth_country_code", "date_of_death"]
    st.dataframe(pd.DataFrame(matched)[columns], hide_index=True, width='stretch')
    st.caption("Showing up to 1,000 people. Server-side pagination is a future improvement.")


def parent_form(entries):
    with st.form("parent_form"):
        parent = pick_person("Parent", entries, "parent_id")
        child = pick_person("Child", entries, "child_id")
        kind = st.selectbox("Relationship type", PARENT_TYPES)
        confidence = st.selectbox("Confidence", CONFIDENCE, key="parent_conf")
        submit = st.form_submit_button("Save parent-child relationship")
    if submit:
        if not parent or not child or parent == child:
            st.error("Select two different people.")
            return
        try:
            # Check all known links for an obvious ancestry cycle.
            edges = get_rows("parent_child", "parent_id,child_id")
            graph = {}
            for e in edges:
                graph.setdefault(e["parent_id"], []).append(e["child_id"])
            pending, visited = [child], set()
            while pending:
                node = pending.pop()
                if node == parent:
                    st.error("That would create an ancestry cycle.")
                    return
                if node not in visited:
                    visited.add(node)
                    pending.extend(graph.get(node, []))
            client().table("parent_child").insert(dict(parent_id=parent, child_id=child,
                relationship_type=kind, confidence=confidence)).execute()
            st.success("Parent-child relationship saved.")
        except Exception as exc:
            st.error(f"Could not save relationship: {exc}")


def partnership_form(entries, countries):
    with st.form("partnership_form"):
        a, b = st.columns(2)
        with a:
            first = pick_person("First partner", entries, "partner_a")
            kind = st.selectbox("Partnership type", PARTNER_TYPES)
            start = st.date_input("Marriage / start date", value=None, min_value=EARLIEST,
                                  max_value=date.today(), format="DD/MM/YYYY")
            location = st.text_input("Marriage / start location")
            region = st.text_input("Marriage / start region")
            country = country_field("Marriage / start country", countries, key="partner_country")
        with b:
            second = pick_person("Second partner", entries, "partner_b")
            end = st.date_input("End date", value=None, min_value=EARLIEST,
                                max_value=date.today(), format="DD/MM/YYYY")
            reason = st.selectbox("End reason", END_REASONS)
            confidence = st.selectbox("Confidence", CONFIDENCE, key="partner_conf")
        notes = st.text_area("Partnership notes")
        submit = st.form_submit_button("Save partnership")
    if submit:
        if not first or not second or first == second:
            st.error("Select two different people.")
        elif start and end and end < start:
            st.error("End date cannot precede start date.")
        else:
            try:
                client().table("partnerships").insert(dict(
                    person1_id=first, person2_id=second, relationship_type=kind,
                    start_date=iso(start), start_location=text(location), start_region=text(region),
                    start_country_code=country, end_date=iso(end),
                    end_reason=None if reason == "Not specified" else reason,
                    confidence=confidence, notes=text(notes))).execute()
                st.success("Partnership saved. Multiple marriages are supported.")
            except Exception as exc:
                st.error(f"Could not save partnership: {exc}")


def relationships(entries, countries):
    st.header("🌳 Relationships")
    if len(entries) < 2:
        st.info("Add at least two people first.")
        return
    with st.expander("Add parent-child relationship", expanded=True):
        parent_form(entries)
    with st.expander("Add marriage or partnership", expanded=True):
        partnership_form(entries, countries)
    try:
        labels = {p["person_id"]: person_label(p) for p in entries}
        parents = get_rows("parent_child")
        partners = get_rows("partnerships")
        st.subheader("Existing relationships")
        if parents:
            st.dataframe(pd.DataFrame([dict(Parent=labels.get(r["parent_id"], "Unknown"),
                Child=labels.get(r["child_id"], "Unknown"), Type=r["relationship_type"],
                Confidence=r["confidence"]) for r in parents]), hide_index=True)
        if partners:
            st.dataframe(pd.DataFrame([dict(Partner_1=labels.get(r["person1_id"], "Unknown"),
                Partner_2=labels.get(r["person2_id"], "Unknown"), Type=r["relationship_type"],
                Start=r.get("start_date"), End=r.get("end_date")) for r in partners]), hide_index=True)
    except Exception as exc:
        st.error(f"Could not load relationships: {exc}")


def stories_page(entries):
    st.header("📖 Stories and memories")
    if not entries:
        st.info("Add a person first.")
        return
    labels = {p["person_id"]: person_label(p) for p in entries}
    with st.form("new_story"):
        primary = pick_person("Main person *", entries, "story_primary")
        others = st.multiselect("Other people in this story (optional)",
            [p["person_id"] for p in entries if p["person_id"] != primary],
            format_func=lambda x: labels[x], key="story_others")
        title = st.text_input("Story title")
        body = st.text_area("Story *", height=180)
        submit = st.form_submit_button("Save story")
    if submit:
        if not primary or not body.strip():
            st.error("Choose a main person and enter the story.")
        else:
            try:
                uid = client().auth.get_user().user.id
                result = client().table("stories").insert(dict(
                    person_id=primary, title=text(title), story=body.strip(),
                    contributed_by=uid)).execute()
                if not result.data:
                    st.error("No story was returned. Check Supabase before retrying.")
                else:
                    story_id = result.data[0]["story_id"]
                    # The database trigger adds the primary person automatically.
                    if others:
                        client().table("story_people").upsert([
                            dict(story_id=story_id, person_id=pid) for pid in others],
                            on_conflict="story_id,person_id").execute()
                    st.success("Story saved with its people.")
            except Exception as exc:
                st.error(f"Could not finish saving story: {exc}. Check Supabase before retrying; the story may already exist.")
    try:
        stories = get_rows("stories")
        links = get_rows("story_people")
        linked = {}
        for row in links:
            linked.setdefault(row["story_id"], set()).add(row["person_id"])
        st.subheader("Existing stories")
        for row in sorted(stories, key=lambda x: x.get("created_at") or "", reverse=True):
            ids = linked.get(row["story_id"], {row["person_id"]})
            names = ", ".join(sorted(labels.get(pid, "Unknown person") for pid in ids))
            with st.expander(f"{row.get('title') or 'Untitled story'} · {names}"):
                st.write(row["story"])
                st.caption(f"Added: {row.get('created_at') or 'Unknown'}")
    except Exception as exc:
        st.error(f"Could not load stories: {exc}")


def residences_page(entries, countries):
    st.header("🏡 Residential history")
    if not entries:
        st.info("Add a person first.")
        return
    labels = {p["person_id"]: person_label(p) for p in entries}
    with st.form("residence_form"):
        person = pick_person("Person *", entries, "residence_person")
        a, b = st.columns(2)
        with a:
            place = st.text_input("Place (town or city)")
            region = st.text_input("Region (e.g. England)")
            country = country_field("Country", countries, key="residence_country")
        with b:
            start = st.date_input("From", value=None, min_value=EARLIEST,
                                  max_value=date.today(), format="DD/MM/YYYY")
            end = st.date_input("To (leave blank if unknown/current)", value=None,
                                min_value=EARLIEST, max_value=date.today(), format="DD/MM/YYYY")
            notes = st.text_area("Residence notes")
        submit = st.form_submit_button("Save residence")
    if submit:
        if not person:
            st.error("Select a person.")
        elif not text(place) and not text(region) and not country:
            st.error("Provide at least a place, region or country.")
        elif start and end and end < start:
            st.error("End date cannot precede start date.")
        else:
            try:
                client().table("residences").insert(dict(person_id=person,
                    place_name=text(place), region=text(region), country_code=country,
                    start_date=iso(start), end_date=iso(end), notes=text(notes))).execute()
                st.success("Residence saved.")
            except Exception as exc:
                st.error(f"Could not save residence: {exc}")
    try:
        rows = get_rows("residences")
        country_names = {c["country_code"]: c["country_name"] for c in countries}
        if rows:
            st.subheader("Recorded residences")
            st.dataframe(pd.DataFrame([dict(Person=labels.get(r["person_id"], "Unknown"),
                Place=r.get("place_name"), Region=r.get("region"),
                Country=country_names.get(r.get("country_code"), ""),
                From=r.get("start_date"), To=r.get("end_date"), Notes=r.get("notes"))
                for r in rows]), hide_index=True, width='stretch')
    except Exception as exc:
        st.error(f"Could not load residences: {exc}")


def export_page():
    st.header("⬇️ Export family data")
    st.warning("Exports contain information about living relatives. Store and share them carefully.")
    tables = ["people", "parent_child", "partnerships", "stories", "story_people", "residences", "countries"]
    try:
        data = {table: get_rows(table, limit=1000) for table in tables}
        st.download_button("Download JSON (all tables)",
            json.dumps(data, indent=2, default=str).encode("utf-8"),
            file_name="family_tree.json", mime="application/json")
        output = BytesIO()
        with pd.ExcelWriter(output, engine="openpyxl") as writer:
            for name, rows in data.items():
                pd.DataFrame(rows).to_excel(writer, sheet_name=name, index=False)
        st.download_button("Download Excel (all tables)", output.getvalue(),
            file_name="family_tree.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        for name, rows in data.items():
            st.download_button(f"Download {name} CSV",
                pd.DataFrame(rows).to_csv(index=False).encode("utf-8-sig"),
                file_name=f"{name}.csv", mime="text/csv")
        st.caption("Each table is limited to 1,000 rows in this version. Exports are not complete backups if that limit is reached.")
    except Exception as exc:
        st.error(f"Could not prepare export: {exc}")


def main():
    if not authenticated():
        login()
        return
    st.sidebar.title("🌳 Family Tree")
    page = st.sidebar.radio("Navigation", ["People", "Add person", "Edit person",
        "Relationships", "Stories", "Residences", "Export"])
    st.sidebar.divider()
    if st.sidebar.button("Sign out"):
        logout()
    try:
        entries = get_people() if page != "Export" else []
        countries = get_countries() if page in ("Add person", "Edit person", "Relationships", "Residences") else []
    except Exception as exc:
        st.error(f"Could not load database data: {exc}")
        return
    if page == "People":
        people_page(entries)
    elif page == "Add person":
        add_person(countries)
    elif page == "Edit person":
        edit_person(entries, countries)
    elif page == "Relationships":
        relationships(entries, countries)
    elif page == "Stories":
        stories_page(entries)
    elif page == "Residences":
        residences_page(entries, countries)
    else:
        export_page()


if __name__ == "__main__":
    main()
