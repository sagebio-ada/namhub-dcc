"""Write a project wiki page that guides a TDC through its folders and tasks.

The page is built from the plan CSV that ``create-curation-tasks`` reads, so
it can be written, or shown with a dry run, before the folders exist. What
already exists in Synapse is linked: folders, RecordSets and curation tasks.
The page has:

* how to contribute, with the order to fill the records in and why;
* a table of the datasets and their storage folders, one row per Landscape row;
* if the project has Dataset entities at its top level, what they are and
  which folders their files are in;
* a table of the metadata: each record type, its RecordSet, primary key and
  curation task;
* how the metadata was pre-filled, from an optional CSV of sources.

The page is a subpage of the project's wiki, found by its title and updated in
place on later runs. If the project has no wiki, the page becomes its root.
"""

import csv
import datetime
import json
import logging

from synapseclient.core.exceptions import SynapseHTTPError

from namhub_dcc.commands.create_curation_tasks import (
    DATA_FOLDER,
    existing_tasks,
    read_rows,
)
from namhub_dcc.curation_plan import (
    RECORD_FILL_ORDER,
    RECORD_FILL_STEP,
    RECORD_SCHEMAS,
    TDC_DIAGNOSIS_SCHEMA,
    read_landscape,
    upload_date,
)

log = logging.getLogger(__name__)

DEFAULT_TITLE = "Data and metadata guide"
SYNAPSE_URL = "https://www.synapse.org/Synapse:{}"
PROFILE_URL = "https://www.synapse.org/Profile:{}"
TEAM_URL = "https://www.synapse.org/Team:{}"
PREFILL_COLUMNS = ("metadata", "sources")
# Start of the note that the DCC puts in the Comments of a Landscape row it adds,
# for example "Added by the NAMHub DCC on 2026-12-17: <why>".
DCC_ROW_MARKER = "Added by the NAMHub DCC"


def cell(value):
    """Text for a Markdown table cell: no line breaks, and '|' escaped."""
    return " ".join(str(value).split()).replace("|", "\\|")


def link(name, synapse_id):
    """A link to a Synapse entity, or the plain name if it does not exist yet."""
    return f"[{cell(name)}]({SYNAPSE_URL.format(synapse_id)})" if synapse_id else cell(name)


def read_prefill(path):
    """Read the pre-fill CSV: metadata (a record type or LandscapeId) -> sources."""
    with open(path, newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        missing = [c for c in PREFILL_COLUMNS if c not in (reader.fieldnames or [])]
        if missing:
            raise ValueError(f"pre-fill CSV is missing the column(s): {', '.join(missing)}")
        return {row["metadata"].strip(): row["sources"].strip() for row in reader if row["metadata"].strip()}


class ProjectState:
    """Read-only lookups of what already exists in the project."""

    def __init__(self, syn, project_id, parent_id):
        self.syn = syn
        self.project_id = project_id
        self.parent_id = parent_id
        self.tasks = existing_tasks(syn, project_id)
        self.found = {}
        self.missing_folder = False

    def child(self, name, parent_id):
        if parent_id is None:
            return None
        key = (parent_id, name)
        if key not in self.found:
            self.found[key] = self.syn.findEntityId(name, parent_id)
        return self.found[key]

    def folder(self, path):
        current = self.parent_id
        for name in path:
            current = self.child(name, current)
        if current is None:
            self.missing_folder = True
        return current

    def record_count(self, record_set_id):
        """Rows in a RecordSet, or None if it cannot be read."""
        try:
            return len(read_landscape(self.syn, record_set_id))
        except Exception as error:  # noqa: BLE001 - a count is optional on the page
            log.warning("could not read RecordSet %s: %s", record_set_id, error)
            return None

    def datasets(self):
        """The Dataset entities at the top level of the project, with the folders of their files.

        Each is a dict with ``id``, ``name``, ``title``, ``source``, ``files``
        and ``folders`` (``(folder name, file count)``, most files first).
        """
        found, token = [], None
        while True:
            body = {"parentId": self.project_id, "includeTypes": ["dataset"]}
            if token:
                body["nextPageToken"] = token
            page = self.syn.restPOST("/entity/children", json.dumps(body))
            found += page["page"]
            token = page.get("nextPageToken")
            if not token:
                break
        datasets = []
        for header in sorted(found, key=lambda h: h["name"]):
            dataset_id = header["id"]
            annotations = self.syn.restGET(f"/entity/{dataset_id}/annotations2")["annotations"]

            def first(key, annotations=annotations):
                values = annotations.get(key, {}).get("value") or [""]
                return str(values[0])

            folders = []
            try:
                result = self.syn.tableQuery(
                    f"select parentId, count(*) from {dataset_id} group by parentId", resultsAs="rowset"
                )
                for row in result:
                    parent, count = row["values"]
                    folders.append((self.syn.restGET(f"/entity/{parent}")["name"], int(count)))
            except Exception as error:  # noqa: BLE001 - the folders are optional on the page
                log.warning("could not read the files of Dataset %s: %s", dataset_id, error)
            folders.sort(key=lambda f: (-f[1], f[0]))
            datasets.append({
                "id": dataset_id,
                "name": header["name"],
                "title": first("Title"),
                "source": " ".join(v for v in (first("Repository"), first("AlternateName")) if v),
                "files": sum(count for _, count in folders),
                "folders": folders,
            })
        return datasets

    def principal(self, principal_id):
        """A Markdown link to a team or user."""
        try:
            name = self.syn.restGET(f"/team/{principal_id}")["name"]
            return f"[{cell(name)}]({TEAM_URL.format(principal_id)})"
        except SynapseHTTPError:
            pass
        try:
            name = self.syn.restGET(f"/userProfile/{principal_id}")["userName"]
            return f"[{cell(name)}]({PROFILE_URL.format(principal_id)})"
        except SynapseHTTPError:
            return cell(principal_id)


def task_sources(task):
    """The sources listed under "Filled in from" in a task's instructions, or ''.

    The pre-fill step writes them as a heading or a line ``Filled in from``
    followed by ``- `` lines, or as ``Filled in from: <sources>``.
    """
    lines = (task or {}).get("instructions", "").splitlines()
    for number, line in enumerate(lines):
        text = line.strip().lstrip("#").strip()
        if not text.lower().startswith("filled in from"):
            continue
        rest = text[len("filled in from"):].strip(" :")
        if rest:
            return rest
        sources = []
        for following in lines[number + 1:]:
            following = following.strip()
            if following.startswith(("- ", "* ")):
                sources.append(following[2:].strip())
            elif following or sources:
                break
        return "; ".join(sources)
    return ""


def landscape_rows(landscape):
    """Landscape rows by LandscapeId, as dicts."""
    if landscape is None:
        return {}
    return {r["LandscapeId"]: r for r in landscape.to_dict("records") if r.get("LandscapeId")}


def dataset_table(rows, state, landscape):
    """The datasets-and-folders table, as Markdown lines."""
    lines = [
        "| Landscape row | Dataset | Upload by | Folder | Schema | Curation task |",
        "|---|---|---|---|---|---|",
    ]
    for row in rows:
        if row["record_or_file"] == "record" or not row.get("landscape_id"):
            continue
        info = landscape.get(row["landscape_id"], {})
        folder_id = state.folder(row["folder_path"])
        if row["record_or_file"] == "file":
            schema = row["schema_uri"].split("-")[1]
            task = state.tasks.get(row["full_task_name"])
            task_text = cell(row["full_task_name"]) if task else "Added when the folder has files"
        else:
            schema = row["folder_path"][-1].split(" ", 1)[-1] + " (schema to come)"
            task_text = "Added when the schema is registered"
        lines.append(
            f"| {cell(row['landscape_id'])} | {cell(info.get('DatasetName', ''))} "
            f"| {cell(info.get('UploadByDate', ''))} | {link(row['folder_name'], folder_id)} "
            f"| {cell(schema)} | {task_text} |"
        )
    return lines


# Disease-specific diagnosis schemas, such as IBDDiagnosis, are filled like Diagnosis.
BASE_RECORD_TYPE = {schema: "Diagnosis" for schema in TDC_DIAGNOSIS_SCHEMA.values()}


def base_record_type(record_type):
    """The record type in RECORD_SCHEMAS that a record schema is filled like."""
    return BASE_RECORD_TYPE.get(record_type, record_type)


def record_rows(rows):
    """The record rows: RECORD_FILL_ORDER, then the others in the order of RECORD_SCHEMAS."""
    records = [r for r in rows if r["record_or_file"] == "record"]
    names = RECORD_FILL_ORDER + [name for name in RECORD_SCHEMAS if name not in RECORD_FILL_ORDER]
    order = {name: i for i, name in enumerate(names)}
    return sorted(records, key=lambda r: order.get(base_record_type(r["schema_uri"].split("-")[1]), len(order)))


def metadata_table(records, state):
    """The metadata table as Markdown lines, and the record count of each record type."""
    lines = [
        "| Order | Record type | Folder | RecordSet | Primary key | Curation task | Records |",
        "|---|---|---|---|---|---|---|",
    ]
    counts = {}
    for row in records:
        record_type = row["schema_uri"].split("-")[1]
        folder_id = state.folder(row["folder_path"])
        task = state.tasks.get(row["full_task_name"])
        record_set_id = (task or {}).get("taskProperties", {}).get("recordSetId") or state.child(
            row["record_set_name"], folder_id
        )
        count = state.record_count(record_set_id) if record_set_id else None
        counts[record_type] = count
        lines.append(
            f"| {RECORD_FILL_STEP.get(base_record_type(record_type), '')} "
            f"| {cell(record_type)} | {link(row['folder_name'], folder_id)} "
            f"| {link(row['record_set_name'], record_set_id)} | {cell(', '.join(row['upsert_keys']))} "
            f"| {cell(row['full_task_name']) if task else cell(row['full_task_name']) + ' (to be created)'} "
            f"| {'' if count is None else count} |"
        )
    return lines, counts


def prefill_section(rows, records, counts, state, prefill):
    """The pre-fill section, as Markdown lines.

    The sources of each record type or Landscape row come from the pre-fill
    CSV, or else from the "Filled in from" part of its task's instructions.
    """
    entries = []
    for row in records:
        record_type = row["schema_uri"].split("-")[1]
        sources = prefill.get(record_type) or task_sources(state.tasks.get(row["full_task_name"]))
        count = counts.get(record_type)
        if sources or count:
            entries.append((record_type, "" if count is None else count, sources or "Not recorded"))
    for row in rows:
        if row["record_or_file"] != "file" or not row.get("landscape_id"):
            continue
        sources = prefill.get(row["landscape_id"]) or task_sources(state.tasks.get(row["full_task_name"]))
        if sources:
            entries.append((f"{row['landscape_id']} files", "", sources))
    if not entries:
        return ["Nothing has been pre-filled yet."]
    lines = [
        ("Some metadata was filled in before the project was shared, from the sources below. "
        "Please check every value and correct anything that is wrong."),
        "",
        "| Metadata | Records | Filled in from |",
        "|---|---|---|",
    ]
    return lines + [f"| {cell(name)} | {count} | {cell(sources)} |" for name, count, sources in entries]


def dcc_rows_section(rows, landscape):
    """The Landscape rows the DCC added, as Markdown lines (empty if there are none).

    A row counts as added by the DCC when its Comments contain ``DCC_ROW_MARKER``.
    The text before the marker says what the row holds; the note from the
    marker on says when and why it was added.
    """
    folders = {r["landscape_id"]: r["folder_name"] for r in rows if r.get("landscape_id")}
    added = [r for r in landscape.values() if DCC_ROW_MARKER in r.get("Comments", "")]
    if not added:
        return []
    lines = [
        "### Landscape rows added by the DCC",
        "",
        "The DCC added these rows to the Landscape, so that data it had already curated has a folder.",
        "",
        "| Landscape row | Dataset | Folder | What it holds | Why it was added |",
        "|---|---|---|---|---|",
    ]
    for row in sorted(added, key=lambda r: r["LandscapeId"]):
        holds, _, why = row["Comments"].partition(DCC_ROW_MARKER)
        lines.append(
            f"| {cell(row['LandscapeId'])} | {cell(row.get('DatasetName', ''))} "
            f"| {cell(folders.get(row['LandscapeId'], 'No folder yet'))} | {cell(holds)} "
            f"| {cell(DCC_ROW_MARKER + why)} |"
        )
    return lines


def datasets_section(datasets):
    """The section about the project's Dataset entities, as Markdown lines, or [] if it has none."""
    if not datasets:
        return []
    lines = [
        "## Datasets already in this project",
        "",
        ("A Dataset is a curated collection of files, shown as one table with its own description "
         "and metadata, here for a dataset that is already published. It holds no copies: it lists "
         "files that live in the folders above, so the files and their metadata are the same in both "
         "places. When files are added or replaced, the DCC updates the Dataset and saves a new version."),
        "",
        "| Dataset | Title | Source | Files | Where its files are |",
        "|---|---|---|---|---|",
    ]
    for dataset in datasets:
        where = ", ".join(f"{name} ({count})" for name, count in dataset["folders"])
        lines.append(
            f"| {link(dataset['name'], dataset['id'])} | {cell(dataset['title'])} | {cell(dataset['source'])} "
            f"| {dataset['files']} | {cell(where)} |"
        )
    return lines


def deferred_note(rows, landscape):
    """A note on the Landscape rows that have no folder yet, or None."""
    planned = {r.get("landscape_id") for r in rows}
    later = [r for lid, r in landscape.items() if lid not in planned]
    if not later:
        return None
    dates = sorted(d for d in (upload_date(r.get("UploadByDate", "")) for r in later) if d)
    when = f", due from {dates[0].isoformat()}" if dates else ""
    return (
        f"{len(later)} more Landscape rows{when}, have no folder yet. Folders are made only for "
        "the data that is coming next: the rows due within a year, or, if none is, the first "
        "datasets expected. This keeps the project to what is to be uploaded soon. The other "
        "rows get folders, and rows in this table, as their dates come near."
    )


def build_markdown(rows, state, landscape=None, prefill=None, today=None):
    """Return the Markdown of the guide page."""
    today = today or datetime.date.today()
    landscape = landscape_rows(landscape)
    records = record_rows(rows)
    assignee_ids = {r.get("assignee_id") or (state.tasks.get(r["full_task_name"]) or {}).get("assigneePrincipalId")
                    for r in rows if r.get("full_task_name")}
    teams = ", ".join(state.principal(t) for t in sorted(a for a in assignee_ids if a and a != "0"))
    has_placeholders = any(r["record_or_file"] == "folder" and r.get("landscape_id") for r in rows)

    lines = [
        ("This page shows where each dataset's files go in this project and where its "
        f"metadata is entered. It was last updated on {today.isoformat()}."),
        "",
        "## How to contribute",
        "",
        "1. Upload the files of each Landscape row to its folder, listed under Datasets and folders.",
        "2. Enter the metadata in the curation tasks"
        + (f", which are assigned to {teams}." if teams else "."),
        "3. Fill the records in this order: " + ", ".join(RECORD_FILL_ORDER) + ". A record refers to "
        "others by their IDs, and can only refer to one that is already there: a model refers to "
        "its individual, a biospecimen to its individual and, if one was used, its model, and an "
        "exposure to its biospecimen. A NAM is the approach applied to the biospecimens derived "
        "from the individuals and models, so the NAMs come after those and before the "
        "biospecimens. Diagnosis and treatment records refer to an individual, so fill them "
        "after the Individual records. The Order column under Metadata shows this.",
        "4. Complete every required field, and the optional fields you have information for.",
    ]
    lines += ["", "## Datasets and folders", ""]
    lines += dataset_table(rows, state, landscape)
    lines.append("")
    if state.missing_folder:
        lines.append("Folders that are not created yet are shown without a link.")
    if has_placeholders:
        lines.append(
            "A schema marked \"(schema to come)\" is not in NAMhub yet. You can upload the files "
            "now; the metadata task is added once the schema is registered."
        )
    note = deferred_note(rows, landscape)
    if note:
        lines += ["", note]
    added = dcc_rows_section(rows, landscape)
    if added:
        lines += [""] + added
    datasets = datasets_section(state.datasets())
    if datasets:
        lines += [""] + datasets
    lines += ["", "## Metadata", ""]
    table, counts = metadata_table(records, state)
    lines += table
    others = [r["folder_name"] for r in rows if r["record_or_file"] == "folder" and not r.get("landscape_id")]
    if others:
        names = " and ".join([", ".join(others[:-1]), others[-1]] if len(others) > 1 else others)
        lines += ["", f"The {names} {'folders have' if len(others) > 1 else 'folder has'} no task yet."]
    lines += ["", "## How the metadata was pre-filled", ""]
    lines += prefill_section(rows, records, counts, state, prefill or {})
    return "\n".join(lines) + "\n"


def wiki_headers(syn, project_id):
    """The project's wiki pages as a list of {id, title, parentId}; empty if it has no wiki."""
    headers, offset = [], 0
    while True:
        try:
            page = syn.restGET(f"/entity/{project_id}/wikiheadertree2?offset={offset}&limit=50")
        except SynapseHTTPError as error:
            if error.response is not None and error.response.status_code == 404:
                return headers
            raise
        headers += page.get("results", [])
        offset += 50
        if offset >= page.get("totalNumberOfResults", 0):
            return headers


def store_page(syn, project_id, title, markdown, dry_run=False):
    """Create or update the guide page. Return a sentence saying what was (or would be) done."""
    headers = wiki_headers(syn, project_id)
    root = next((h for h in headers if not h.get("parentId")), None)
    page = next((h for h in headers if h.get("title") == title), None)
    if page:
        action = f"update the wiki page {page['id']} ({title!r})"
        if not dry_run:
            body = syn.restGET(f"/entity/{project_id}/wiki/{page['id']}")
            body["markdown"] = markdown
            syn.restPUT(f"/entity/{project_id}/wiki/{page['id']}", body=json.dumps(body))
    elif root:
        action = f"create the wiki page {title!r} below the root page {root['id']}"
        if not dry_run:
            body = {"title": title, "markdown": markdown, "parentWikiId": root["id"]}
            page = syn.restPOST(f"/entity/{project_id}/wiki", body=json.dumps(body))
            action += f" (page {page['id']})"
    else:
        action = f"create the root wiki page {title!r} (the project has no wiki)"
        if not dry_run:
            page = syn.restPOST(f"/entity/{project_id}/wiki", body=json.dumps({"title": title, "markdown": markdown}))
            action += f" (page {page['id']})"
    return ("would " if dry_run else "") + action


def write_project_wiki(syn, project_id, csv_path, parent_id=None, landscape_id=None, prefill_path=None,
                       title=DEFAULT_TITLE, out_path=None, dry_run=False):
    """Build the guide page and write it to the project wiki (not with ``dry_run``)."""
    rows = read_rows(csv_path)
    prefill = read_prefill(prefill_path) if prefill_path else None
    if parent_id is None:
        parent_id = syn.findEntityId(DATA_FOLDER, project_id)
    state = ProjectState(syn, project_id, parent_id)
    landscape = read_landscape(syn, landscape_id) if landscape_id else None
    markdown = build_markdown(rows, state, landscape, prefill)
    if out_path:
        with open(out_path, "w", encoding="utf-8") as handle:
            handle.write(markdown)
        log.info("wrote the page to %s", out_path)
    log.info("%s", store_page(syn, project_id, title, markdown, dry_run))
    return markdown
