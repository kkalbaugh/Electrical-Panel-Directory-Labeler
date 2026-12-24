import os
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI, File, Form, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import Field, ValidationError

from . import rules, transfer
from .mcp_server import create_mcp, mcp_routes
from .models import Model, Panel, text
from .storage import Invalid, NotFound, Stale, Store, blank_feeders, dump

STATIC = Path(__file__).parent / "static"
MAX_UPLOAD = 5 * 1024 * 1024


class NewPanel(Model):
    name: text(60)
    copy_from: str | None = None
    main_amps: int = 200
    spaces: int = 30
    max_circuits: int = 40
    feeder_lines: int = Field(default=14, ge=0, le=99)


def problem(status: int, *messages: str) -> JSONResponse:
    return JSONResponse({"errors": list(messages)}, status)


def readable(error: dict) -> str:
    where = [str(p) for p in error["loc"] if p != "body"]
    message = error["msg"].removeprefix("Value error, ")
    return f"{' > '.join(where)}: {message}" if where else message


def view(panel: Panel) -> dict:
    return {"panel": panel.model_dump(), "summary": rules.summary(panel)}


def create_app(data_dir: Path) -> FastAPI:
    store = Store(data_dir)
    mcp = create_mcp(store)
    agent_routes = mcp_routes(mcp)
    app = FastAPI(
        title="Electrical Panel Directory", lifespan=lambda _: mcp.session_manager.run()
    )
    app.router.routes.extend(agent_routes)

    @app.middleware("http")
    async def same_site_only(request: Request, call_next):
        # There is no login, so refuse edits sent by other websites' pages.
        origin = request.headers.get("origin")
        if request.method not in ("GET", "HEAD") and origin:
            if urlsplit(origin).netloc != request.headers.get("host"):
                return problem(403, "Edits have to come from this app's own pages.")
        response = await call_next(request)
        # Browsers must recheck files after a deploy; unchanged ones are not resent.
        response.headers.setdefault("Cache-Control", "no-cache")
        return response

    @app.exception_handler(NotFound)
    async def not_found(_, __):
        return problem(404, "That panel doesn't exist. It may have been deleted.")

    @app.exception_handler(Stale)
    async def stale(_, __):
        return problem(409, "This panel was changed on another device.")

    @app.exception_handler(Invalid)
    async def invalid(_, exc):
        return problem(422, *exc.messages)

    @app.exception_handler(transfer.ImportProblem)
    async def bad_import(_, exc):
        return problem(422, str(exc))

    @app.exception_handler(RequestValidationError)
    @app.exception_handler(ValidationError)
    async def bad_fields(_, exc):
        return problem(422, *(readable(e) for e in exc.errors()))

    @app.get("/healthz")
    def healthz():
        store.list()
        return {"status": "ok"}

    @app.get("/api/panels")
    def list_panels():
        return store.list()

    @app.post("/api/panels", status_code=201)
    def create_panel(new: NewPanel):
        if new.copy_from:
            panel = store.get(new.copy_from).model_copy(update={"name": new.name})
            panel = Panel.model_validate(panel.model_dump())
        else:
            panel = Panel(
                id="new",
                name=new.name,
                main_amps=new.main_amps,
                spaces=new.spaces,
                max_circuits=new.max_circuits,
                feeders=blank_feeders(new.feeder_lines),
            )
        return view(store.create(panel))

    @app.get("/api/panels/{panel_id}")
    def get_panel(panel_id: str):
        return view(store.get(panel_id))

    @app.put("/api/panels/{panel_id}")
    def save_panel(panel_id: str, panel: Panel):
        if panel.id != panel_id:
            return problem(422, "The panel id doesn't match the address.")
        return view(store.replace(panel))

    @app.delete("/api/panels/{panel_id}", status_code=204)
    def delete_panel(panel_id: str):
        store.delete(panel_id)

    @app.get("/api/panels/{panel_id}/export.{kind}")
    def export_panel(panel_id: str, kind: str):
        panel = store.get(panel_id)
        if kind == "json":
            body, mime = dump(panel).encode(), "application/json"
        elif kind == "csv":
            body, mime = transfer.to_csv(panel), "text/csv; charset=utf-8"
        elif kind == "xlsx":
            body = transfer.to_xlsx(panel)
            mime = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        else:
            return problem(404, "Export as json, csv or xlsx.")
        name = f"{panel.id}-rev{panel.revision}.{kind}"
        headers = {"Content-Disposition": f'attachment; filename="{name}"'}
        return Response(body, media_type=mime, headers=headers)

    @app.post("/api/panels/{panel_id}/import")
    def import_panel(panel_id: str, revision: int = Form(), file: UploadFile = File()):
        content = file.file.read(MAX_UPLOAD + 1)
        if len(content) > MAX_UPLOAD:
            return problem(413, "That file is larger than 5 MB.")
        panel = store.get(panel_id)
        loaded = transfer.read_file(file.filename or "", content, panel)
        loaded.revision = revision
        return view(store.replace(loaded))

    @app.get("/")
    def index():
        return FileResponse(STATIC / "index.html")

    @app.get("/print/{panel_id}")
    def print_page(panel_id: str):
        store.get(panel_id)
        return FileResponse(STATIC / "print.html")

    app.mount("/static", StaticFiles(directory=STATIC), name="static")
    return app


def from_environment() -> FastAPI:
    return create_app(Path(os.environ.get("PANEL_DATA", "data")))
