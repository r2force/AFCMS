from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from .config import load_config
from .diagnostics import ProjectError
from .files import dump_json, project_path


class PreviewHandler(SimpleHTTPRequestHandler):
    def translate_path(self, path):
        request = urlsplit(path).path
        prefix = self.server.prefix
        if prefix and request != prefix and not request.startswith(prefix + "/"):
            return str(Path(self.directory) / "__afcms_missing_prefix__")
        return super().translate_path(path.removeprefix(prefix))


def preview(root: Path, host: str, port: int, *, json_output: bool):
    config = load_config(root)
    output = project_path(root, config.paths.output)
    if not output.is_dir():
        raise ProjectError("E503", "Сначала соберите сайт командой afcms build", output)
    handler = partial(PreviewHandler, directory=str(output))
    with ThreadingHTTPServer((host, port), handler) as server:
        server.prefix = urlsplit(config.site.base_url).path
        url = f"http://{host}:{server.server_port}{server.prefix}/"
        if json_output:
            print(dump_json({"ok": True, "url": url}), end="", flush=True)
        else:
            print(f"Предпросмотр {url}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
