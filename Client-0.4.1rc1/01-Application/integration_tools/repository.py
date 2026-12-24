"""Read-only repository inventory and hash-checked, reviewable application changes."""
import ast
import difflib
import hashlib
import os
import re
from pathlib import Path, PurePosixPath
from .common import LPAError, digest, file_hash, read_json, write_bytes

SKIP = {'.git','.venv','venv','node_modules','__pycache__','dist','build','target','bin','obj','.idea','.lpa-state'}
SUFFIXES = {'.py','.java','.cs','.json','.toml','.md','.txt','.xml','.yaml','.yml','.js','.ts','.tsx','.jsx','.csproj'}
LANGUAGES = {".py": "python", ".java": "java", ".cs": "csharp", ".csproj": "csharp",
             ".js": "javascript", ".jsx": "javascript", ".mjs": "javascript", ".cjs": "javascript",
             ".ts": "typescript", ".tsx": "typescript", ".mts": "typescript", ".cts": "typescript",
             ".go": "go", ".rb": "ruby", ".kt": "kotlin", ".php": "php", ".rs": "rust",
             ".swift": "swift", ".scala": "scala", ".cpp": "cpp", ".c": "c"}
SUFFIXES.update(LANGUAGES)
MAX_FILE = 1024*1024
BUILD_FILES = {"pom.xml","build.gradle","settings.gradle","build.gradle.kts","settings.gradle.kts",
               "Directory.Build.props","Directory.Build.targets","Directory.Packages.props","global.json",
               "pyproject.toml","requirements.txt","package.json","tsconfig.json"}


def source_record(row):
    return bool(row.get("language") or row["path"].endswith(".sql") or PurePosixPath(row["path"]).name in BUILD_FILES)


TOOLKIT_MARKERS = {"lpa-project.json", "REPOSITORY_MANIFEST.json", "AGENT-START-HERE.md"}


def validate_client_repository(root):
    root = Path(root).resolve()
    if not root.is_dir():
        raise LPAError("Repository directory does not exist")
    if all((root/name).is_file() for name in TOOLKIT_MARKERS) and (root/"integration_tools").is_dir():
        raise LPAError("Client repository must not be the LPA toolkit directory")
    return root


def safe_path(root, name):
    p=PurePosixPath(name)
    if (not name or p.is_absolute() or '..' in p.parts or '\\' in name or ':' in name or
            any(part in SKIP for part in p.parts) or p.name.startswith('.env') or p.suffix not in SUFFIXES):
        raise LPAError('Unsupported or unsafe repository path')
    root=Path(root).resolve(); target=root
    for part in p.parts:
        target=target/part
        if target.is_symlink(): raise LPAError('Repository paths must not traverse symlinks')
    if not target.resolve().is_relative_to(root): raise LPAError('Repository path escapes root')
    return target


def inspect_repository(root):
    root=validate_client_repository(root)
    from .workflow_discovery import find_sites, python_sites
    from .managed_source import index_source, link_sources
    from .source_index import python_index, node_index, sql_index, link_modules
    records=[]; languages=set(); truncated=False
    unreadable = []
    for directory,dirs,files in os.walk(root,followlinks=False):
        dirs[:]=sorted(d for d in dirs if d not in SKIP and not d.startswith('.') and not (Path(directory)/d).is_symlink())
        for name in sorted(files):
            path=Path(directory)/name
            if path.is_symlink() or (name not in BUILD_FILES and path.suffix not in SUFFIXES | {'.sql'}) or name.startswith('.') or not path.is_file():
                continue
            if path.stat().st_size > MAX_FILE:
                if name in BUILD_FILES or path.suffix in LANGUAGES or path.suffix == '.sql':
                    unreadable.append(path.relative_to(root).as_posix())
                continue
            if len(records)>=20000:truncated=True;break
            row={'path':path.relative_to(root).as_posix(),'sha256':file_hash(path),'bytes':path.stat().st_size}
            if path.suffix in LANGUAGES:
                row['language'] = LANGUAGES[path.suffix]
                languages.add(row['language'])
            if path.suffix=='.py':
                try:
                    text = path.read_text(encoding="utf-8")
                    tree = ast.parse(text)
                    row["symbols"] = python_index(tree)
                    row["workflow_sites"] = find_sites(row["path"], text, tree)
                    lines = text.splitlines()
                    row["assembly_sites"] = [
                        dict(path=row["path"], function=fn, line=number, application=name, inputs=params,
                             replace_line=lines[number-1].strip(), language="python", producer="local assignment",
                             **{"await": awaited})
                        for fn, number, name, _, params, awaited in python_sites(tree, assembly=True)
                        if lines[number-1].strip() == "return " + name]
                    row['functions']=[{'name':n.name,'line':n.lineno,'arguments':[a.arg for a in n.args.args]} for n in tree.body if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef))]
                    row['classes']=[n.name for n in tree.body if isinstance(n,ast.ClassDef)]
                except (SyntaxError, UnicodeError, RecursionError):
                    row['parse_status'] = 'unavailable'
                    unreadable.append(row["path"])
            elif path.suffix in {".js", ".mjs", ".ts", ".mts", ".cjs", ".cts"} and not name.endswith(".d.ts"):
                try:
                    text = path.read_text(encoding="utf-8")
                    row["symbols"] = node_index(text)
                    row["workflow_sites"] = find_sites(row["path"], text)
                except UnicodeError:
                    unreadable.append(row["path"])
            elif path.suffix in (".java", ".cs"):
                row["workflow_sites"] = []
                try:
                    row["symbols"] = index_source(path.read_bytes(), row["language"])
                except (ImportError, ValueError, UnicodeError) as error:
                    row["parse_status"] = "install managed extra" if isinstance(error, ImportError) else "unsupported syntax"
                    unreadable.append(row["path"])
            elif path.suffix == ".csproj":
                from .dependency_graph import project_links
                from lxml.etree import XMLSyntaxError
                try:
                    row["symbols"] = {"projects":project_links(row["path"],path.read_bytes())}
                except XMLSyntaxError:
                    unreadable.append(row["path"])
            elif path.suffix == ".sql":
                try:
                    row["symbols"] = sql_index(path.read_text(encoding="utf-8"))
                except UnicodeError:
                    unreadable.append(row["path"])
            records.append(row)
        if truncated:break
    from .orm_details import apply_fluent
    apply_fluent(records)
    link_modules([r for r in records if r.get("language") not in ("csharp", "java")], root)
    link_sources([r for r in records if r.get("language") in ("csharp", "java") and "models" in r.get("symbols",{})])
    return {'repository_report_format':2,'languages':sorted(languages),
            'application_language': next(iter(languages)) if len(languages) == 1 and not truncated else None,
            'files':records,'truncated':truncated, 'unreadable_sources': unreadable,
            'execution_performed':False,'semantics':'Identifiers and file structure only; assistant must review application meaning.',
            'test_command_candidates':['python -m unittest discover -s tests -v'] if any(r['path'].startswith('tests/') and r['path'].endswith('.py') for r in records) else []}


def application_language(root, workflow_file=None):
    root = validate_client_repository(root)
    if workflow_file:
        path = safe_path(root, workflow_file)
        if (not path.is_file() or path.suffix not in LANGUAGES or path.suffix == ".csproj"
                or path.stat().st_size > MAX_FILE or path.name.endswith(".d.ts")):
            raise LPAError("Select an existing application workflow source file")
        return LANGUAGES[path.suffix]
    language = inspect_repository(root)["application_language"]
    if not language:
        raise LPAError("Unclear application language. Select the existing --workflow-file")
    return language


def workflow_change(root, workflow_file, replace_line, application, submit, *, site=None):
    """Bind one reviewed return statement to the client's existing adapter."""
    language = application_language(root, workflow_file)
    if language not in {"python", "java", "csharp", "javascript", "typescript"}:
        raise LPAError("Use a reviewed native change with repo-plan for this language")
    for value in (application, submit):
        if not re.fullmatch(r"[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*", value) or value in ("None", "null", "true", "false", "undefined"):
            raise LPAError("Use a named application object and adapter method")
    if not replace_line.strip().startswith("return "):
        raise LPAError("Specify the existing workflow return line")
    path = safe_path(root, workflow_file)
    lines = path.read_bytes().decode("utf-8").splitlines(keepends=True)
    matches = [i for i, line in enumerate(lines) if line.strip() == replace_line.strip()]
    if site:
        matches = [i for i in matches if i + 1 == site["line"]]
    if len(matches) != 1:
        raise LPAError("Expected exactly one matching workflow return line")
    index = matches[0]
    end = "" if language == "python" else ";"
    prefix = "await " if site and site.get("await") else ""
    lines[index] = lines[index].replace(replace_line.strip(), f"return {prefix}{submit}({application}){end}")
    content = "".join(lines)
    if language in ("java", "csharp") and site:
        from .managed_source import parse
        if parse(language, content.encode()).has_error:
            raise LPAError("Edited workflow does not parse")
    if language == "python":
        try:
            ast.parse(content)
        except SyntaxError:
            raise LPAError("Changed Python workflow does not parse") from None
    return {"path": workflow_file, "content": content}


def plan_changes(root, changes, workflow_file=None):
    root=validate_client_repository(root)
    if not root.is_dir() or not isinstance(changes,list) or not changes:
        raise LPAError('An existing repository and nonempty changes list are required')
    if len(changes)>100:raise LPAError('Limit a change plan to 100 files')
    language = application_language(root, workflow_file) if workflow_file or any(
        isinstance(c, dict) and isinstance(c.get("path"), str) and
        PurePosixPath(c["path"]).suffix in LANGUAGES for c in changes) else None
    entries=[];seen=set();diff=[]
    for change in changes:
        if not isinstance(change,dict) or set(change)!={'path','content'}:raise LPAError('Each change needs path and UTF-8 content')
        path=safe_path(root,change['path']); name=path.relative_to(root).as_posix()
        if path.suffix in LANGUAGES and LANGUAGES[path.suffix] != language:
            raise LPAError("Code changes must use the application workflow language")
        if name in seen:raise LPAError('Duplicate destination in change plan')
        seen.add(name)
        new=change['content']
        if not isinstance(new,str) or len(new.encode())>MAX_FILE:raise LPAError('Change content must be UTF-8 text up to 1 MiB')
        if path.exists() and (not path.is_file() or path.stat().st_size>MAX_FILE):raise LPAError('Destination is not a supported text file')
        before=path.read_bytes() if path.exists() else None
        if before==new.encode():continue
        old=before.decode('utf-8') if before is not None else None
        entries.append({'path':name,'before_sha256':hashlib.sha256(before).hexdigest() if before is not None else None,
                        'before':old,'after':new,'after_sha256':hashlib.sha256(new.encode()).hexdigest(),
                        'mode':path.stat().st_mode & 0o777 if path.exists() else 0o600})
        diff.extend(difflib.unified_diff((old or '').splitlines(True),new.splitlines(True),fromfile='a/'+name,tofile='b/'+name))
    if not entries:raise LPAError('Change plan contains no changes')
    result={'change_plan_format':1,'repository_id':digest(str(root)),'files':entries,'diff':''.join(diff)}
    result['language'] = language
    result['workflow_file'] = workflow_file
    result['plan_id']=digest(result)
    return result


def _check_code_review(plan, profile):
    approved = profile["mapping_review"].get("approved_plan_id")
    if (not approved or approved != plan.get("plan_id") or approved != profile["onboarding"].get("plan_id")
            or profile["mapping_review"].get("code_decision") != "APPROVED"
            or profile["mapping_review"].get("sample_validation") != "local_checks_passed"):
        raise LPAError("The client must approve this exact code plan on the Workflow change sheet")
    session = Path(profile["mapping_review"]["workbook_path"]).parent
    state = read_json(session / "review-state.json")
    eligible = state.get("build_required") if profile["onboarding"].get("build_verifier") else state.get("can_apply")
    if (eligible is not True or state.get("approval_id") != profile["mapping_review"]["approval_id"]
            or file_hash(session / "workflow.diff") != profile["onboarding"]["diff_sha256"]
            or read_json(session / "plan.json") != plan):
        raise LPAError("Review status, plan or diff changed. Repeat the review before applying.")
    if profile["mapping_review"].get("validated_samples", 1) != profile["onboarding"].get("sample_count", 1):
        raise LPAError("Every reviewed sample must pass validation")
    return session


def apply_changes(root, plan, profile=None, *, keys=None, output=None, verifier=None):
    from .change_control import authorization, event, publish
    from .onboarding import check_repository_approval
    if not profile:
        raise LPAError("Applying changes requires a client-approved onboarding profile")
    check_repository_approval(profile, root, plan.get("workflow_file"))
    session = _check_code_review(plan, profile)
    signer = authorization(profile, keys)
    target = Path(output) if output else session/"receipt.json"
    if (target.resolve().is_relative_to(Path(root).resolve()) or (session/"rollback.json").exists()
            or target.resolve() == (session/"rollback.json").resolve()):
        raise LPAError("Use a fresh external review session for this application")
    if target.exists() or target.is_symlink():
        raise LPAError("A change receipt already exists. Use a fresh review.")
    if verifier != profile["onboarding"].get("build_verifier"):
        raise LPAError("Build verifier changed. Start a new review")
    build = None
    if verifier:
        from .trial import manifest, require_generated_checks, verify_results
        trial = manifest(profile, plan, inspect_repository(root))
        require_generated_checks(trial)
        build = verify_results(session, trial, verifier)
    receipt = event(profile, plan, signer, build=build)
    _apply_plan(root, plan, commit=lambda:publish(target, receipt))
    return receipt


def rollback_changes(root, session, confirm=None, *, keys=None, receipt_path=None):
    from .approval import require_approval
    from .change_control import authorization, event, publish, verify_receipt
    root = validate_client_repository(root)
    session = Path(session).resolve()
    if session.is_relative_to(root) or (session/"rollback.json").exists():
        raise LPAError("Use the original external review directory with no prior rollback")
    plan, profile = read_json(session/"plan.json"), read_json(session/"approved.json")
    require_approval(profile, client=True)
    if _check_code_review(plan, profile).resolve() != session:
        raise LPAError("Wrong review directory")
    signer = authorization(profile, keys)
    previous = verify_receipt(receipt_path or session/"receipt.json", profile, plan, signer)
    receipt = event(profile, plan, signer, previous)
    if confirm is None:
        _apply_plan(root, plan, reverse=True, preview=True)
        return {"status":"preview", "confirm_plan_id":plan["plan_id"], "restore":[
            e["path"] for e in plan["files"] if e["before"] is not None],
            "remove":[e["path"] for e in plan["files"] if e["before"] is None]}
    if confirm != plan["plan_id"]:
        raise LPAError("Confirm the exact original plan ID to roll back")
    _apply_plan(root, plan, reverse=True, commit=lambda:publish(session/"rollback.json",receipt))
    return receipt


def _apply_plan(root, plan, *, reverse=False, preview=False, commit=None):
    root=validate_client_repository(root)
    if (not isinstance(plan,dict) or plan.get('change_plan_format')!=1 or
            digest({k:v for k,v in plan.items() if k!='plan_id'})!=plan.get('plan_id') or
            plan.get('repository_id')!=digest(str(root))):
        raise LPAError('Change plan identity or target repository differs')
    entries=plan['files']
    if not isinstance(entries,list) or not entries or len(entries)>100:
        raise LPAError('Unsupported change plan file list')
    if len({e['path'] for e in entries})!=len(entries):
        raise LPAError('Duplicate destination in change plan')
    if any(PurePosixPath(e["path"]).suffix in LANGUAGES for e in entries):
        language = application_language(root, plan.get("workflow_file"))
        if language != plan.get("language") or any(
                LANGUAGES.get(PurePosixPath(e["path"]).suffix, language) != language for e in entries):
            raise LPAError("Workflow language changed since planning")
    old, new = ("after","before") if reverse else ("before","after")

    def matches(entry, side):
        target = safe_path(root, entry["path"])
        expected = entry[side+"_sha256"]
        return (not target.exists() if expected is None else
                target.is_file() and file_hash(target)==expected and
                (os.name=="nt" or (target.stat().st_mode & 0o777)==entry["mode"]))

    def install(entry, side):
        target = safe_path(root, entry["path"])
        if entry[side] is None:
            target.unlink()
        else:
            write_bytes(target,entry[side].encode())
            os.chmod(target,entry["mode"])

    for entry in entries:
        if type(entry["mode"]) is not int or not 0<=entry["mode"]<=0o777:
            raise LPAError("Planned file mode is invalid")
        for side in ("before","after"):
            value = entry[side]
            if value is None and side=="before":
                actual = None
            elif isinstance(value,str) and len(value.encode())<=MAX_FILE:
                actual = hashlib.sha256(value.encode()).hexdigest()
            else:
                raise LPAError("Planned content is invalid")
            if actual!=entry[side+"_sha256"]:
                raise LPAError("Planned file hash differs")
        if not matches(entry,old):
            raise LPAError("Repository changed since planning or application. Preserve edits and review again.")
    if preview:
        return
    lock=root/'.lpa-integration.lock'
    try:
        fd=os.open(lock,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
    except FileExistsError:
        raise LPAError('Another integration change is active. Inspect its lock before retrying') from None
    os.close(fd)
    applied=[]
    try:
        for entry in entries:
            if not matches(entry,old):
                raise LPAError("Repository changed during application")
            applied.append(entry)
            install(entry,new)
        if not all(matches(e,new) for e in entries):
            raise LPAError("Repository changed before writing receipt")
        if commit:
            commit()
    except Exception:
        recovery=[]
        for entry in reversed(applied):
            try:
                if matches(entry,old):
                    continue
                if matches(entry,new):
                    install(entry,old)
                else:
                    recovery.append(entry["path"])
            except (OSError, LPAError):
                recovery.append(entry["path"])
        if recovery:
            raise LPAError("Concurrent edits or IO failures prevented rollback. Recover from the saved plan") from None
        raise
    finally:
        lock.unlink()
    return {'status':'applied','plan_id':plan['plan_id'],'files':[e['path'] for e in entries],
            'tests_run':False,'originals_preserved_in_plan':True}
