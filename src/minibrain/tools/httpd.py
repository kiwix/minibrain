from http import HTTPStatus

from fastapi import FastAPI, HTTPException
from fastapi.responses import PlainTextResponse, RedirectResponse, Response
from peewee import DoesNotExist

from minibrain.context import Context
from minibrain.utils.fileinfo import FileInfo, get_fileinfo, get_torrent
from minibrain.utils.status import Status, get_status
from minibrain.utils.wellknown import get_all_btihs, get_most_mirrored

context = Context.get()
logger = context.logger


app = FastAPI()


@app.get("/")
def root() -> RedirectResponse:
    return RedirectResponse("/docs")


@app.get("/status.json")
def status() -> Status:
    return get_status()


@app.get("/{path:path}.lb")
def entry(path: str) -> FileInfo:
    if not path.startswith("zim/") or not path.endswith(".zim"):
        raise HTTPException(status_code=HTTPStatus.BAD_REQUEST)
    try:
        return get_fileinfo(path=path)
    except DoesNotExist as exc:
        raise HTTPException(status_code=HTTPStatus.NOT_FOUND) from exc


@app.get("/{path:path}.magnet")
def entry_magnet(path: str) -> PlainTextResponse:
    if not path.startswith("zim/") or not path.endswith(".zim"):
        raise HTTPException(status_code=HTTPStatus.BAD_REQUEST)
    try:
        return PlainTextResponse(f"{get_fileinfo(path=path).magnet}")
    except DoesNotExist as exc:
        raise HTTPException(status_code=HTTPStatus.NOT_FOUND) from exc


@app.get("/{path:path}.torrent")
def entry_torrent(path: str) -> Response:
    if not path.startswith("zim/") or not path.endswith(".zim"):
        raise HTTPException(status_code=HTTPStatus.BAD_REQUEST)
    try:
        return Response(
            content=get_torrent(path=path),
            media_type="application/x-bittorrent",
        )
    except DoesNotExist as exc:
        raise HTTPException(status_code=HTTPStatus.NOT_FOUND) from exc


@app.get("/well-known/most-mirrored.json")
def most_mirrored_zims() -> list[FileInfo]:
    return get_most_mirrored(nb_results=2)


@app.get("/well-known/btihs.txt")
def all_btihs() -> PlainTextResponse:
    """List of all info hashes in the database (one per line)"""
    return PlainTextResponse(get_all_btihs())
