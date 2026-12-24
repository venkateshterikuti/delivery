"""Generate an explicitly selected, review-only local capture change. Never execute it."""
import ast
from pathlib import Path, PurePosixPath
import re

from .common import LPAError, file_hash
from .repository import plan_changes, safe_path


PYTHON = '''
class LpaLocalCapture:
    """Observe the returned object in a client-controlled test scope only."""
    from contextvars import ContextVar
    _observer = ContextVar("local_observer", default=None)

    @classmethod
    def observe(cls, value):
        callback = cls._observer.get()
        if callback is not None:
            callback(value)
        return value

    @classmethod
    def during(cls, callback):
        from contextlib import contextmanager

        @contextmanager
        def scoped():
            token = cls._observer.set(callback)
            try:
                yield
            finally:
                cls._observer.reset(token)
        return scoped()


'''

JAVA = '''final class LpaLocalCapture {
    @FunctionalInterface interface Observer { void accept(Object value); }
    private static final ThreadLocal<Observer> local = new ThreadLocal<>();

    static void during(Observer observer, Runnable action) {
        Observer prior = local.get();
        local.set(observer);
        try { action.run(); }
        finally {
            if (prior == null) local.remove();
            else local.set(prior);
        }
    }

    static <T> T observe(T value) {
        Observer sink = local.get();
        if (sink != null) sink.accept(value);
        return value;
    }
}
'''

CSHARP = '''internal static class LpaLocalCapture
{
    internal delegate void Observer(object value);
    private static readonly System.Threading.AsyncLocal<Observer?> Local = new();

    internal static async System.Threading.Tasks.Task DuringAsync(
        Observer observer, System.Func<System.Threading.Tasks.Task> action)
    {
        var prior = Local.Value;
        Local.Value = observer;
        try { await action(); }
        finally { Local.Value = prior; }
    }

    internal static T Observe<T>(T value)
    {
        Local.Value?.Invoke(value!);
        return value;
    }
}
'''


def propose(args, selection, inventory):
    site = selection.get("assembly")
    if not (site and args.workflow_file and args.workflow_method) or args.plan:
        raise LPAError("Select one adapter-free assembly using its exact workflow file and method. Do not combine plans.")
    root = Path(args.repository).resolve()
    path = safe_path(root, site["path"])
    record = next(f for f in inventory["files"] if f["path"] == site["path"])
    source = path.read_bytes().decode("utf-8")
    if file_hash(path) != record["sha256"] or "LpaLocalCapture" in source:
        raise LPAError("Changed source or existing capture. Review the site again.")
    language, local = site["language"], site["application"]
    if not local.isidentifier() or local == "LpaLocalCapture":
        raise LPAError("Unsupported returned identifier")
    lines = source.splitlines(keepends=True)
    index = site["line"] - 1
    if lines[index].strip() != site["replace_line"]:
        raise LPAError("Return site changed")
    method = "Observe" if language == "csharp" else "observe"
    suffix = "" if language == "python" else ";"
    lines[index] = lines[index].replace(site["replace_line"], f"return LpaLocalCapture.{method}({local}){suffix}")
    additions = []
    if language == "python":
        # Keep future imports, decorators and module startup order intact.
        enclosing = next(n for n in ast.parse(source).body if n.lineno <= index+1 <= n.end_lineno)
        start = min([enclosing.lineno, *(d.lineno for d in enclosing.decorator_list)])
        lines.insert(start-1, PYTHON.replace("\n", "\r\n" if "\r\n" in source else "\n"))
        ast.parse("".join(lines))
    else:
        namespace = site["namespace"]
        if namespace and not re.fullmatch(r"[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*", namespace):
            raise LPAError("Unsupported namespace")
        other = PurePosixPath(site["path"]).with_name("LpaLocalCapture" + path.suffix).as_posix()
        if safe_path(root, other).exists() or any(
            r.get("symbols", {}).get("namespace") == namespace and
            any(m["name"] == "LpaLocalCapture" for m in r["symbols"].get("models", []))
            for r in inventory["files"]
        ):
            raise LPAError("Capture class already exists")
        if language == "java":
            body = (f"package {namespace};\n\n" if namespace else "") + JAVA
        else:
            body = "#nullable enable\n" + (f"namespace {namespace};\n\n" if namespace else "") + CSHARP
        additions.append(dict(path=other, content=body))
    plan = plan_changes(root, [dict(path=site["path"], content="".join(lines)), *additions], site["path"])
    if plan["files"][0]["before_sha256"] != record["sha256"] or any(
            f["before"] is not None for f in plan["files"][1:]):
        raise LPAError("Capture destinations changed")
    return plan


def verification_example(site):
    """Show a same-language test helper. The caller supplies its own workflow and input."""
    language = site["language"]
    if language == "python":
        wait = "await " if site["await"] else ""
        return ("async " if wait else "") + f'''def verify_capture(invoke):
    seen = []
    with LpaLocalCapture.during(seen.append):
        result = {wait}invoke()
    if len(seen) != 1 or seen[0] is not result:
        raise AssertionError("Expected the same returned object exactly once")
    return result
'''
    if language == "java":
        return '''static <T> T verifyCapture(java.util.function.Supplier<T> invoke) {
    var seen = new java.util.ArrayList<Object>();
    var result = new java.util.concurrent.atomic.AtomicReference<T>();
    LpaLocalCapture.during(seen::add, () -> result.set(invoke.get()));
    if (seen.size() != 1 || seen.get(0) != result.get()) throw new AssertionError();
    return result.get();
}
'''
    return '''static async System.Threading.Tasks.Task<T> VerifyCapture<T>(
    System.Func<System.Threading.Tasks.Task<T>> invoke) {
    var seen = new System.Collections.Generic.List<object>();
    T result = default!;
    await LpaLocalCapture.DuringAsync(seen.Add, async () => { result = await invoke(); });
    if (seen.Count != 1 || !object.Equals(seen[0], result))
        throw new System.InvalidOperationException("Capture mismatch");
    return result;
}
'''
