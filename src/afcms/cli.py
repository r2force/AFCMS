import argparse
import sys
from importlib.metadata import version
from pathlib import Path

from .build import build
from .diagnostics import Diagnostic, ProjectError
from .files import dump_json
from .harness import budgets, context_pack
from .indexing import Project, contracts, write_index
from .preset import PRESETS, generate_site
from .preview import preview
from .scheduling import events, parse_as_of
from .templating import Renderer


class ArgumentError(Exception):
    pass


class Parser(argparse.ArgumentParser):
    def error(self, message):
        translations = {
            "the following arguments are required": "обязательные аргументы",
            "unrecognized arguments": "неизвестные аргументы",
            "invalid choice": "недопустимое значение",
            "expected one argument": "требуется значение",
        }
        for original, translated in translations.items():
            message = message.replace(original, translated)
        raise ArgumentError(message)


def parser() -> argparse.ArgumentParser:
    root = Parser(prog="afcms", description="AFCMS, статическая CMS")
    root.add_argument(
        "--version", action="version", version=f"afcms {version('afcms')}"
    )
    commands = root.add_subparsers(dest="command", required=True, metavar="КОМАНДА")
    descriptions = {
        "init-site": "Создать сайт",
        "build": "Собрать сайт",
        "check": "Проверить полную сборку",
        "validate": "Проверить исходные данные и контракты",
        "index": "Обновить индекс сайта",
        "list": "Перечислить сущности сайта",
        "inspect": "Показать контракт сущности",
        "search": "Найти материалы",
        "context": "Подготовить контекст для задачи",
        "schema": "Показать JSON Schema контракта",
        "preview": "Запустить локальный сервер",
        "report": "Показать отчёт о сборке",
        "scheduling": "Показать ближайшие публикации",
    }
    options = {}
    for name, help_text in descriptions.items():
        command = commands.add_parser(name, help=help_text, description=help_text)
        command.add_argument(
            "--root", type=Path, default=Path.cwd(), help="Корневой каталог сайта"
        )
        command.add_argument("--format", choices=("text", "json"), default="text")
        command.add_argument("--debug", action="store_true")
        options[name] = command
    for name in ("build", "check", "report", "scheduling"):
        options[name].add_argument(
            "--as-of", help="Дата и время ISO 8601 с часовым поясом"
        )
    options["check"].add_argument("--online", action="store_true")
    init = options["init-site"]
    init.add_argument("--preset", choices=PRESETS, default="editorial")
    init.add_argument("--name", default="Пример сайта")
    init.add_argument("--base-url", default="https://example.org")
    init.add_argument("--language", default="ru")
    init.add_argument("--timezone", default="Europe/Moscow")
    init.add_argument("--dry-run", action="store_true")
    options["list"].add_argument(
        "kind", choices=("pages", "components", "assets", "layouts")
    )
    options["inspect"].add_argument(
        "kind", choices=("page", "component", "asset", "layout")
    )
    options["inspect"].add_argument("name")
    options["search"].add_argument("query")
    options["search"].add_argument("--limit", type=int, default=20)
    options["context"].add_argument("--task", required=True)
    options["context"].add_argument("--target")
    options["schema"].add_argument(
        "name", choices=("site", "front_matter", "component")
    )
    options["preview"].add_argument("--host", default="127.0.0.1")
    options["preview"].add_argument("--port", type=int, default=8000)
    options["scheduling"].add_argument("--limit", type=int, default=20)
    return root


def dispatch(args) -> dict | None:
    root, command = args.root.resolve(), args.command
    if command == "schema":
        return {"schema": contracts()[args.name]}
    if command == "init-site":
        site = {
            key: getattr(args, key)
            for key in ("name", "base_url", "language", "timezone")
        }
        return generate_site(root, args.preset, site, dry_run=args.dry_run)
    if command == "preview":
        preview(root, args.host, args.port, json_output=args.format == "json")
        return None
    if command in {"build", "check", "report"}:
        result = build(
            root,
            parse_as_of(args.as_of),
            write=command == "build",
            online=getattr(args, "online", False),
        )
        return result.model_dump(mode="json")
    project = Project.load(root)
    if command == "validate":
        Renderer(root, project.config).validate_sources(project.pages)
        return {
            "pages": len(project.pages),
            "components": len(project.components.items),
        }
    if command == "list":
        return {"items": project.summary()[args.kind]}
    if command == "inspect":
        return {"item": project.inspect(args.kind, args.name)}
    if command == "search":
        if not args.query.strip() or args.limit < 1:
            raise ProjectError(
                "E805", "Для поиска нужны непустой запрос и положительный --limit"
            )
        return {"items": project.search(args.query.strip(), args.limit)}
    if command == "scheduling":
        if args.limit < 1:
            raise ProjectError("E805", "--limit должен быть положительным")
        return {
            "enabled": project.config.publishing.scheduler_enabled,
            "events": events(project.pages, parse_as_of(args.as_of), args.limit),
        }
    if command == "context":
        return context_pack(project, args.task, args.target)
    summary = project.summary()
    notices = budgets(project, summary)
    return {"path": str(write_index(project, summary)), "warnings": notices}


def print_diagnostic(diagnostic: Diagnostic):
    where = diagnostic.file or ""
    if diagnostic.line:
        where += f":{diagnostic.line}"
    severity = "Ошибка" if diagnostic.severity == "error" else "Предупреждение"
    location = f" {where}" if where else ""
    print(
        f"{severity} {diagnostic.code}{location}: {diagnostic.message}", file=sys.stderr
    )
    if diagnostic.hint:
        print(diagnostic.hint, file=sys.stderr)


def print_text(args, result):
    command = args.command
    if command in {"build", "check", "report"}:
        verb = "Собрано" if command == "build" else "Проверено"
        print(
            f"{verb} страниц: {result['pages_built']}, файлов ресурсов: {result['assets_written']}."
        )
        if command == "build":
            print(f"Каталог сборки: {result['output_dir']}")
        for item in result["diagnostics"]:
            print_diagnostic(Diagnostic.model_validate(item))
    elif command == "init-site":
        verb = "Будут созданы" if result["dry_run"] else "Созданы"
        print(f"{verb} файлы пресета {result['preset']} в {result['root']}")
        print("\n".join(result["files"]))
    elif command == "validate":
        print(
            f"Проверено страниц: {result['pages']}, компонентов: {result['components']}."
        )
    elif command == "index":
        print(f"Индекс обновлён: {result['path']}")
        for warning in result["warnings"]:
            print(warning, file=sys.stderr)
    elif command in {"list", "search"}:
        for item in result["items"]:
            label = item.get("title") or item.get("id") or item.get("name")
            print(f"{label}\t{item['source']}")
    elif command == "context":
        print(result.get("rules", ""), end="\n")
        print(
            dump_json({key: value for key, value in result.items() if key != "rules"}),
            end="",
        )
    else:
        print(dump_json(result), end="")


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    try:
        args = parser().parse_args(argv)
    except ArgumentError as error:
        diagnostic = Diagnostic(
            code="E001", message=f"Некорректные аргументы ({error})"
        )
        json_output = "--format=json" in argv or any(
            pair == ["--format", "json"]
            for pair in (argv[i : i + 2] for i in range(len(argv)))
        )
        print_failure([diagnostic], json_output)
        return 2
    try:
        result = dispatch(args)
    except (ProjectError, OSError) as error:
        if args.debug:
            raise
        diagnostics = (
            error.diagnostics
            if isinstance(error, ProjectError)
            else [
                Diagnostic(
                    code="E101",
                    message=f"Ошибка файловой системы или сокета (errno {error.errno})",
                    file=error.filename,
                )
            ]
        )
        print_failure(diagnostics, args.format == "json")
        return 1
    if result is not None:
        if args.format == "json":
            print(dump_json({"ok": True, **result}), end="")
        else:
            print_text(args, result)
    return 0


def print_failure(diagnostics: list[Diagnostic], json_output: bool):
    if json_output:
        print(
            dump_json(
                {
                    "ok": False,
                    "diagnostics": [item.model_dump() for item in diagnostics],
                }
            ),
            end="",
        )
    else:
        for item in diagnostics:
            print_diagnostic(item)
