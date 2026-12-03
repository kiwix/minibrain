import base64
import datetime as dt
from collections import OrderedDict
from pathlib import Path
from typing import Any
from urllib.parse import quote

import bencode2
from peewee import DoesNotExist
from pydantic import BaseModel, computed_field

from minibrain.__about__ import __version__
from minibrain.context import Context
from minibrain.db import Filearr, Hash, Server
from minibrain.utils.db import get_geo_summary, get_mirrors_summaries

context = Context.get()
logger = context.logger


def mquote(url: str) -> str:
    """quote for magnet (ie. encode / as well)"""
    return quote(url, safe="")


class MirrorEntry(BaseModel):
    ident: str
    serving: str
    enabled: bool
    online: bool
    url: str


class FileInfo(BaseModel):
    fileid: int
    path: str
    filename: str
    folder: str
    mtime: dt.datetime
    size: int
    md5: str | None = None
    sha1: str | None = None
    sha1_piecesize: int | None = None
    sha1_b32: str | None = None
    sha256: str | None = None
    btih: str | None = None
    mirrors: list[MirrorEntry]

    @computed_field
    @property
    def magnet(self) -> str:
        return (
            "magnet:"
            f"?xt=urn:btih:{self.btih}"
            f"&xt=urn:sha1:{self.sha1_b32}"
            f"&xt=urn:md5:{self.md5}"
            f"&xl={self.size}"
            f"&dn={mquote(self.filename)}"  # name
            f"&as={mquote(context.lb_url)}/{self.path}"  # alternative source (lb URL)
            f"{'&tr=' if context.torrent_trackers else ''}"
            f"{'&tr='.join(mquote(tracker) for tracker in context.torrent_trackers)}"
            f"{'&ws=' if self.mirrors else ''}"
            f"{'&ws='.join(mquote(mirror.url) for mirror in self.mirrors)}"
            f"&xs={'/'.join((context.lb_url, self.path))}.torrent"
        )

    def get_torrent(self, pieces: memoryview[int]) -> bytes:
        if not all((self.sha1, self.sha1_piecesize, self.sha1_b32, self.btih)):
            raise OSError("Missing hashes for torrent")

        payload: dict[str, Any] = OrderedDict()
        if context.torrent_trackers:
            payload["announce"] = context.torrent_trackers[0]
        if len(context.torrent_trackers) > 1:
            payload["announce-list"] = [[*list(context.torrent_trackers)]]  # BEP012

        payload["comment"] = (
            "Learn more about Kiwix "
            "and its Offline reader solutions at https://get.kiwix.org"
        )
        payload["created by"] = f"minibrain/{__version__}"
        payload["creation date"] = int(dt.datetime.now(tz=dt.UTC).timestamp())

        payload["info"] = OrderedDict()
        payload["info"]["length"] = self.size
        payload["info"]["md5sum"] = self.md5
        payload["info"]["name"] = self.filename
        payload["info"]["piece length"] = self.sha1_piecesize
        # pieces is a memoryview over the psql bytea which contains
        # a list of 160bits-long SHA-1 digests for every piece
        # nb pieces = size / piecesize +- 1
        # bencode2 directly converts it to continuous bytes so we can pass it directly
        payload["info"]["pieces"] = pieces
        payload["info"]["sha1"] = self.sha1

        payload["nodes"] = context.dht_nodes
        if self.mirrors:
            payload["sources"] = [mirror.url for mirror in self.mirrors]
            payload["url-list"] = [mirror.url for mirror in self.mirrors]

        return bencode2.bencode(payload)


def get_fileinfo(*, path: str) -> FileInfo:

    all_mirrors = get_mirrors_summaries()
    try:
        file: Filearr = Filearr.get(Filearr.path == path)  # type: ignore
        hashes: Hash = Hash.get(Hash.file == file)  # type: ignore
    except DoesNotExist:
        logger.error(f"No file found with {path=}")
        raise

    fpath = Path(file.path)

    mirrors: list[MirrorEntry] = []
    for mirror_id in file.mirror_ids:
        mirror = all_mirrors[mirror_id]
        mirrors.append(
            MirrorEntry(
                ident=mirror.ident,
                serving=get_geo_summary(Server.get(mirror_id)),  # type: ignore
                url=f"{mirror.baseurl}{path}",
                enabled=mirror.enabled,
                online=mirror.status,
            )
        )

    return FileInfo(
        fileid=file.id,
        path=str(fpath),
        filename=fpath.name,
        folder=str(fpath.parent),
        mtime=dt.datetime.fromtimestamp(hashes.mtime, tz=dt.UTC),
        size=hashes.size,
        md5=hashes.md5.hex() if hashes.md5 else None,
        sha1=hashes.sha1.hex() if hashes.sha1 else None,
        sha1_piecesize=hashes.sha1piecesize or None,
        sha1_b32=base64.b32encode(hashes.sha1).decode("ASCII") if hashes.sha1 else None,
        sha256=hashes.sha256.hex() if hashes.sha256 else None,
        btih=hashes.btih.hex() if hashes.btih else None,
        mirrors=mirrors,
    )


def get_torrent(*, path: str) -> bytes:

    try:
        file: Filearr = Filearr.get(Filearr.path == path)  # type: ignore
        hashes: Hash = Hash.get(Hash.file == file)  # type: ignore
    except DoesNotExist:
        logger.error(f"No file found with {path=}")
        raise

    return get_fileinfo(path=path).get_torrent(hashes.sha1pieces)
