from .diagnostics import ProjectError
from .files import dump_json, files_under, project_path, read_text
from .indexing import Project

TASKS = {
    "overview": "cms-overview",
    "content": "content-authoring",
    "content-modeling": "content-modeling",
    "page-design": "page-design",
    "component": "component-development",
    "design-system": "design-system",
    "seo": "seo",
    "images": "image-optimization",
    "quality": "quality-assurance",
    "publishing": "publishing",
}
MAX_CONTEXT_BYTES = 12000


def context_pack(project: Project, task: str, target: str | None) -> dict:
    name, _, component = task.partition(":")
    if name not in TASKS or (component and name != "component"):
        raise ProjectError(
            "E804", f"Неизвестная задача: {task}", hint=f"Задачи: {', '.join(TASKS)}"
        )
    skill = f".agents/skills/{TASKS[name]}/SKILL.md"
    result = {
        "version": 1,
        "task": task,
        "skill": skill,
        "commands": ["afcms check", "afcms build"],
    }
    skill_path = project_path(project.root, skill)
    if skill_path.is_file():
        result["rules"] = read_text(skill_path)
    listing = project.summary()
    paths = listing["paths"]
    relevant = {
        "content": ("content", "data"),
        "component": ("components", "assets", "design"),
        "page-design": ("content", "design", "components", "assets"),
    }.get(name, tuple(paths))
    result["paths"] = {key: paths[key] for key in relevant}
    if name in {"content", "page-design", "content-modeling"}:
        result["schema_command"] = "afcms schema front_matter --format json"
        result["examples"] = [
            {"id": page["id"], "source": page["source"]}
            for page in listing["pages"][:5]
        ]
        if target:
            result["target"] = next(
                (page for page in listing["pages"] if page["id"] == target), None
            )
            if result["target"] is None:
                raise ProjectError("E803", f"Страница {target} не найдена")
    if name in {"component", "page-design"}:
        result["layouts"] = listing["layouts"][:8]
        result["components"] = listing["components"][:8]
    if name == "component" and (component or target):
        result["target"] = project.inspect("component", component or target)
    size = len(dump_json(result).encode("utf-8"))
    if size > MAX_CONTEXT_BYTES:
        result["budget_warning"] = (
            f"Контекст занимает {size} байт при бюджете {MAX_CONTEXT_BYTES}"
        )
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
