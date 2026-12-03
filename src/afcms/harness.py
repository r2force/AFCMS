from dataclasses import dataclass
from importlib.resources import files

from .build import build
from .scheduling import parse_as_of
from .diagnostics import ProjectError
from .files import dump_json, files_under, project_path, read_text
from .indexing import Project


@dataclass(frozen=True)
class Task:
    skill: str
    description: str
    commands: tuple[str, ...]
    target: str | None = None


TASKS = {
    "overview": Task(
        "cms-overview", "Изучить структуру сайта", ("list pages", "schema site")
    ),
    "content": Task(
        "content-authoring",
        "Подготовить материал",
        ("list pages", "schema front_matter"),
        "page",
    ),
    "content-modeling": Task(
        "content-modeling",
        "Спроектировать данные, коллекции и навигацию",
        (
            "schema front_matter",
            "schema collection",
            "schema navigation",
            "list collections",
            "inspect navigation",
        ),
        "page",
    ),
    "page-design": Task(
        "page-design",
        "Спроектировать страницу",
        ("list layouts", "list components"),
        "page",
    ),
    "component": Task(
        "component-development",
        "Разработать компонент",
        ("list components", "schema component"),
        "component",
    ),
    "design-system": Task(
        "design-system", "Изучить оформление", ("list layouts", "list assets")
    ),
    "seo": Task("seo", "Проверить SEO", ("check", "schema site")),
    "images": Task(
        "image-optimization", "Проверить изображения", ("list assets", "check")
    ),
    "quality": Task(
        "quality-assurance",
        "Проверить сайт",
        ("validate", "check", "build", "check --online"),
    ),
    "publishing": Task(
        "publishing", "Проверить расписание и собрать сайт", ("scheduling", "build")
    ),
}
MAX_CONTEXT_BYTES = 12000


def list_tasks() -> list[dict]:
    return [
        {
            "name": name,
            "description": task.description,
            "target": task.target,
            "inline_target": name == "component",
        }
        for name, task in TASKS.items()
    ]


def parse_task(task: str, target: str | None) -> tuple[str, str | None]:
    name, separator, component = task.partition(":")
    if name not in TASKS or (separator and (name != "component" or not component)):
        raise ValueError(
            f"Неизвестная задача: {task}. Список: afcms context --list-tasks"
        )
    if target is not None and (not target or TASKS[name].target is None):
        raise ValueError(f"Задача {name} не принимает указанное значение --target")
    if separator and target is not None and component != target:
        raise ValueError("Имя после component: расходится со значением --target")
    return name, component or target


def page_examples(project: Project, pages: list[dict]) -> list[dict]:
    by_section = {}
    content = project.root / project.config.paths.content
    for page in pages:
        path = project.pages[page["id"]].source_path.relative_to(content)
        section = path.parts[0] if len(path.parts) > 1 else ""
        by_section.setdefault(section, {}).setdefault(page["format"], page)
    sections = sorted(
        by_section, key=lambda key: (key not in {"pages", "articles"}, key)
    )
    examples = [next(iter(by_section[section].values())) for section in sections]
    chosen = {page["id"] for page in examples}
    examples.extend(
        page
        for section in sections
        for page in by_section[section].values()
        if page["id"] not in chosen
    )
    chosen.update(page["id"] for page in examples)
    examples.extend(page for page in pages if page["id"] not in chosen)
    return [{"id": page["id"], "source": page["source"]} for page in examples]


def context_pack(project: Project, task: str, target: str | None) -> dict:
    name, target = parse_task(task, target)
    definition = TASKS[name]
    skill = f".agents/skills/{definition.skill}/SKILL.md"
    result = {
        "version": 1,
        "task": task,
        "skill": skill,
        "commands": [f"afcms {command}" for command in definition.commands],
        "command_effects": {
            f"afcms {command}": {
                "writes": command == "build",
                "network": command == "check --online",
            }
            for command in definition.commands
        },
        "omitted": {},
    }
    skill_path = project_path(project.root, skill)
    rules_location = skill
    if skill_path.is_file():
        result["rules"] = read_text(skill_path)
    else:
        bundled_skill = files("afcms").joinpath(
            "presets", "common", "skills", definition.skill, "SKILL.md"
        )
        result["rules"] = bundled_skill.read_text(encoding="utf-8")
        rules_location = str(bundled_skill)
    listing = project.summary()
    paths = listing["paths"]
    relevant = {
        "content": ("content", "data"),
        "content-modeling": ("content", "data"),
        "component": ("components", "assets", "design"),
        "page-design": ("content", "design", "components", "assets"),
    }.get(name, tuple(paths))
    result["paths"] = {key: paths[key] for key in relevant}
    sections = {}
    if name in {"content", "page-design", "content-modeling"}:
        result["schema_command"] = "afcms schema front_matter --format json"
        sections["examples"] = (
            page_examples(
                project, sorted(listing["pages"], key=lambda p: p["format"] != ".md")
            ),
            5,
            "afcms list pages",
        )
    if name in {
        "content",
        "content-modeling",
        "component",
        "page-design",
        "design-system",
    }:
        design = project.root / project.config.paths.design
        reusable = [
            project.relative(path)
            for directory in ("partials", "macros")
            for path in files_under(design / directory)
            if path.name.endswith(".j2")
        ]
        sections["templates"] = (reusable, 10, project.config.paths.design)
        data_dir = project.root / project.config.paths.data
        sections["data_files"] = (
            [project.relative(path) for path in files_under(data_dir)],
            10,
            project.config.paths.data,
        )
    if name in {"seo", "images", "publishing"}:
        result["base_url"] = project.config.site.base_url
        try:
            notices = build(project.root, parse_as_of(None), write=False).diagnostics
        except ProjectError as error:
            notices = error.diagnostics
        sections["diagnostics"] = (
            [{"code": n.code, "file": n.file, "message": n.message} for n in notices],
            5,
            "afcms report --format json",
        )
    if name == "content-modeling":
        sections["collections"] = (
            project.collection_items(),
            5,
            "afcms list collections",
        )
        if project.navigation_source is not None:
            result["navigation_source"] = project.relative(project.navigation_source)
    if name in {"component", "page-design"}:
        sections["layouts"] = (listing["layouts"], 8, "afcms list layouts")
        sections["components"] = (listing["components"], 8, "afcms list components")
    if target is not None:
        if definition.target == "page":
            result["target"] = next(
                (page for page in listing["pages"] if page["id"] == target), None
            )
            if result["target"] is None:
                raise ProjectError("E803", f"Страница {target} не найдена")
        else:
            result["target"] = project.inspect("component", target)

    omitted = result["omitted"]
    for field, (items, limit, command) in sections.items():
        result[field] = items[:limit]
        if len(items) > limit:
            omitted[field] = {"count": len(items) - limit, "retrieve": command}
    while len(dump_json({"ok": True, **result}).encode("utf-8")) > MAX_CONTEXT_BYTES:
        for field, (items, _, command) in reversed(list(sections.items())):
            if result[field]:
                result[field].pop()
                omitted[field] = {
                    "count": len(items) - len(result[field]),
                    "retrieve": command,
                }
                break
        else:
            if "rules" in result:
                del result["rules"]
                omitted["rules"] = {"retrieve": rules_location}
            elif "target" in result:
                del result["target"]
                omitted["target"] = {
                    "retrieve": f"afcms inspect {definition.target} {target}"
                }
            else:
                result["paths"] = {}
                omitted["paths"] = {"retrieve": "site.yml"}
    return result


def budgets(project: Project, summary: dict) -> list[str]:
    notices = []
    root_instructions = project_path(project.root, "AGENTS.md")
    skills = project_path(project.root, ".agents/skills")
    files = ([root_instructions] if root_instructions.is_file() else []) + [
        path for path in files_under(skills) if path.name == "SKILL.md"
    ]
    for path in files:
        limit = 4800 if path == root_instructions else 8000
        if path.stat().st_size > limit:
            notices.append(f"{project.relative(path)} превышает бюджет {limit} байт")
    if len(dump_json(summary).encode("utf-8")) > 256000:
        notices.append("Индекс превышает бюджет 256000 байт")
    return notices
