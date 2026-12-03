import argparse
import json
import platform
import ssl
import sys
from importlib.metadata import distribution, version
from pathlib import Path
from threading import TIMEOUT_MAX

from .build import build
from .diagnostics import Diagnostic, ProjectError
from .files import dump_json
from .harness import budgets, context_pack, list_tasks, parse_task
from .indexing import CONTRACT_MODELS, Project, write_index
from .online import TIMEOUT_SECONDS, ssl_settings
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


def parse_online_timeout(value: str) -> float:
    message = f"--online-timeout должен быть числом больше 0 и меньше {TIMEOUT_MAX}"
    try:
        timeout = float(value)
    except ValueError as error:
        raise ArgumentError(message) from error
    if not 0 < timeout < TIMEOUT_MAX:
        raise ArgumentError(message)
    return timeout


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
        "report": "Заново рассчитать отчёт о проверочной сборке в памяти",
        "scheduling": "Показать ближайшие публикации",
        "doctor": "Показать локальные сведения об установке AFCMS и SSL",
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
    options["check"].add_argument(
        "--online-timeout",
        type=parse_online_timeout,
        metavar="СЕКУНДЫ",
        help=f"Тайм-аут операции сокета для --online (по умолчанию {TIMEOUT_SECONDS} с)",
    )
    init = options["init-site"]
    init.add_argument("--preset", choices=PRESETS, default="editorial")
    init.add_argument("--name", default="Пример сайта")
    init.add_argument("--base-url", default="https://example.org")
    init.add_argument("--language", default="ru")
    init.add_argument("--timezone", default="Europe/Moscow")
    init.add_argument("--dry-run", action="store_true")
    wheel = init.add_mutually_exclusive_group()
    wheel.add_argument(
        "--wheel-url", help="HTTP(S) URL wheel для локальной установки и CI"
    )
    wheel.add_argument(
        "--wheel-path",
        type=Path,
        help="Локальный wheel, копируемый в репозиторий сайта",
    )
    init.add_argument(
        "--wheel-sha256", help="Обязательный SHA-256 для --wheel-url и --wheel-path"
    )
    options["list"].add_argument(
        "kind", choices=("pages", "components", "assets", "layouts", "collections")
    )
    options["inspect"].add_argument(
        "kind",
        choices=("page", "component", "asset", "layout", "collection", "navigation"),
    )
    options["inspect"].add_argument(
        "name", nargs="?", help="Имя сущности, кроме navigation"
    )
    options["inspect"].add_argument(
        "--as-of", help="Срез публикации для collection и navigation"
    )
    options["search"].add_argument("query")
    options["search"].add_argument("--limit", type=int, default=20)
    context = options["context"]
    task = context.add_mutually_exclusive_group(required=True)
    task.add_argument("--task", help="Имя задачи или component:ИМЯ")
    task.add_argument(
        "--list-tasks",
        action="store_true",
        help="Показать каталог задач и допустимые цели",
    )
    context.add_argument(
        "--target",
        help="ID страницы для content, content-modeling, page-design или имя компонента для component",
    )
    options["schema"].add_argument("name", choices=tuple(CONTRACT_MODELS))
    options["preview"].add_argument("--host", default="127.0.0.1")
    options["preview"].add_argument("--port", type=int, default=8000)
    options["scheduling"].add_argument("--limit", type=int, default=20)
    return root


def dispatch(args) -> dict | None:
    root, command = args.root.resolve(), args.command
    if command == "doctor":
        package = distribution("afcms")
        direct = json.loads(package.read_text("direct_url.json") or "{}")
        source = "distribution"
        if direct.get("dir_info", {}).get("editable"):
            source = "editable"
        elif "archive_info" in direct:
            source = "archive"
        elif "vcs_info" in direct:
            source = "vcs"
        project = next(
            (path for path in (root, *root.parents) if (path / "site.yml").is_file()),
            None,
        )
        return {
            "afcms_version": package.version,
            "version_source": source,
            "package_path": str(Path(__file__).resolve().parent),
            "python_version": platform.python_version(),
            "platform": {"system": platform.system(), "machine": platform.machine()},
            "project_root": str(project) if project else None,
            "ssl": {
                "library": ssl.OPENSSL_VERSION,
                **ssl_settings(ssl.create_default_context()),
            },
        }
    if command == "context":
        if args.list_tasks:
            if args.target is not None:
                raise ArgumentError("--list-tasks несовместим с --target")
            return {"tasks": list_tasks()}
        try:
            parse_task(args.task, args.target)
        except ValueError as error:
            raise ArgumentError(str(error)) from error
    if command == "schema":
        return {"schema": CONTRACT_MODELS[args.name].model_json_schema()}
    if command == "init-site":
        if (args.wheel_url is not None or args.wheel_path is not None) != (
            args.wheel_sha256 is not None
        ):
            raise ArgumentError(
                "Укажите --wheel-sha256 вместе с --wheel-url или --wheel-path"
            )
        site = {
            key: getattr(args, key)
            for key in ("name", "base_url", "language", "timezone")
        }
        return generate_site(
            root,
            args.preset,
            site,
            dry_run=args.dry_run,
            wheel_url=args.wheel_url,
            wheel_path=args.wheel_path,
            wheel_sha256=args.wheel_sha256,
        )
    if command == "preview":
        preview(root, args.host, args.port, json_output=args.format == "json")
        return None
    if command == "inspect":
        if (args.kind == "navigation") != (args.name is None):
            raise ArgumentError(
                "Для navigation имя не требуется, для остальных сущностей обязательно"
            )
        if args.as_of is not None and args.kind not in {"collection", "navigation"}:
            raise ArgumentError("--as-of поддерживают только collection и navigation")
    if command in {"build", "check", "report"}:
        online = getattr(args, "online", False)
        timeout = getattr(args, "online_timeout", None)
        if timeout is not None and not online:
            raise ArgumentError("--online-timeout требует --online")
        result = build(
            root,
            parse_as_of(args.as_of),
            write=command == "build",
            online=online,
            online_timeout=TIMEOUT_SECONDS if timeout is None else timeout,
            report=command == "report",
        )
        return result.model_dump(mode="json")
    project = Project.load(root)
    if command == "validate":
        Renderer(root, project.config).validate_sources(project.pages)
        return {
            "pages": len(project.pages),
            "components": len(project.components.items),
            "diagnostics": project.quality_diagnostics(),
        }
    if command == "list":
        if args.kind == "collections":
            return {
                "items": project.collection_items(),
                "diagnostics": project.quality_diagnostics(),
            }
        return {"items": project.summary()[args.kind]}
    if command == "inspect":
        if args.kind == "collection":
            item = project.inspect_collection(args.name, parse_as_of(args.as_of))
            return {"item": item, "diagnostics": project.quality_diagnostics()}
        if args.kind == "navigation":
            return {"item": project.inspect_navigation(parse_as_of(args.as_of))}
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
            f"{verb} страниц: {result['pages_built']}, файлов ресурсов: {result['assets_processed']}."
        )
        if command == "report":
            print(f"Проверено файлов изображений: {len(result['image_measurements'])}.")
        if command == "build":
            print(f"Каталог сборки: {result['output_dir']}")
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
        return
    for item in result.get("diagnostics", []):
        print_diagnostic(Diagnostic.model_validate(item))


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    try:
        args = parser().parse_args(argv)
        result = dispatch(args)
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
