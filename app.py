"""Family Tree v2.2: Streamlit + Supabase. Run: streamlit run app.py"""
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


def db():
    if "db" not in st.session_state:
        st.session_state.db = create_client(st.secrets["SUPABASE_URL"], st.secrets["SUPABASE_KEY"])
    return st.session_state.db


def rows(table, columns="*", limit=1000):
    return db().table(table).select(columns).limit(limit).execute().data or []


def people():
    return sorted(rows("people"), key=lambda p: ((p.get("last_name") or "").casefold(),
                                             (p.get("first_name") or "").casefold(), p.get("date_of_birth") or ""))


def countries():
    return sorted(rows("countries", "country_code,country_name", 300), key=lambda c: c["country_name"])


def label(p):
    name = " ".join(filter(None, [p.get("first_name"), p.get("middle_names"), p.get("last_name")]))
    return f"{name} ({p.get('date_of_birth') or '?'})" + (f" · {p['place_of_birth']}" if p.get("place_of_birth") else "")


def select_person(title, persons, key, excluded=None, default=None):
    options = [None] + [p["person_id"] for p in persons if p["person_id"] != excluded]
    names = {p["person_id"]: label(p) for p in persons}
    return st.selectbox(title, options, index=options.index(default) if default in options else 0,
                        format_func=lambda x: names.get(x, "Not selected"), key=key)


def select_country(title, options, key, default=None):
    codes = [None] + [c["country_code"] for c in options]
    names = {c["country_code"]: c["country_name"] for c in options}
    return st.selectbox(title, codes, index=codes.index(default) if default in codes else 0,
                        format_func=lambda x: names.get(x, "Unknown / not recorded"), key=key)


def clean(s):
    return s.strip() or None


def iso(d):
    return d.isoformat() if d else None


def dt(s):
    return date.fromisoformat(s) if s else None


def choice(title, options, key, default=None):
    return st.selectbox(title, options, index=options.index(default) if default in options else 0, key=key)


def authenticated():
    try:
        return db().auth.get_user().user is not None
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
            db().auth.sign_in_with_password({"email": email.strip(), "password": password})
            st.rerun()
        except Exception as exc:
            st.error(f"Sign in failed: {exc}")


def logout():
    try:
        db().auth.sign_out()
    finally:
        st.session_state.pop("db", None)
        st.rerun()


def person_fields(prefix, country_list, original=None):
    p = original or {}
    st.subheader("Personal information")
    left, right = st.columns(2)
    with left:
        first = st.text_input("First name *", p.get("first_name") or "", key=prefix+"first")
        middle = st.text_input("Middle names", p.get("middle_names") or "", key=prefix+"middle")
        last = st.text_input("Last name *", p.get("last_name") or "", key=prefix+"last")
        maiden = st.text_input("Birth surname", p.get("birth_surname") or "", key=prefix+"maiden")
        sex = choice("Sex", SEXES, prefix+"sex", p.get("sex") or "Unknown")
        dob = st.date_input("Date of birth *", dt(p.get("date_of_birth")), min_value=EARLIEST,
                            max_value=date.today(), format="DD/MM/YYYY", key=prefix+"dob")
        pob = st.text_input("Place of birth", p.get("place_of_birth") or "", key=prefix+"pob")
        br = st.text_input("Birth region (e.g. England)", p.get("birth_region") or "", key=prefix+"br")
        bc = select_country("Country of birth", country_list, prefix+"bc", p.get("birth_country_code"))
    with right:
        dod = st.date_input("Date of death", dt(p.get("date_of_death")), min_value=EARLIEST,
                            max_value=date.today(), format="DD/MM/YYYY", key=prefix+"dod")
        pod = st.text_input("Place of death", p.get("place_of_death") or "", key=prefix+"pod")
        dr = st.text_input("Death region", p.get("death_region") or "", key=prefix+"dr")
        dc = select_country("Country of death", country_list, prefix+"dc", p.get("death_country_code"))
        burial = st.text_input("Burial place", p.get("burial_place") or "", key=prefix+"burial")
        bur = st.text_input("Burial region", p.get("burial_region") or "", key=prefix+"bur")
        buc = select_country("Country of burial", country_list, prefix+"buc", p.get("burial_country_code"))
    st.subheader("Life history")
    occupation = st.text_input("Occupation(s)", p.get("occupation") or "", key=prefix+"occ")
    places = st.text_area("Places lived (legacy notes)", p.get("places_lived") or "", key=prefix+"places")
    st.caption("Add structured residential history from the Residences page.")
    biography = st.text_area("Biography", p.get("biography") or "", key=prefix+"bio")
    notes = st.text_area("Additional notes", p.get("notes") or "", key=prefix+"notes")
    return dict(first_name=first.strip(), middle_names=clean(middle), last_name=last.strip(),
                birth_surname=clean(maiden), sex=sex, date_of_birth=iso(dob),
                place_of_birth=clean(pob), birth_region=clean(br), birth_country_code=bc,
                date_of_death=iso(dod), place_of_death=clean(pod), death_region=clean(dr),
                death_country_code=dc, burial_place=clean(burial), burial_region=clean(bur),
                burial_country_code=buc, occupation=clean(occupation), places_lived=clean(places),
                biography=clean(biography), notes=clean(notes))


def person_validation(p):
    if not p["first_name"] or not p["last_name"] or not p["date_of_birth"]:
        return "First name, last name and date of birth are required."
    if p["date_of_death"] and p["date_of_death"] < p["date_of_birth"]:
        return "Date of death cannot precede birth."
    return None


def would_cycle(parent, child, edges, ignore=None):
    graph = {}
    for edge in edges:
        if edge.get("relationship_id") == ignore:
            continue
        graph.setdefault(edge["parent_id"], []).append(edge["child_id"])
    stack, seen = [child], set()
    while stack:
        node = stack.pop()
        if node == parent:
            return True
        if node not in seen:
            seen.add(node)
            stack.extend(graph.get(node, []))
    return False


def new_family_links(persons, prefix):
    """Collect links to people already in the database, before the new UUID exists."""
    st.subheader("Family relationships (optional)")
    st.caption("Only existing people can be selected. Add further connections later on Relationships.")
    a, b = st.columns(2)
    with a:
        mother = select_person("Mother", persons, prefix+"mother")
        father = select_person("Father", persons, prefix+"father")
        parent_type = choice("Parent relationship type", PARENT_TYPES, prefix+"ptype", "Biological")
        parent_conf = choice("Parent relationship confidence", CONFIDENCE, prefix+"pconf")
    with b:
        spouse1 = select_person("Spouse / partner", persons, prefix+"spouse1")
        spouse2 = select_person("Additional spouse / partner", persons, prefix+"spouse2")
        partner_type = choice("Partnership type for selected partners", PARTNER_TYPES, prefix+"parttype")
        partner_conf = choice("Partnership confidence", CONFIDENCE, prefix+"partconf")
    return dict(mother=mother, father=father, parent_type=parent_type, parent_conf=parent_conf,
                partners=[x for x in [spouse1, spouse2] if x], partner_type=partner_type, partner_conf=partner_conf)


def add_person(persons, country_list):
    st.header("➕ Add a person")
    st.caption("Only first name, last name and date of birth are required.")
    with st.form("add_person"):
        p = person_fields("new_", country_list)
        links = new_family_links(persons, "new_")
        override = st.checkbox("Save despite an exact first name, last name and birth date match")
        submit = st.form_submit_button("Save person and relationships", type="primary")
    if not submit:
        return
    error = person_validation(p)
    if error:
        st.error(error)
        return
    if links["mother"] and links["mother"] == links["father"]:
        st.error("Mother and father cannot be the same selected record.")
        return
    if len(links["partners"]) != len(set(links["partners"])):
        st.error("The same partner was selected twice. Choose two different people.")
        return
    try:
        duplicates = (db().table("people").select("person_id")
                      .eq("date_of_birth", p["date_of_birth"])
                      .ilike("first_name", p["first_name"])
                      .ilike("last_name", p["last_name"]).execute().data or [])
        if duplicates and not override:
            st.warning("Possible duplicate found. Review People, or tick the override if genuinely different.")
            return
        result = db().table("people").insert(p).execute()
        if not result.data:
            st.error("No record returned. Check Supabase before retrying.")
            return
        person_id = result.data[0]["person_id"]
    except Exception as exc:
        st.error(f"Could not create person: {exc}")
        return
    # Relationship writes follow person creation. Report partial success explicitly.
    failures = []
    for parent in [links["mother"], links["father"]]:
        if parent:
            try:
                db().table("parent_child").insert(dict(parent_id=parent, child_id=person_id,
                    relationship_type=links["parent_type"], confidence=links["parent_conf"])).execute()
            except Exception as exc:
                failures.append(f"Parent link: {exc}")
    for partner in links["partners"]:
        try:
            db().table("partnerships").insert(dict(person1_id=person_id, person2_id=partner,
                relationship_type=links["partner_type"], confidence=links["partner_conf"])).execute()
        except Exception as exc:
            failures.append(f"Partnership link: {exc}")
    if failures:
        st.warning("Person saved, but some relationships failed. Do not save the person again. Fix the links on Relationships.")
        for failure in failures:
            st.error(failure)
    else:
        st.success("Person and selected relationships saved.")
    st.info("For marriage dates and locations, edit the new partnership on Relationships.")


def edit_person(persons, country_list):
    st.header("✏️ Edit a person")
    pid = select_person("Choose person", persons, "edit_pid")
    if not pid:
        return
    current = next(p for p in persons if p["person_id"] == pid)
    with st.form("edit_"+pid):
        updated = person_fields("edit_"+pid+"_", country_list, current)
        submit = st.form_submit_button("Save changes", type="primary")
    if submit:
        error = person_validation(updated)
        if error:
            st.error(error)
        else:
            try:
                db().table("people").update(updated).eq("person_id", pid).execute()
                st.success("Person updated.")
            except Exception as exc:
                st.error(f"Could not update person: {exc}")


def people_page(persons):
    st.header("👥 People")
    q = st.text_input("Search people").casefold().strip()
    found = [p for p in persons if q in label(p).casefold()]
    if found:
        st.dataframe(pd.DataFrame(found)[["first_name", "middle_names", "last_name", "date_of_birth",
            "place_of_birth", "birth_region", "birth_country_code", "date_of_death"]],
            hide_index=True, width='stretch')
    else:
        st.info("No matching people.")
    st.caption("Initial view includes up to 1,000 people.")


def parent_editor(persons):
    st.subheader("Parent-child relationships")
    labels = {p["person_id"]: label(p) for p in persons}
    existing = rows("parent_child")
    with st.expander("Add a parent-child relationship", expanded=True):
        with st.form("new_parent"):
            parent = select_person("Parent", persons, "new_parent")
            child = select_person("Child", persons, "new_child")
            kind = choice("Type", PARENT_TYPES, "new_parent_type")
            confidence = choice("Confidence", CONFIDENCE, "new_parent_conf")
            submit = st.form_submit_button("Add relationship")
        if submit:
            if not parent or not child or parent == child:
                st.error("Select two different people.")
            elif would_cycle(parent, child, existing):
                st.error("This would create an ancestry cycle.")
            else:
                try:
                    db().table("parent_child").insert(dict(parent_id=parent, child_id=child,
                        relationship_type=kind, confidence=confidence)).execute()
                    st.success("Relationship added.")
                    st.rerun()
                except Exception as exc:
                    st.error(f"Could not add relationship: {exc}")
    if not existing:
        st.info("No parent-child relationships yet.")
        return
    mapping = {r["relationship_id"]: r for r in existing}
    rid = st.selectbox("Relationship to edit", [None] + list(mapping),
        format_func=lambda x: "Select a relationship" if x is None else
        f"{labels.get(mapping[x]['parent_id'], '?')} → {labels.get(mapping[x]['child_id'], '?')}", key="edit_parent_rel")
    if rid is None:
        return
    current = mapping[rid]
    with st.form("edit_parent_"+rid):
        parent = select_person("Parent", persons, "parent_"+rid, default=current["parent_id"])
        child = select_person("Child", persons, "child_"+rid, default=current["child_id"])
        kind = choice("Type", PARENT_TYPES, "kind_"+rid, current["relationship_type"])
        conf = choice("Confidence", CONFIDENCE, "conf_"+rid, current["confidence"])
        save = st.form_submit_button("Update relationship")
    if save:
        if not parent or not child or parent == child:
            st.error("Select two different people.")
        elif would_cycle(parent, child, existing, ignore=rid):
            st.error("That change would create an ancestry cycle.")
        else:
            try:
                db().table("parent_child").update(dict(parent_id=parent, child_id=child,
                    relationship_type=kind, confidence=conf)).eq("relationship_id", rid).execute()
                st.success("Relationship updated.")
                st.rerun()
            except Exception as exc:
                st.error(f"Could not update relationship: {exc}")
    if st.checkbox("I understand this will remove only the selected relationship", key="confirm_parent_"+rid):
        if st.button("Remove parent-child relationship", key="delete_parent_"+rid):
            try:
                db().table("parent_child").delete().eq("relationship_id", rid).execute()
                st.success("Relationship removed. Neither person was deleted.")
                st.rerun()
            except Exception as exc:
                st.error(f"Could not remove relationship: {exc}")


def partnership_fields(prefix, persons, country_list, original=None):
    p = original or {}
    a, b = st.columns(2)
    with a:
        p1 = select_person("First partner", persons, prefix+"p1", default=p.get("person1_id"))
        kind = choice("Partnership type", PARTNER_TYPES, prefix+"type", p.get("relationship_type"))
        start = st.date_input("Marriage / start date", dt(p.get("start_date")),
                              min_value=EARLIEST, max_value=date.today(), format="DD/MM/YYYY", key=prefix+"start")
        loc = st.text_input("Marriage / start location", p.get("start_location") or "", key=prefix+"loc")
        region = st.text_input("Marriage / start region", p.get("start_region") or "", key=prefix+"region")
        country = select_country("Marriage / start country", country_list, prefix+"country", p.get("start_country_code"))
    with b:
        p2 = select_person("Second partner", persons, prefix+"p2", default=p.get("person2_id"))
        end = st.date_input("End date", dt(p.get("end_date")), min_value=EARLIEST,
                            max_value=date.today(), format="DD/MM/YYYY", key=prefix+"end")
        reason = choice("End reason", END_REASONS, prefix+"reason", p.get("end_reason") or "Not specified")
        conf = choice("Confidence", CONFIDENCE, prefix+"conf", p.get("confidence"))
    notes = st.text_area("Notes", p.get("notes") or "", key=prefix+"notes")
    return dict(person1_id=p1, person2_id=p2, relationship_type=kind,
                start_date=iso(start), start_location=clean(loc), start_region=clean(region),
                start_country_code=country, end_date=iso(end),
                end_reason=None if reason == "Not specified" else reason,
                confidence=conf, notes=clean(notes))


def partnership_validation(p):
    if not p["person1_id"] or not p["person2_id"] or p["person1_id"] == p["person2_id"]:
        return "Choose two different partners."
    if p["start_date"] and p["end_date"] and p["end_date"] < p["start_date"]:
        return "End date cannot precede start date."
    return None


def partnership_editor(persons, country_list):
    st.subheader("Marriages and partnerships")
    with st.expander("Add marriage or partnership", expanded=True):
        with st.form("new_partnership"):
            record = partnership_fields("new_part_", persons, country_list)
            submit = st.form_submit_button("Add partnership")
        if submit:
            error = partnership_validation(record)
            if error:
                st.error(error)
            else:
                try:
                    db().table("partnerships").insert(record).execute()
                    st.success("Partnership added.")
                    st.rerun()
                except Exception as exc:
                    st.error(f"Could not add partnership: {exc}")
    existing = rows("partnerships")
    if not existing:
        st.info("No partnerships yet.")
        return
    labels = {p["person_id"]: label(p) for p in persons}
    mapping = {r["partnership_id"]: r for r in existing}
    rid = st.selectbox("Partnership to edit", [None] + list(mapping),
        format_func=lambda x: "Select a partnership" if x is None else
        f"{labels.get(mapping[x]['person1_id'], '?')} + {labels.get(mapping[x]['person2_id'], '?')}"
        f" · {mapping[x].get('start_date') or 'date unknown'}", key="edit_partnership_id")
    if rid is None:
        return
    with st.form("edit_partnership_"+rid):
        record = partnership_fields("edit_part_"+rid+"_", persons, country_list, mapping[rid])
        save = st.form_submit_button("Update partnership")
    if save:
        error = partnership_validation(record)
        if error:
            st.error(error)
        else:
            try:
                db().table("partnerships").update(record).eq("partnership_id", rid).execute()
                st.success("Partnership updated.")
                st.rerun()
            except Exception as exc:
                st.error(f"Could not update partnership: {exc}")
    if st.checkbox("I understand this will remove only this partnership", key="confirm_part_"+rid):
        if st.button("Remove partnership", key="delete_part_"+rid):
            try:
                db().table("partnerships").delete().eq("partnership_id", rid).execute()
                st.success("Partnership removed. Neither person was deleted.")
                st.rerun()
            except Exception as exc:
                st.error(f"Could not remove partnership: {exc}")


def relationships(persons, country_list):
    st.header("🌳 Relationships")
    if len(persons) < 2:
        st.info("Add at least two people first.")
        return
    tab1, tab2 = st.tabs(["Parents and children", "Marriages and partnerships"])
    with tab1:
        parent_editor(persons)
    with tab2:
        partnership_editor(persons, country_list)


def stories_page(persons):
    st.header("📖 Stories and memories")
    if not persons:
        st.info("Add a person first.")
        return
    names = {p["person_id"]: label(p) for p in persons}
    with st.form("new_story"):
        primary = select_person("Main person *", persons, "story_main")
        additional = st.multiselect("Other people (optional)", [p["person_id"] for p in persons if p["person_id"] != primary],
                                    format_func=lambda x: names[x], key="story_additional")
        title = st.text_input("Title")
        body = st.text_area("Story *", height=160)
        submit = st.form_submit_button("Save story")
    if submit:
        if not primary or not body.strip():
            st.error("Choose a main person and enter a story.")
        else:
            try:
                uid = db().auth.get_user().user.id
                result = db().table("stories").insert(dict(person_id=primary, title=clean(title),
                    story=body.strip(), contributed_by=uid)).execute()
                if not result.data:
                    st.error("No story returned. Check Supabase before retrying.")
                else:
                    sid = result.data[0]["story_id"]
                    if additional:
                        db().table("story_people").upsert([dict(story_id=sid, person_id=pid) for pid in additional],
                            on_conflict="story_id,person_id").execute()
                    st.success("Story saved.")
            except Exception as exc:
                st.error(f"Story may have been partially saved: {exc}. Check existing stories before retrying.")
    try:
        stories = rows("stories")
        links = rows("story_people")
        linked = {}
        for item in links:
            linked.setdefault(item["story_id"], set()).add(item["person_id"])
        st.subheader("Existing stories")
        for item in sorted(stories, key=lambda x: x.get("created_at") or "", reverse=True):
            sid = item["story_id"]
            involved = linked.get(sid, {item["person_id"]}) | {item["person_id"]}
            with st.expander(f"{item.get('title') or 'Untitled story'} · {', '.join(sorted(names.get(pid, '?') for pid in involved))}"):
                st.write(item["story"])
                st.caption("Main person: " + names.get(item["person_id"], "Unknown"))
                # No UPDATE policy on stories in current schema. Edit associations only.
                others = st.multiselect("Additional people", [p["person_id"] for p in persons if p["person_id"] != item["person_id"]],
                    default=sorted(involved - {item["person_id"]}), format_func=lambda x: names[x], key="edit_story_"+sid)
                if st.button("Save people associated with story", key="save_story_"+sid):
                    try:
                        old = involved - {item["person_id"]}
                        add = set(others) - old
                        remove = old - set(others)
                        if add:
                            db().table("story_people").upsert([dict(story_id=sid, person_id=pid) for pid in add],
                                on_conflict="story_id,person_id").execute()
                        for pid in remove:
                            db().table("story_people").delete().eq("story_id", sid).eq("person_id", pid).execute()
                        st.success("Story associations updated.")
                        st.rerun()
                    except Exception as exc:
                        st.error(f"Could not update all associations: {exc}")
    except Exception as exc:
        st.error(f"Could not load stories: {exc}")


def residences_page(persons, country_list):
    st.header("🏡 Residential history")
    if not persons:
        st.info("Add a person first.")
        return
    names = {p["person_id"]: label(p) for p in persons}
    with st.form("residence"):
        pid = select_person("Person *", persons, "residence_person")
        a, b = st.columns(2)
        with a:
            place = st.text_input("Place (town or city)")
            region = st.text_input("Region")
            country = select_country("Country", country_list, "residence_country")
        with b:
            start = st.date_input("From", None, min_value=EARLIEST, max_value=date.today(), format="DD/MM/YYYY")
            end = st.date_input("To (blank if unknown/current)", None, min_value=EARLIEST, max_value=date.today(), format="DD/MM/YYYY")
            notes = st.text_area("Residence notes")
        submit = st.form_submit_button("Save residence")
    if submit:
        if not pid:
            st.error("Choose a person.")
        elif not any([clean(place), clean(region), country]):
            st.error("Provide a place, region or country.")
        elif start and end and end < start:
            st.error("End date cannot precede start date.")
        else:
            try:
                db().table("residences").insert(dict(person_id=pid, place_name=clean(place),
                    region=clean(region), country_code=country, start_date=iso(start),
                    end_date=iso(end), notes=clean(notes))).execute()
                st.success("Residence saved.")
            except Exception as exc:
                st.error(f"Could not save residence: {exc}")
    try:
        existing = rows("residences")
        country_names = {c["country_code"]: c["country_name"] for c in country_list}
        if existing:
            st.dataframe(pd.DataFrame([dict(Person=names.get(r["person_id"], "?"),
                Place=r.get("place_name"), Region=r.get("region"),
                Country=country_names.get(r.get("country_code"), ""),
                From=r.get("start_date"), To=r.get("end_date"), Notes=r.get("notes"))
                for r in existing]), hide_index=True, width='stretch')
    except Exception as exc:
        st.error(f"Could not load residences: {exc}")


def export_page():
    st.header("⬇️ Export family data")
    st.warning("Exports contain personal data about living relatives. Store them securely.")
    tables = ["people", "parent_child", "partnerships", "stories", "story_people", "residences", "countries"]
    try:
        data = {table: rows(table) for table in tables}
        st.download_button("Download all tables (JSON)", json.dumps(data, indent=2, default=str).encode(),
                           file_name="family_tree.json", mime="application/json")
        buffer = BytesIO()
        with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
            for table, records in data.items():
                pd.DataFrame(records).to_excel(writer, sheet_name=table, index=False)
        st.download_button("Download all tables (Excel)", buffer.getvalue(), file_name="family_tree.xlsx",
                           mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        for table, records in data.items():
            st.download_button(f"Download {table} CSV", pd.DataFrame(records).to_csv(index=False).encode("utf-8-sig"),
                               file_name=f"{table}.csv", mime="text/csv")
        st.caption("Up to 1,000 rows per table. This is not a complete backup if a table exceeds that limit.")
    except Exception as exc:
        st.error(f"Could not prepare exports: {exc}")


def main():
    if not authenticated():
        login()
        return
    st.sidebar.title("🌳 Family Tree")
    page = st.sidebar.radio("Navigation", ["People", "Add person", "Edit person", "Relationships", "Stories", "Residences", "Export"])
    st.sidebar.divider()
    if st.sidebar.button("Sign out"):
        logout()
    try:
        persons = people() if page != "Export" else []
        country_list = countries() if page in ("Add person", "Edit person", "Relationships", "Residences") else []
    except Exception as exc:
        st.error(f"Could not load data: {exc}")
        return
    if page == "People":
        people_page(persons)
    elif page == "Add person":
        add_person(persons, country_list)
    elif page == "Edit person":
        edit_person(persons, country_list)
    elif page == "Relationships":
        relationships(persons, country_list)
    elif page == "Stories":
        stories_page(persons)
    elif page == "Residences":
        residences_page(persons, country_list)
    else:
        export_page()


if __name__ == "__main__":
    main()
