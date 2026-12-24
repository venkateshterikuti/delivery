"""Build request-local labels and relationships from reviewed application pointers."""
from collections import Counter
from .common import LPAError
from .requirements import ARC, NS

MAX_BORROWERS = 5
OWNER_TYPES = {"ASSET", "LIABILITY", "EXPENSE", "SERVICE"}
INCOME_ARC = "CURRENT_INCOME_ITEM_IsAssociatedWith_EMPLOYER"


def check_graph(config, resolve):
    required = {"borrowers", "borrower_id", "incomes", "employment_indicator",
                "income_employer_id", "employers", "employer_id", "ownership"}
    if not isinstance(config, dict) or set(config) - {"organizations"} != required or not isinstance(config["ownership"], list):
        raise LPAError("Incomplete application_graph configuration")

    def pointer(value, prefix):
        if not isinstance(value, str) or not value.startswith(prefix + "/"):
            raise LPAError(f"Application graph requires a {prefix}/ pointer")
        resolve(value, {}, {})

    for key in required - {"ownership"}:
        pointer(config[key], "$" if key == "borrowers" else "@")
    for group in config["ownership"]:
        if (not isinstance(group, dict) or set(group) != {"type", "source", "owners"}
                or group["type"] not in OWNER_TYPES):
            raise LPAError("Unsupported applicant ownership mapping")
        pointer(group["source"], "$")
        pointer(group["owners"], "@")
    if "organizations" in config:
        path = config["organizations"]
        pointer(path, "$")
        if path in {config["borrowers"], *(g["source"] for g in config["ownership"])} or "*" in path.split("/"):
            raise LPAError("Submitting organizations require a separate application collection")


def bind_graph(data, config, resolve, missing):
    """Work on a private copy. No client IDs appear in generated link labels."""
    if "__relationships" in data:
        raise LPAError("Reserved application graph data supplied")
    links = []
    labels = {}

    def array(path, parent):
        items = resolve(path, data, parent)
        if not isinstance(items, list) or any(not isinstance(v, dict) for v in items):
            raise LPAError(f"Expected an array of objects at {path}")
        return items

    def identity(value):
        if type(value) not in (str, int) or not str(value).strip() or str(value) != str(value).strip():
            raise LPAError("Expected a nonempty application identifier")
        return str(value)

    def mark(item, prefix, index, tag, owner=None):
        if "__link" in item:
            raise LPAError("Reserved or repeated application graph record")
        label = f"{prefix}_{index}"
        if label in labels:
            raise LPAError("Duplicate generated relationship label")
        labels[label] = (tag, owner)
        item["__link"] = {"label": label, "sequence": index}
        return label

    def link(kind, source, target):
        links.append({"sequence": len(links) + 1, "arcrole": ARC + kind,
                      "from": source, "to": target})

    if "organizations" in config and not array(config["organizations"], data):
        raise LPAError("The reviewed submitting organization list must be nonempty")
    borrowers = array(config["borrowers"], data)
    if not 1 <= len(borrowers) <= MAX_BORROWERS:
        raise LPAError(f"Expected between 1 and {MAX_BORROWERS} borrowers")
    roles = {}
    for number, borrower in enumerate(borrowers, 1):
        key = identity(resolve(config["borrower_id"], data, borrower))
        if key in roles:
            raise LPAError("Duplicate borrower identifier")
        role = mark(borrower, "BORROWER", number, "ROLE")
        roles[key] = role
        jobs = {}
        for i, employer in enumerate(array(config["employers"], borrower), 1):
            key = identity(resolve(config["employer_id"], data, employer))
            if key in jobs:
                raise LPAError("Duplicate employer identifier for one borrower")
            jobs[key] = mark(employer, f"EMPLOYER_{number}", i, "EMPLOYER", role)
        for i, income in enumerate(array(config["incomes"], borrower), 1):
            label = mark(income, f"INCOME_{number}", i, "CURRENT_INCOME_ITEM", role)
            employed = resolve(config["employment_indicator"], data, income)
            employer = resolve(config["income_employer_id"], data, income)
            if type(employed) is not bool:
                raise LPAError("Each income needs a boolean employment indicator")
            if employed:
                target = jobs.get(identity(employer))
                if target is None:
                    raise LPAError("Income must reference this borrower's employer")
                link(INCOME_ARC, label, target)
            elif employer is not missing and employer is not None:
                raise LPAError("Non-employment income cannot reference an employer")

    for group in config["ownership"]:
        kind = group["type"]
        for i, record in enumerate(array(group["source"], data), 1):
            label = mark(record, kind, i, kind)
            owners = resolve(group["owners"], data, record)
            if not isinstance(owners, list) or not owners:
                raise LPAError("Explicit applicant owners are required")
            keys = [identity(owner) for owner in owners]
            if len(set(keys)) != len(keys) or not roles.keys() >= set(keys):
                raise LPAError("Unknown or duplicate applicant owner")
            for key in keys:
                if kind == "SERVICE":
                    link("ROLE_IsAssociatedWith_SERVICE", roles[key], label)
                else:
                    link(kind + "_IsAssociatedWith_ROLE", label, roles[key])
    data["__relationships"] = links
    return labels


def verify_graph(root, labels, links):
    attr = "{" + NS["xlink"] + "}"
    seen = set()
    for node in root.iter():
        label = node.get(attr + "label")
        if label not in labels:
            continue
        tag, owner = labels[label]
        if label in seen or node.tag != "{" + NS["mismo"] + "}" + tag:
            raise LPAError("Template duplicated or misplaced an application record")
        seen.add(label)
        if tag == "ROLE" and node.findtext("mismo:ROLE_DETAIL/mismo:PartyRoleType", namespaces=NS) != "Borrower":
            raise LPAError("Application borrower must have the Borrower role")
        if owner and node.xpath("ancestor::mismo:ROLE/@xlink:label", namespaces=NS) != [owner]:
            raise LPAError("Template placed a record under the wrong applicant")
    if seen != labels.keys():
        raise LPAError("Template omitted an application record")
    fields = ("arcrole", "from", "to")
    emitted = Counter(tuple(node.get(attr + k) for k in fields)
                      for node in root.xpath(".//mismo:RELATIONSHIP", namespaces=NS))
    for link in links:
        if emitted[tuple(link[k] for k in fields)] != 1:
            raise LPAError("Template omitted or duplicated an application relationship")
