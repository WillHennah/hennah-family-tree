"""Family Tree v2.5.2: Streamlit + Supabase. Run: streamlit run app.py"""
from datetime import date
from io import BytesIO
import json

import pandas as pd
from graphviz import Digraph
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


# Stable ordering is essential when requesting successive pages.
# story_people has a composite primary key; all other tables have one UUID key.
TABLE_ORDER = {
    "people": ("person_id",),
    "parent_child": ("relationship_id",),
    "partnerships": ("partnership_id",),
    "stories": ("story_id",),
    "story_people": ("story_id", "person_id"),
    "residences": ("residence_id",),
    "countries": ("country_code",),
}


def rows(table, columns="*", limit=1000):
    """Retrieve every accessible record in deterministic batches.

    The legacy 'limit' parameter is retained for existing calls, but now acts
    as a batch-size hint, NOT a total-row limit. Each request fetches at most
    500 records, safely below the default Supabase API cap of 1,000.

    If any page fails, the exception propagates instead of returning an
    incomplete result that might be mistaken for a full export.
    """
    if table not in TABLE_ORDER:
        raise ValueError(f"Unknown table for pagination: {table}")
    page_size = min(max(int(limit), 1), 500)
    all_rows = []
    start = 0
    while True:
        query = db().table(table).select(columns)
        for key in TABLE_ORDER[table]:
            query = query.order(key)
        batch = query.range(start, start + page_size - 1).execute().data or []
        all_rows.extend(batch)
        if len(batch) < page_size:
            return all_rows
        start += page_size


def people():
    return sorted(rows("people"), key=lambda p: ((p.get("last_name") or "").casefold(),
                                             (p.get("first_name") or "").casefold(), p.get("date_of_birth") or ""))


def countries():
    return sorted(rows("countries", "country_code,country_name", 300), key=lambda c: c["country_name"])


def format_date(value, missing="Unknown"):
    """Format a stored ISO date for display; never change the stored value."""
    if not value:
        return missing
    try:
        if isinstance(value, date):
            return value.strftime("%d-%m-%Y")
        return date.fromisoformat(str(value)).strftime("%d-%m-%Y")
    except (ValueError, TypeError):
        return str(value)


def label(p):
    name = " ".join(filter(None, [p.get("first_name"), p.get("middle_names"), p.get("last_name")]))
    return f"{name} ({format_date(p.get('date_of_birth'), '?')})" + (f" · {p['place_of_birth']}" if p.get("place_of_birth") else "")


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




def handle_auth_callback():
    """Handle Supabase token-hash invitation/recovery URLs, if configured.

    The default Supabase ConfirmationURL typically redirects with a URL fragment.
    Streamlit cannot read that fragment, so it is NOT supported by this handler.
    """
    params = st.query_params
    token_hash = params.get("token_hash")
    kind = params.get("type")
    if not token_hash:
        return
    # Immediately remove the one-time token from the visible URL.
    st.query_params.clear()
    if kind not in ("invite", "recovery"):
        st.session_state.auth_message = "Unsupported or invalid authentication link."
        return
    try:
        result = db().auth.verify_otp({"token_hash": token_hash, "type": kind})
        if result.user and result.session:
            st.session_state.password_setup = kind
            st.session_state.auth_message = None
        else:
            st.session_state.auth_message = "The link could not be verified. Request a new invitation or reset."
    except Exception:
        # Avoid displaying potentially sensitive token-bearing errors.
        st.session_state.auth_message = "This authentication link is invalid or expired. Request a new one."


def password_setup_screen():
    """Prompt immediately after a verified invitation or recovery callback."""
    mode = st.session_state.get("password_setup")
    st.title("🌳 Family Tree")
    st.subheader("Set your password" if mode == "invite" else "Choose a new password")
    with st.form("password_setup_form"):
        new = st.text_input("New password", type="password")
        confirm = st.text_input("Confirm new password", type="password")
        submitted = st.form_submit_button("Save password", type="primary")
    if submitted:
        if len(new) < 12:
            st.error("Use at least 12 characters.")
        elif new != confirm:
            st.error("The passwords do not match.")
        else:
            try:
                db().auth.update_user({"password": new})
                st.session_state.pop("password_setup", None)
                st.session_state.auth_message = "Your password has been saved. Welcome!"
                st.rerun()
            except Exception as exc:
                st.error(f"Could not update password: {exc}")


def account_page():
    st.header("🔐 Account")
    try:
        user = db().auth.get_user().user
        st.write(f"Signed in as **{user.email}**")
    except Exception:
        st.warning("Your session has expired. Please sign in again.")
        return
    st.subheader("Change password")
    st.caption("For beta accounts, change the temporary password after your first login.")
    with st.form("change_password_form"):
        new = st.text_input("New password", type="password")
        confirm = st.text_input("Confirm new password", type="password")
        submit = st.form_submit_button("Update password")
    if submit:
        if len(new) < 12:
            st.error("Use at least 12 characters.")
        elif new != confirm:
            st.error("Passwords do not match.")
        else:
            try:
                db().auth.update_user({"password": new})
                st.success("Password updated successfully.")
            except Exception as exc:
                st.error(f"Password update failed: {exc}")


def password_help():
    with st.expander("Forgot your password?"):
        st.write("For this initial beta, contact the family-tree administrator to reset your account. "
                 "The default Supabase recovery link requires additional callback handling before "
                 "self-service password resets can be enabled safely.")

def login():
    st.title("The Hennah Family Tree")
    st.write("Explore and preserve our family history. Sign in to browse or contribute.")
    message = st.session_state.pop("auth_message", None)
    if message:
        st.info(message)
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
    password_help()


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
    st.header("Add a person")
    st.caption("Only first name, last name and date of birth are required sections.")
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
        display_df = pd.DataFrame(found).copy()
        for col in ("date_of_birth", "date_of_death"):
            display_df[col] = display_df[col].apply(lambda v: format_date(v, "") if v else "")
        st.dataframe(display_df[["first_name", "middle_names", "last_name", "date_of_birth",
            "place_of_birth", "birth_region", "birth_country_code", "date_of_death"]],
            hide_index=True, width='stretch')
    else:
        st.info("No matching people.")
    st.caption("Search covers all people currently available in the database.")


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
        f" · {format_date(mapping[x].get('start_date'), 'date unknown')}", key="edit_partnership_id")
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
    st.header("Relationships")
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
                From=format_date(r.get("start_date"), ""),
                To=format_date(r.get("end_date"), ""), Notes=r.get("notes"))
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
        st.caption("Exports include all records retrieved from each table. Keep downloaded family data private.")
    except Exception as exc:
        st.error(f"Could not prepare exports: {exc}")


def navigate(page, person_id=None):
    """Navigate within Streamlit and keep shareable profile URLs in sync."""
    st.session_state.pending_page = page
    if page == "Profile" and person_id:
        st.query_params["person"] = person_id
        st.session_state.profile_id = person_id
    else:
        st.query_params.clear()
        st.session_state.pop("profile_id", None)
    st.rerun()


def country_summary(persons):
    """Countries associated with recorded life events, not citizenship."""
    codes = set()
    for p in persons:
        for field in ("birth_country_code", "death_country_code", "burial_country_code"):
            if p.get(field):
                codes.add(p[field])
    for table, field in (("residences", "country_code"), ("partnerships", "start_country_code")):
        for row in rows(table, field):
            if row.get(field):
                codes.add(row[field])
    return codes


def home_page(persons):
    st.title("The Hennah Family History")
    st.write("Discover the people, connections and memories that make up our family story. "
             "Search for a relative or share what you know to help preserve our history for future generations. "
             "\nWhile this started with the Hennah family, feel free to add people down any ancestral line")
    st.subheader("🔎 Find a family member")
    search = st.text_input("Search by name, birth date or birthplace", placeholder="e.g. Hennah, Burgess, 1920…", key="home_search")
    if search.strip():
        terms = search.casefold().split()
        # Match the human-readable date and the stored ISO date, so older searches still work.
        matches = [p for p in persons if all(term in (label(p) + " " + (p.get("date_of_birth") or "")).casefold()
                                              for term in terms)]
        if matches:
            for person in matches[:20]:
                if st.button(label(person), key="search_"+person["person_id"], width='stretch'):
                    navigate("Profile", person["person_id"])
            if len(matches) > 20:
                st.caption("Showing the first 20 matches. Refine your search to narrow the list.")
        else:
            st.info("No matching person found. You can add them using the button below.")
    st.divider()
    a, b, c = st.columns(3)
    with a:
        if st.button("➕ Add someone", width='stretch', type="primary"):
            navigate("Add person")
    with b:
        if st.button("✏️ Add information", width='stretch'):
            navigate("Edit person")
    with c:
        if st.button("📖 Share a memory", width='stretch'):
            navigate("Stories")
    st.divider()
    try:
        story_count = len(rows("stories", "story_id"))
        country_codes = country_summary(persons)
        a, b, c = st.columns(3)
        a.metric("People recorded", len(persons))
        b.metric("Family stories", story_count)
        c.metric("Countries represented", len(country_codes))
        st.caption("Countries represented includes recorded birth, death, burial, residence and partnership locations. "
                   "Unknown locations are excluded.")
    except Exception as exc:
        st.caption(f"Family statistics are temporarily unavailable: {exc}")
    st.info("Have a correction or a family memory to share? Every contribution helps build a richer family history.")



def pedigree_chart(persons, focus_id, parent_links, partnerships):
    """A compact pedigree using recorded parent sets and invisible family junctions.

    Every parent-child link is explicit. Marriage does not imply parenthood.
    Junctions connect siblings sharing an identical recorded parent set.
    """
    by_id = {p["person_id"]: p for p in persons}
    parents_of, children_of = {}, {}
    for link in parent_links:
        a, b = link["parent_id"], link["child_id"]
        if a in by_id and b in by_id:
            parents_of.setdefault(b, []).append(link)
            children_of.setdefault(a, []).append(link)

    ancestor_ids, frontier = set(), {focus_id}
    for _ in range(2):
        frontier = {r["parent_id"] for child in frontier for r in parents_of.get(child, [])}
        ancestor_ids.update(frontier)

    direct_parents = {r["parent_id"] for r in parents_of.get(focus_id, [])}
    siblings = {r["child_id"] for parent in direct_parents for r in children_of.get(parent, [])}
    siblings.discard(focus_id)
    children = {r["child_id"] for r in children_of.get(focus_id, [])}
    partners = set()
    for r in partnerships:
        a, b = r["person1_id"], r["person2_id"]
        if a == focus_id and b in by_id:
            partners.add(b)
        if b == focus_id and a in by_id:
            partners.add(a)

    visible = (ancestor_ids | direct_parents | siblings | children | partners | {focus_id}) & by_id.keys()
    # Show other explicitly recorded parents of the selected person's children.
    for child in children:
        visible.update(r["parent_id"] for r in parents_of.get(child, []) if r["parent_id"] in by_id)

    def order(person_id):
        person = by_id[person_id]
        return (person.get("date_of_birth") or "9999-12-31",
                (person.get("last_name") or "").casefold(),
                (person.get("first_name") or "").casefold(), person_id)

    # Unique DOT graph identity for each focal person. The figure is recreated
    # on each rerun rather than cached across profiles.
    dot = Digraph(name="pedigree_" + focus_id.replace("-", "_"))
    dot.attr(rankdir="TB", bgcolor="transparent", nodesep="0.36", ranksep="0.75",
             pad="0.25", splines="ortho", newrank="true", outputorder="edgesfirst")
    dot.attr("node", shape="box", style="rounded,filled", fontname="Arial",
             fontsize="10", margin="0.14,0.10", fillcolor="#F8FAFC",
             color="#CBD5E1", fontcolor="#475569")
    dot.attr("edge", arrowhead="none", color="#64748B", penwidth="1.4")

    for person_id in sorted(visible, key=order):
        person = by_id[person_id]
        name = " ".join(filter(None, [person.get("first_name"), person.get("last_name")]))
        born = (person.get("date_of_birth") or "")[:4] or "?"
        died = (person.get("date_of_death") or "")[:4]
        years = f"{born}-{died}" if died else f"b. {born}"
        style = {}
        if person_id == focus_id:
            style = dict(fillcolor="#DBEAFE", color="#1D4ED8", fontcolor="#1E3A8A", penwidth="2.5")
        elif person_id in direct_parents | children | partners:
            style = dict(fillcolor="#EFF6FF", color="#64748B")
        dot.node("p_" + person_id, f"{name}\n{years}", **style)

    # Group children by their exact recorded parent set. A common junction
    # creates a sibling branch, without inventing an unrecorded second parent.
    families = {}
    for child in sorted(visible, key=order):
        known_parents = tuple(sorted({r["parent_id"] for r in parents_of.get(child, [])
                                      if r["parent_id"] in visible}))
        if known_parents:
            families.setdefault(known_parents, []).append(child)

    for number, (parent_ids, family_children) in enumerate(families.items()):
        junction = f"family_{number}_{focus_id.replace('-', '_')}"
        dot.node(junction, label="", shape="point", width="0.035", height="0.035",
                 style="filled", fillcolor="#64748B", color="#64748B")
        for parent in parent_ids:
            relevant = [r for child in family_children for r in parents_of.get(child, [])
                        if r["parent_id"] == parent]
            uncertain = any(r.get("confidence") in ("Probable", "Possible") for r in relevant)
            dot.edge("p_" + parent, junction,
                     style="dashed" if uncertain else "solid",
                     color="#94A3B8" if uncertain else "#64748B")
        for child in sorted(family_children, key=order):
            relevant = [r for r in parents_of.get(child, []) if r["parent_id"] in parent_ids]
            uncertain = any(r.get("confidence") in ("Probable", "Possible") for r in relevant)
            dot.edge(junction, "p_" + child,
                     style="dashed" if uncertain else "solid",
                     color="#94A3B8" if uncertain else "#64748B")

    # Partners are connected horizontally where possible. Multiple partnerships
    # are independent; no child is assigned to a partnership automatically.
    seen_partners = set()
    for r in partnerships:
        a, b = r["person1_id"], r["person2_id"]
        pair = tuple(sorted((a, b)))
        if focus_id not in pair or a not in visible or b not in visible or pair in seen_partners:
            continue
        seen_partners.add(pair)
        dot.edge("p_" + a, "p_" + b, dir="none", constraint="false",
                 color="#B7791F", penwidth="1.6",
                 style="dashed" if r.get("confidence") in ("Probable", "Possible") else "solid")

    # Rank constraints and invisible edges encourage chronological siblings.
    for group in (siblings | {focus_id}, children):
        ordered = sorted(group & visible, key=order)
        if len(ordered) > 1:
            with dot.subgraph() as rank:
                rank.attr(rank="same")
                for person_id in ordered:
                    rank.node("p_" + person_id)
                for left, right in zip(ordered, ordered[1:]):
                    rank.edge("p_" + left, "p_" + right, style="invis", weight="100")

    # Render a fresh PNG for each focal person. Unlike SVG, PNG bytes are
    # directly supported by st.image and do not need HTML rendering.
    try:
        png = dot.pipe(format="png")
    except Exception as exc:
        st.error("Pedigree PNG could not be generated. Check that Graphviz 'dot' is installed.")
        st.caption(str(exc))
        return
    with st.container(key="pedigree_png_" + focus_id):
        st.image(png, width='stretch',
                 alt="Family pedigree centered on " + label(by_id[focus_id]))
    st.caption("Blue: selected person · Pale blue: immediate family · Grey: wider family. "
               "Parent-child branches come only from recorded links. Gold: partnership. "
               "Dashed branches: uncertain relationships. Layout is approximate.")
    other_ids = sorted(visible - {focus_id}, key=order)
    if other_ids:
        selected = st.selectbox("Explore another person shown above", [None] + other_ids,
                                format_func=lambda x: label(by_id[x]) if x else "Select a relative",
                                key="pedigree_jump_" + focus_id)
        if selected and st.button("Open selected profile", key="pedigree_go_" + focus_id):
            navigate("Profile", selected)


def profile_page(persons, pid):
    by_id = {p["person_id"]: p for p in persons}
    p = by_id.get(pid)
    if not p:
        st.warning("This profile is unavailable or not in the current results.")
        if st.button("Return home"):
            navigate("Home")
        return
    if st.button("← Back to home"):
        navigate("Home")
    st.title(" ".join(filter(None, [p.get("first_name"), p.get("middle_names"), p.get("last_name")])))
    st.caption(f"Born: {format_date(p.get('date_of_birth'))} · Died: {format_date(p.get('date_of_death'), 'Not recorded')}")
    st.caption("This page can be shared with another approved family member using the browser URL. Sign-in is required.")
    st.subheader("🌳 Family pedigree")
    try:
        pc = rows("parent_child")
        partnerships = rows("partnerships")
        pedigree_chart(persons, pid, pc, partnerships)
    except Exception as exc:
        st.error(f"Could not display pedigree: {exc}")
    st.subheader("Family connections")
    st.caption("Select a relative below to navigate to their profile.")
    try:
        pc = rows("parent_child")
        partnerships = rows("partnerships")
        groups = {
            "Parents": [r["parent_id"] for r in pc if r["child_id"] == pid],
            "Children": [r["child_id"] for r in pc if r["parent_id"] == pid],
            "Partners": [r["person2_id"] if r["person1_id"] == pid else r["person1_id"]
                         for r in partnerships if pid in (r["person1_id"], r["person2_id"])],
        }
        # Birth dates remain ISO in the database: ISO string sorting is chronological.
        # Missing dates come last. Names give a stable tie-breaker for equal dates.
        groups["Children"] = sorted(groups["Children"], key=lambda child_id: (
            by_id.get(child_id, {}).get("date_of_birth") or "9999-12-31",
            (by_id.get(child_id, {}).get("last_name") or "").casefold(),
            (by_id.get(child_id, {}).get("first_name") or "").casefold(),
            child_id,
        ))
        for group, ids in groups.items():
            st.markdown(f"**{group}**")
            if not ids:
                st.caption("None recorded")
            for idx, related_id in enumerate(ids):
                relative = by_id.get(related_id)
                if relative and st.button(label(relative), key=f"profile_{pid}_{group}_{idx}_{related_id}"):
                    navigate("Profile", related_id)
    except Exception as exc:
        st.error(f"Could not load family connections: {exc}")
    st.divider()
    st.subheader("👤 About this person")
    facts = [
        ("Full name", " ".join(filter(None, [p.get("first_name"), p.get("middle_names"), p.get("last_name")]))),
        ("Birth surname", p.get("birth_surname")), ("Born", format_date(p.get("date_of_birth"))),
        ("Birthplace", p.get("place_of_birth")), ("Birth region", p.get("birth_region")),
        ("Birth country", p.get("birth_country_code")), ("Died", format_date(p.get("date_of_death"), "Not recorded")),
        ("Place of death", p.get("place_of_death")), ("Burial place", p.get("burial_place")),
        ("Occupation", p.get("occupation")), ("Places lived", p.get("places_lived")),
    ]
    for field, value in facts:
        if value:
            st.write(f"**{field}:** {value}")
    if p.get("biography"):
        st.subheader("Biography")
        st.write(p["biography"])
    if p.get("notes"):
        with st.expander("Additional notes"):
            st.write(p["notes"])
    try:
        residence_records = [r for r in rows("residences") if r["person_id"] == pid]
        if residence_records:
            st.subheader("🏡 Places lived")
            for r in residence_records:
                where = ", ".join(x for x in [r.get("place_name"), r.get("region"), r.get("country_code")] if x)
                st.write(f"{where} · {format_date(r.get('start_date'), '?')} to {format_date(r.get('end_date'), '?')}")
    except Exception as exc:
        st.caption(f"Residence information unavailable: {exc}")
    st.divider()
    st.subheader("📖 Stories and memories")
    try:
        linked_ids = {r["story_id"] for r in rows("story_people") if r["person_id"] == pid}
        stories = [r for r in rows("stories") if r["person_id"] == pid or r["story_id"] in linked_ids]
        if not stories:
            st.caption("No stories recorded yet.")
        for story in sorted(stories, key=lambda r: r.get("created_at") or "", reverse=True):
            with st.expander(story.get("title") or "Untitled story"):
                st.write(story["story"])
    except Exception as exc:
        st.error(f"Could not load stories: {exc}")
    st.divider()
    a, b = st.columns(2)
    with a:
        if st.button("✏️ Edit personal information", width='stretch'):
            st.session_state.edit_pid = pid
            navigate("Edit person")
    with b:
        if st.button("📖 Add a story", width='stretch'):
            st.session_state.story_main = pid
            navigate("Stories")


def sidebar_changed():
    if st.session_state.nav_widget != "Profile":
        st.query_params.clear()
        st.session_state.last_profile_param = None


def main():
    handle_auth_callback()
    if st.session_state.get("password_setup"):
        password_setup_screen()
        return
    if not authenticated():
        login()
        return
    message = st.session_state.pop("auth_message", None)
    if message:
        st.success(message)
    pages = ["Home", "Profile", "Add person", "Edit person", "Relationships", "Stories", "Residences", "Export", "People", "Account"]
    requested = st.query_params.get("person")
    if requested:
        if requested != st.session_state.get("profile_id"):
            st.session_state.profile_id = requested
            st.session_state.pending_page = "Profile"
        elif st.session_state.get("nav_widget") not in ("Profile", None) and "pending_page" not in st.session_state:
            st.session_state.pending_page = "Profile"
    st.session_state.last_profile_param = requested
    if "pending_page" in st.session_state:
        st.session_state.nav_widget = st.session_state.pop("pending_page")
    if "nav_widget" not in st.session_state:
        st.session_state.nav_widget = "Home"
    st.sidebar.title("🌳 Family Tree")
    page = st.sidebar.radio("Navigation", pages, key="nav_widget", on_change=sidebar_changed)
    st.sidebar.divider()
    if st.sidebar.button("Sign out"):
        logout()
    try:
        persons = people() if page != "Export" else []
        country_list = countries() if page in ("Add person", "Edit person", "Relationships", "Residences") else []
    except Exception as exc:
        st.error(f"Could not load data: {exc}")
        return
    if page == "Home":
        home_page(persons)
    elif page == "Profile":
        profile_id = st.session_state.get("profile_id")
        if profile_id:
            profile_page(persons, profile_id)
        else:
            st.info("Find a person on the home page to open their profile.")
    elif page == "People":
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
    elif page == "Account":
        account_page()
    else:
        export_page()


if __name__ == "__main__":
    main()
