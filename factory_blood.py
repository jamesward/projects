"""The managed Blood repos as one graph: which use which, in what order to update them, and the `blood-projects/`
directory a session starts in to work across all of them.

Used by factory-sync.py: `--blood` writes the directory, and every full run checks the daily schedule against the
graph. Edges come from the `.Git` dependencies in each repo's tracked `package.blood` and `workspace.blood` files
(members included), plus EXTRA_DEPS.
"""
import json
import re
import subprocess
from pathlib import Path

# Repos that use another managed Blood repo outside their manifests: {repo: {dependency: where}}.
EXTRA_DEPS = {"jamesward/hey3d": {"jamesward/blood-in-blood": "engine/build.sh clones it"},
              "jamesward/partykidsonly": {"jamesward/blood-in-blood": "engine/build.sh clones it"}}

GIT_URL = re.compile(r'\.Git\s*\{[^}]*?url\s*:\s*"https://github\.com/([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+?)(?:\.git)?/?"')
COMMENT = re.compile(r"(?:^|(?<=\s))//.*$", re.M)
DIR_NAME = "blood-projects"


def manifests(d):
    """The tracked package.blood and workspace.blood files of a checkout, as {relative path: text}."""
    out = subprocess.run(["git", "ls-files", "-z", "--", "package.blood", "workspace.blood", "**/package.blood",
                          "**/workspace.blood"], cwd=d, capture_output=True, text=True, check=True).stdout
    return {p: (Path(d) / p).read_text() for p in sorted(set(filter(None, out.split("\0"))))}


def git_deps(repo, d):
    """{repo: where} for every GitHub repo that `repo`'s checkout at d names in a `.Git` dependency, plus EXTRA_DEPS.
    Names are lowercased; graph() keeps the managed Blood repos among them."""
    found = {}
    for path, text in manifests(d).items():
        code = COMMENT.sub("", text)  # not line.split("//"): every URL has one
        for m in GIT_URL.finditer(code):
            found.setdefault(m.group(1).lower(), path)
    for dep, where in EXTRA_DEPS.get(repo, {}).items():
        found.setdefault(dep.lower(), where)
    return found


def graph(raw):
    """{repo: {dependency: where}} over the repos in raw ({repo: git_deps(...)}), without self-references."""
    names = {r.lower(): r for r in raw}
    return {r: {names[dep]: where for dep, where in ds.items() if dep in names and names[dep] != r}
            for r, ds in raw.items()}


def waves(graph):
    """Lists of repos, each depending only on earlier lists. Raises ValueError naming the repos in a cycle."""
    left, done, out = {r: set(ds) & set(graph) for r, ds in graph.items()}, set(), []
    while left:
        ready = sorted(r for r, ds in left.items() if ds <= done)
        if not ready:
            raise ValueError("Blood repos depend on each other in a cycle: " + ", ".join(sorted(left)))
        out.append(ready)
        done.update(ready)
        for r in ready:
            del left[r]
    return out


def schedule(factory_md):
    """{repo: "HH:MM"} from FACTORY.md's daily table."""
    start = factory_md.index("### Managed repos (updated daily)")
    end = factory_md.index("\n### ", start + 1)
    return dict(re.findall(r"^\| `([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)` \| (\d\d:\d\d) \|", factory_md[start:end], re.M))


def order_problems(graph, daily):
    """Lines naming each Blood repo whose routine runs before, or less often than, a repo it uses."""
    out = []
    for repo, ds in sorted(graph.items()):
        for dep in sorted(ds):
            if repo in daily and dep not in daily:
                out.append(f"- `{repo}` runs daily but uses `{dep}`, which isn't in the daily table")
            elif repo in daily and daily[dep] >= daily[repo]:
                out.append(f"- `{repo}` ({daily[repo]}) uses `{dep}` ({daily[dep]}), which runs at the same time or later")
    return out


def _mcp(skills_url, blood_skill_url):
    return {"mcpServers": {"skills": {"type": "http", "url": skills_url},
                           "blood-skill": {"type": "http", "url": blood_skill_url}}}


def write_dir(root, graph, pins, where, latest, skills_url, blood_skill_url, today):
    """Write `blood-projects/` under root (the factory checkout). graph: graph()'s result; pins: {repo: pin or None};
    where: {repo: local checkout Path or None}. Returns the paths written."""
    d = Path(root) / DIR_NAME
    mcp = json.dumps(_mcp(skills_url, blood_skill_url), indent=2) + "\n"
    files = {
        ".mcp.json": mcp,
        ".kiro/settings/mcp.json": mcp,
        ".claude/settings.json": json.dumps({"enabledMcpjsonServers": ["skills", "blood-skill"]}, indent=2) + "\n",
        "AGENTS.md": agents_md(graph, pins, where, latest, today),
    }
    written = []
    for rel, text in files.items():
        p = d / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
        written.append(p)
    return written


def _home(p):
    home = Path.home()
    return f"~/{p.relative_to(home)}" if p.is_relative_to(home) else str(p)


def agents_md(graph, pins, where, latest, today):
    rows = []
    for n, wave in enumerate(waves({r: set(ds) for r, ds in graph.items()}), 1):
        for repo in wave:
            local = where.get(repo)
            checkout = f"`{_home(local)}`" if local else f"not cloned (`gh repo clone {repo}`)"
            uses = ", ".join(f"`{dep.split('/')[1]}`" for dep in sorted(graph[repo])) or "none"
            rows.append(f"| {n} | `{repo}` | {checkout} | `{pins.get(repo) or 'none'}` | {uses} |")
    extra = [f"- `{repo}` uses `{dep}`: {why}." for repo, ds in sorted(EXTRA_DEPS.items()) for dep, why in ds.items()
             if repo in graph]
    return f"""# All Blood projects

Generated by `../factory-sync.py --blood` on {today}, from the default branches of the managed Blood repos. Don't edit
it: run that command again before starting a session here, so the repos, pins and `blood-skill` version are current.

A session started here works across James Ward's Blood projects, each in its own checkout. This directory isn't a
Blood workspace: each repo pins its own toolchain and builds on its own, from its own directory.

## Skills

Follow the `zen-of-projects` Skill: "Blood Projects", and "Updating Blood across projects" to move the repos to a new
release. For the Blood language, follow the `blood` Skill; for design and testing strategy, follow `zen-of-james`.
In each repo, its own `AGENTS.md` and the Skills it names apply ("Working in another project"). The Skills come from
the `skills` and `blood-skill` MCP servers; read the relevant ones before working.

## MCP

`skills` and `blood-skill`, in `.mcp.json` and `.kiro/settings/mcp.json`. `blood-skill` serves the `blood` Skill of the
newest release, v{latest}. For work in a repo that pins an older version, use that version's Skill from
`~/.blood/toolchains/v<pin>/share/skill/`.

## Repos

Each wave uses only repos in the waves before it. "Uses" lists the managed Blood repos each one depends on.

| Wave | Repo | Checkout | Pin | Uses |
|---|---|---|---|---|
{chr(10).join(rows)}
""" + (f"""
Dependencies that aren't in a manifest:

{chr(10).join(extra)}
""" if extra else "")
