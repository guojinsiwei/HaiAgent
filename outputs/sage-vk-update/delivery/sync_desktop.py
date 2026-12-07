from hashlib import sha256
from pathlib import Path
from shutil import copy2
from sys import argv
from tempfile import NamedTemporaryFile
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parent.parent
DESKTOP = Path("C:/Users/54177/Desktop")
OVERVIEW = "SAGE总览图-02手写版"
CASE = "图三-06桉叶绿"
ARCHIVE = "SAGE-框架总览与案例图-绘图文件.zip"
FILES = {
    f"{OVERVIEW}/SAGE总览图.drawio": "981fdac2df8b832d9689a1b5b4d0f00b2e8ece667668480f631d8dd268d71099",
    f"{OVERVIEW}/SAGE总览图.svg": "7a26eeea24f67de2ab148e905ca222926c049d79df470f154f4c002a8c94643f",
    f"{OVERVIEW}/SAGE总览图-高清.png": "a0ce3212decb1486db687536856d06523fb9a92340141d70d3add5063f96498a",
    f"{CASE}/图三-06桉叶绿.drawio": "2c6b92cbc18152b62131df92e250c5255a1f6fd9c2d9e2f80166154022e77b60",
    f"{CASE}/图三-06桉叶绿.svg": "db5f93ed32fe3922cd75feea85709418eabd0b0d0e6fec19b88ca56f1f2cd4c7",
    f"{CASE}/图三-06桉叶绿.pdf": "a8d01e6d36e2f954f8f1464d6990d5d07bce65cd7316a5e27aa33561e41c57e7",
    f"{CASE}/图三-06桉叶绿.png": "e742bafd9e9201a7ddf0e737bdaadf931f58a9e68a23bd0b1d31b570c3ec0b93",
}
ORIG_ARCHIVE = "d8a6f6cac0ce7f6c421e2fd0d3c42076f3698642150a2ffbabf2f7283069328b"
BACKUP = ROOT / "delivery" / "before"
NEW_ZIP = ROOT / "delivery" / ARCHIVE


def check_file(path, expected):
    if sha256(path.read_bytes()).hexdigest() != expected:
        raise ValueError(f"File has changed: {path}")


def verify_archive(archive, hashes):
    with ZipFile(archive) as z:
        if z.namelist() != list(hashes):
            raise ValueError("Unexpected ZIP entries")
        for name, digest in hashes.items():
            if sha256(z.read(name)).hexdigest() != digest:
                raise ValueError(f"ZIP hash mismatch: {name}")


def secure_paths():
    for name in [*FILES, ARCHIVE]:
        dst = DESKTOP / name
        if dst.resolve(strict=True) != dst:
            raise ValueError(f"Unexpected linked location: {dst}")


def backup():
    secure_paths()
    verify_archive(DESKTOP / ARCHIVE, FILES)
    for name, expected in {**FILES, ARCHIVE: ORIG_ARCHIVE}.items():
        source = DESKTOP / name
        check_file(source, expected)
        dest = BACKUP / name
        if not dest.exists():
            dest.parent.mkdir(exist_ok=True, parents=True)
            copy2(source, dest)
        check_file(dest, expected)


def new_hashes():
    hashes = dict(FILES)
    for name in hashes:
        if name.startswith(OVERVIEW + "/"):
            path = ROOT / "overview" / Path(name).name
            hashes[name] = sha256(path.read_bytes()).hexdigest()
            if hashes[name] == FILES[name]:
                raise ValueError(f"Stale edit: {name}")
    return hashes


def build_package():
    hashes = new_hashes()
    verify_archive(BACKUP / ARCHIVE, FILES)
    with ZipFile(BACKUP / ARCHIVE) as original, ZipFile(NEW_ZIP, "w") as output:
        for info in original.infolist():
            name = info.filename
            data = ((ROOT / "overview" / Path(name).name).read_bytes()
                    if name.startswith(OVERVIEW + "/") else original.read(name))
            output.writestr(info, data)
    verify_archive(NEW_ZIP, hashes)


def install_one(source, dest, old_digest, new_digest):
    check_file(dest, old_digest)
    with NamedTemporaryFile(dir=dest.parent, prefix=".sage-figure-", delete=False) as f:
        tmp = Path(f.name)
    try:
        copy2(source, tmp)
        check_file(tmp, new_digest)
        check_file(dest, old_digest)
        tmp.replace(dest)
    finally:
        tmp.unlink(missing_ok=True)


def install():
    secure_paths()
    hashes = new_hashes()
    verify_archive(NEW_ZIP, hashes)
    sources = {name: (ROOT / "overview" / Path(name).name) for name in hashes if name.startswith(OVERVIEW + "/")}
    sources[ARCHIVE] = NEW_ZIP
    orig = {**FILES, ARCHIVE: ORIG_ARCHIVE}
    new = {**hashes, ARCHIVE: sha256(NEW_ZIP.read_bytes()).hexdigest()}
    for name in orig:
        check_file(BACKUP / name, orig[name])
        check_file(DESKTOP / name, orig[name])
    written = []
    try:
        for name, source in sources.items():
            install_one(source, DESKTOP / name, orig[name], new[name])
            written.append(name)
        verify_archive(DESKTOP / ARCHIVE, hashes)
        for name in orig:
            check_file(DESKTOP / name, new[name])
    except Exception:
        for name in reversed(written):
            install_one(BACKUP / name, DESKTOP / name, new[name], orig[name])
        raise
    print(f"Verified seven entries at {DESKTOP / ARCHIVE}; SHA-256 {new[ARCHIVE]}")


if __name__ == "__main__":
    {"backup": backup, "build": build_package, "install": install}[argv[1]]()
