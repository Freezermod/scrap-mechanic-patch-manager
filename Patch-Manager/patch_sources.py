"""Fetch and cache versioned patch packages from user-configured sources."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from functools import lru_cache
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import subprocess
import tempfile
from urllib.error import URLError
from urllib.parse import quote, unquote, urljoin, urlsplit
from urllib.request import urlopen
import zipfile

from patch_manager_config import config_path

PROJECT = Path(__file__).resolve().parent.parent
REPOSITORY = "Freezermod/scrap-mechanic-patch-manager"
OFFICIAL = f"https://raw.githubusercontent.com/{REPOSITORY}/main/catalog.json"
BUNDLED = {
    "world-builder-mcp": ("World Builder MCP (preview)",
                          "Build and preview worlds in 3D with World Studio, game assets and Workshop packs.",
                          ("game", "user_data"), "world_builder_mcp.py"),
    "slim-connect-tool": ("Slim Connect Tool", "Thinner wires, gate symbols, and signal tracing.", ("game",),
                          "slim_connect_tool.py"),
    "scrap-mechanics-mcp": ("Scrap Mechanics MCP", "Edit the creation attached to a numbered in-game bridge.",
                            ("user_data",), "scrap_mechanics_mcp.py"),
    "noclip": ("Noclip", "Fly through obstacles in a locally hosted or multiplayer world.", ("game",),
               "noclip_patch.py"),
    "networking-fix": ("Networking Fix", "Reduce packet stalls when joining a multiplayer host. Uses Scrap-Mods Networking Fix 1.0.3.",
                       ("game",), "networking_fix.py"),
}
DOWNLOADABLE = {
    "water-performance": (
        "Water Performance (preview)",
        "Speeds up a native water-related spatial lookup in game build 0.7.3.776. Requires SM-DLL-Injector 1.8.",
        ("game",), "water_performance.py",
    ),
}
LOCAL_VERSIONS = {"world-builder-mcp": "0.4.0", "noclip": "1.3.0"}
if (PROJECT / "patches/bullet-experiments/runtime/BulletExperiments.dll").is_file():
    BUNDLED["bullet-experiments"] = (
        "Bullet Experiments",
        "Parallel, Native Parallel and Dynamic support Simple 1–8 on 0.7.3.776. "
        "Test on a copy. Requires SM-DLL-Injector 1.8.",
        ("game",), "bullet_experiments.py",
    )
    LOCAL_VERSIONS["bullet-experiments"] = "0.13.0"
if (PROJECT / "patches/lift-retention/runtime/LiftRetention.dll").is_file():
    BUNDLED["lift-retention"] = (
        "Lift Retention",
        "Keep a selected creation loaded while carrying it across procedural worlds. Tested in single-player Better Map. Requires SM-DLL-Injector 1.8 and game 0.7.3.776.",
        ("game",), "lift_retention.py",
    )
    LOCAL_VERSIONS["lift-retention"] = "0.1.0"
if (PROJECT / "patches/unlimited-zoom/runtime/UnlimitedZoom.dll").is_file():
    BUNDLED["unlimited-zoom"] = (
        "Unlimited Zoom",
        "Zoom out beyond 10 steps on foot or in a seat with the normal camera controls. Requires SM-DLL-Injector 1.8 and game 0.7.3.776.",
        ("game",), "unlimited_zoom.py",
    )
    LOCAL_VERSIONS["unlimited-zoom"] = "0.1.0"
if (PROJECT / "patches/blueprint-refresh/runtime/BlueprintRefresh.dll").is_file():
    BUNDLED["blueprint-refresh"] = (
        "Blueprint Refresh",
        "Refresh blueprints in play and new Mods content in the menu. Requires SM-DLL-Injector 1.8 and game 0.7.3.776.",
        ("game",), "blueprint_refresh.py",
    )
    LOCAL_VERSIONS["blueprint-refresh"] = "0.2.0"
if (PROJECT / "patches/lift-performance/runtime/LiftPerformance.dll").is_file():
    BUNDLED["lift-performance"] = (
        "Lift Performance (preview)",
        "Optimizes placing large creations and checking lift previews. Requires the original Lift.lua, "
        "SM-DLL-Injector 1.8 and game 0.7.3.776. Test on a copy.",
        ("game",), "lift_performance.py",
    )
    LOCAL_VERSIONS["lift-performance"] = "0.1.0"
if (PROJECT / "patches/water-performance/runtime/WaterFirstQuery.dll").is_file():
    BUNDLED["water-performance"] = DOWNLOADABLE["water-performance"]
    LOCAL_VERSIONS["water-performance"] = "0.2.0"
if (PROJECT / "patches/quiet-local-maps/runtime/QuietLocalMaps.dll").is_file():
    BUNDLED["quiet-local-maps"] = (
        "Quiet Error Popups",
        "Hide unpublished tile and world warnings or all in-game error popups. Requires SM-DLL-Injector 1.8 and game 0.7.3.776.",
        ("game",), "quiet_local_maps.py",
    )
    LOCAL_VERSIONS["quiet-local-maps"] = "0.2.0"
BUNDLED_VERSION = "1.0.0"
MAX_PACKAGE = 64 * 1024 * 1024
PATCH_ID = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*\Z")


def version_key(version):
    if not isinstance(version, str) or not re.fullmatch(r"(0|[1-9][0-9]{0,8})(\.(0|[1-9][0-9]{0,8})){2}", version):
        raise ValueError("Use a patch version in major.minor.patch form.")
    return tuple(map(int, version.split(".")))


def identifier(value):
    if not isinstance(value, str) or len(value) > 64 or not PATCH_ID.fullmatch(value):
        raise ValueError("Use a patch ID containing lowercase letters, digits and hyphens.")
    return value


def relative_path(value):
    path = PurePosixPath(value)
    if path.is_absolute() or not path.parts or ".." in path.parts or "\\" in value or ":" in value:
        raise ValueError("Patch package contains an unsafe path.")
    return path


@dataclass(frozen=True)
class Manifest:
    id: str
    name: str
    description: str
    version: str
    entry_point: str
    paths: tuple[str, ...]
    archive: str
    sha256: str

    @classmethod
    def parse(cls, value, source):
        if not isinstance(value, dict) or value.get("schema") != 1:
            raise ValueError("Unsupported patch manifest schema.")
        try:
            fields = {key: value[key] for key in cls.__dataclass_fields__}
        except KeyError as err:
            raise ValueError(f"Manifest is missing {err.args[0]}.") from err
        identifier(fields["id"])
        version_key(fields["version"])
        for key in ("name", "description", "entry_point", "archive", "sha256"):
            if not isinstance(fields[key], str) or not fields[key].strip():
                raise ValueError(f"Manifest {key} must be text.")
        if relative_path(fields["entry_point"]).suffix != ".py":
            raise ValueError("Patch entry point must be a Python script.")
        paths = fields["paths"]
        if not isinstance(paths, list) or any(x not in ("game", "user_data") for x in paths):
            raise ValueError("Patch paths must select game and/or user_data.")
        if not re.fullmatch(r"[a-f0-9]{64}", fields["sha256"]):
            raise ValueError("Manifest SHA-256 must have 64 lowercase hex digits.")
        archive = fields["archive"]
        if urlsplit(source).scheme == "github" and not urlsplit(archive).scheme:
            fields["archive"] = source.rsplit("/", 1)[0] + "/" + archive
        else:
            fields["archive"] = urljoin(source, archive)
        validate_url(fields["archive"])
        fields["paths"] = tuple(paths)
        if fields["id"] in BUNDLED and fields["paths"] != BUNDLED[fields["id"]][2]:
            raise ValueError("The update changes the install paths required by this patch.")
        return cls(**fields)

    def json(self):
        return {"schema": 1, **asdict(self)}


def validate_url(url):
    parsed = urlsplit(url)
    if parsed.scheme not in ("https", "github") or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("Use an HTTPS or github:// patch source URL.")
    return parsed


def github_location(url):
    parsed = validate_url(url)
    parts = [unquote(p) for p in parsed.path.split("/") if p]
    if parsed.scheme == "github":
        if not re.fullmatch(r"[A-Za-z0-9-]+", parsed.netloc) or len(parts) < 3:
            raise ValueError("Use github://OWNER/REPOSITORY/REF/PATH.")
        repo, ref, *path = parts
        owner = parsed.netloc
    elif parsed.hostname == "raw.githubusercontent.com" and len(parts) >= 4:
        owner, repo, ref, *path = parts
    elif parsed.hostname == "github.com" and len(parts) >= 6 and parts[2:4] == ["releases", "download"]:
        owner, repo, _, _, tag, asset = parts[:6]
        return f"{owner}/{repo}", tag, asset
    else:
        return None
    if any(p in (".", "..") or "/" in p for p in [owner, repo, ref, *path]):
        raise ValueError("Invalid GitHub patch source path.")
    return f"{owner}/{repo}", ref, "/".join(path)


def gh_api(endpoint, accept=None):
    command = ["gh", "api", endpoint]
    if accept:
        command.extend(["-H", f"Accept: {accept}"])
    try:
        response = subprocess.run(command, capture_output=True, timeout=25, check=False)
    except (FileNotFoundError, subprocess.TimeoutExpired) as error:
        raise ValueError("Sign in to GitHub CLI with gh auth login to access this source.") from error
    if response.returncode:
        raise ValueError("GitHub did not allow access to this source. Check its URL and your GitHub CLI access.")
    return response.stdout


def fetch(url, limit):
    parsed = validate_url(url)
    private = github_location(url)
    public_url = url
    if parsed.scheme == "github":
        repo, ref, path = private
        public_url = f"https://raw.githubusercontent.com/{repo}/{quote(ref, safe='')}/{quote(path)}"
    try:
        with urlopen(public_url, timeout=12) as response:
            if urlsplit(response.geturl()).scheme != "https":
                raise ValueError("Patch source redirected outside HTTPS.")
            data = response.read(limit + 1)
    except URLError as err:
        if not private or getattr(err, "code", None) not in (401, 403, 404):
            raise ValueError(f"Could not download the patch source. {err}") from err
        repo, ref, name = private
        if parsed.hostname == "github.com":
            release = json.loads(gh_api(f"repos/{repo}/releases/tags/{quote(ref, safe='')}"))
            asset = next((a for a in release["assets"] if a["name"] == name), None)
            if not asset or asset["size"] > limit:
                raise ValueError("GitHub release asset is missing or too large.")
            data = gh_api(f"repos/{repo}/releases/assets/{asset['id']}", "application/octet-stream")
        else:
            data = gh_api(f"repos/{repo}/contents/{quote(name)}?ref={quote(ref, safe='')}",
                          "application/vnd.github.raw+json")
    if len(data) > limit:
        raise ValueError("Patch download is too large.")
    return data


def local_json(path, default=None):
    try:
        with path.open(encoding="utf-8") as stream:
            return json.load(stream)
    except FileNotFoundError:
        return default


def save_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", dir=path.parent, encoding="utf-8", delete=False) as stream:
        temporary = Path(stream.name)
        try:
            json.dump(value, stream, indent=2, ensure_ascii=False)
            stream.write("\n")
            stream.flush()
            stream.close()
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


PREVIEW_PATCHES = ("bullet-experiments", "physics-performance", "renderer-performance", "water-performance", "lift-performance")


def official_source(patch, source):
    path = f"updates/{patch}.json"
    return source in (urljoin(OFFICIAL, path), f"github://{REPOSITORY}/main/{path}")


def preview_path(source):
    patch = PurePosixPath(urlsplit(source).path).stem
    if patch in PREVIEW_PATCHES and official_source(patch, source):
        path = PROJECT / "previews" / f"{patch}.json"
        if path.is_file():
            return path
    return None


def local_release(patch, entry):
    """Look up the official release known at startup without contacting a server."""
    source = entry["source"]
    if not official_source(patch, source):
        return None
    path = preview_path(source) or PROJECT / "updates" / f"{patch}.json"
    try:
        manifest = Manifest.parse(local_json(path), source)
    except (OSError, ValueError):
        # An optional update hint must not hide the installed state or make
        # a completed rollback look unsuccessful. Explicit checks report errors.
        return None
    if manifest.id != patch or manifest.paths != tuple(entry["paths"]):
        return None
    return manifest


def read_document(source):
    preview = preview_path(source)
    if preview:
        return local_json(preview)
    return json.loads(fetch(source, 128 * 1024))


def read_manifest(source):
    return Manifest.parse(read_document(source), source)


def release_list(document, source):
    """Expand optional, newest-first history without changing the schema 1 head."""
    latest = Manifest.parse(document, source)
    history = document.get("history", [])
    if not isinstance(history, list):
        raise ValueError("Patch history must be a list.")
    versions = {latest.version: latest}
    for row in history:
        if not isinstance(row, dict) or not {"version", "archive", "sha256"} <= row.keys():
            raise ValueError("Each older release needs its version, archive and SHA-256.")
        if row.keys() - {"version", "archive", "sha256", "entry_point"}:
            raise ValueError("Unexpected fields in patch history.")
        previous = Manifest.parse({**document, **row}, source)
        if previous.version in versions or version_key(previous.version) >= version_key(latest.version):
            raise ValueError("Patch history must contain unique versions older than the latest release.")
        versions[previous.version] = previous
    return sorted(versions.values(), key=lambda item: version_key(item.version), reverse=True)


def published_versions(patch, entry):
    source = entry["source"]
    if not source:
        raise ValueError("This locally bundled patch has no update source.")
    releases = release_list(read_document(source), source)
    if releases[0].id != patch or releases[0].paths != tuple(entry["paths"]):
        raise ValueError("The source changed the patch ID or required install paths.")
    return releases


def source_file():
    return config_path().with_name("patch-sources.json")


def catalogs_file():
    return config_path().with_name("patch-catalogs.json")


def subscriptions():
    return {OFFICIAL: {"patches": {}}, **local_json(catalogs_file(), {})}


def source_entry(manifest, source):
    return dict(source=source, name=manifest.name, description=manifest.description, paths=list(manifest.paths))


@lru_cache(maxsize=1)
def snapshot():
    """The release includes public metadata, even for patches downloaded on demand."""
    entries = {}
    for path in sorted((PROJECT / "updates").glob("*.json")):
        source = urljoin(OFFICIAL, f"updates/{path.name}")
        manifest = Manifest.parse(local_json(path), source)
        if manifest.id != path.stem:
            raise ValueError(f"Patch ID differs from filename in {path.name}.")
        entries[manifest.id] = source_entry(manifest, source)
    return entries


def catalog():
    patches = {
        key: dict(name=v[0], description=v[1], paths=v[2],
                  source=None if key in LOCAL_VERSIONS else f"github://{REPOSITORY}/main/updates/{key}.json")
        for key, v in (BUNDLED | DOWNLOADABLE).items()
    }
    # Keep the public snapshot and explicit overrides ahead of third-party lists.
    patches.update(snapshot())
    if "blueprint-refresh" in BUNDLED:
        patches["blueprint-refresh"]["description"] = BUNDLED["blueprint-refresh"][1]
    if "lift-performance" in patches and (PROJECT / "previews/lift-performance.json").is_file():
        patches["lift-performance"]["source"] = urljoin(OFFICIAL, "updates/lift-performance.json")
    for subscription in subscriptions().values():
        for key, entry in subscription["patches"].items():
            patches.setdefault(key, entry)
    for key, overrides in local_json(source_file(), {}).items():
        patches[identifier(key)] = {**patches.get(key, {}), **overrides}
    return patches


def catalog_urls(document, source):
    urls = document.get("patches") if isinstance(document, dict) else None
    if not isinstance(urls, list) or document.get("schema") != 1 or len(urls) > 256:
        raise ValueError("A schema 1 catalog must list up to 256 manifest URLs.")
    result = []
    for link in urls:
        if not isinstance(link, str) or not link.strip():
            raise ValueError("Each catalog entry must be a manifest URL.")
        if source.startswith("github://") and not urlsplit(link).scheme:
            relative_path(link)
            link = source.rsplit("/", 1)[0] + "/" + link
        url = urljoin(source, link)
        validate_url(url)
        if url == source or url in result:
            raise ValueError("A catalog cannot repeat a manifest URL or reference itself.")
        result.append(url)
    return result


def follow_catalog(source, document, *, subscribe=False):
    """Fetch metadata only for new links. Never select a version or run a package."""
    from filelock import FileLock

    urls = catalog_urls(document, source)
    known = {entry["source"] for entry in snapshot().values()}
    known.update(entry["source"] for entry in catalog().values())
    known.update(entry["source"] for entry in subscriptions().get(source, {}).get("patches", {}).values())
    new = [url for url in urls if url not in known]
    entries, errors = {}, {}
    with ThreadPoolExecutor(max_workers=4) as workers:
        tasks = {url: workers.submit(read_manifest, url) for url in new}
        for url, task in tasks.items():
            try:
                manifest = task.result()
            except (OSError, ValueError) as error:
                errors[url] = str(error)
                continue
            if manifest.id in entries:
                raise ValueError(f"Duplicate patch ID {manifest.id} in catalog.")
            entries[manifest.id] = source_entry(manifest, url)

    path = catalogs_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    with FileLock(path.with_suffix(".lock"), timeout=5):
        lists = subscriptions()
        if not subscribe and lists.get(source, {}).get("paused"):
            return {"catalog": source, "added": [], "errors": {}}
        previous = lists.get(source, {}).get("patches", {})
        combined = dict(previous)
        current = catalog()
        for key, entry in entries.items():
            if key in current and tuple(current[key]["paths"]) != tuple(entry["paths"]):
                raise ValueError(f"Catalog changes the install paths for {key}.")
            if key in previous and previous[key]["source"] != entry["source"] and previous[key]["source"] in urls:
                raise ValueError(f"Duplicate patch ID {key} in catalog.")
            combined[key] = entry
        updated = {"patches": combined}
        if lists.get(source) != updated:
            lists[source] = updated
            save_json(path, lists)
    return {"catalog": source, "added": sorted(entries.keys() - current.keys()), "errors": errors}


def pause_catalog(source):
    from filelock import FileLock

    path = catalogs_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    with FileLock(path.with_suffix(".lock"), timeout=5):
        lists = subscriptions()
        if source not in lists:
            raise ValueError("Unknown catalog URL.")
        lists[source]["paused"] = True
        save_json(path, lists)


def refresh_catalogs():
    added, errors = [], {}
    for source, subscription in subscriptions().items():
        if subscription.get("paused"):
            continue
        try:
            result = follow_catalog(source, read_document(source))
            added.extend(result["added"])
            errors.update(result["errors"])
        except (ValueError, OSError) as error:
            errors[source] = str(error)
    return {"added": added, "errors": errors}


def add_source(source, expected=None):
    from filelock import FileLock

    document = read_document(source)
    if isinstance(document, dict) and "patches" in document:
        if expected:
            raise ValueError("Use Add a patch or catalog to subscribe to a list.")
        return follow_catalog(source, document, subscribe=True)
    manifest = Manifest.parse(document, source)
    if expected and manifest.id != expected:
        raise ValueError(f"This source describes {manifest.id}, expected {expected}.")
    path = source_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    with FileLock(path.with_suffix(".lock"), timeout=5):
        entries = local_json(path, {})
        previous = catalog().get(manifest.id)
        if previous and tuple(previous["paths"]) != manifest.paths:
            raise ValueError("Sources for an existing patch must use the same install paths.")
        entries[manifest.id] = source_entry(manifest, source)
        save_json(path, entries)
    return {"patch": manifest.id, "version": manifest.version}


def install_record(patch, game, user_data):
    paths = catalog()[patch]["paths"]
    # A profile patch follows its profile. A game patch follows its game installation.
    context = [str({"game": game, "user_data": user_data}[path] or "") for path in paths]
    digest = hashlib.sha256(json.dumps(context).encode()).hexdigest()[:20]
    return config_path().parent / "installs" / patch / (digest + ".json")


def installed_package(patch, game, user_data):
    record = install_record(patch, game, user_data)
    return local_json(record, {}).get("current")


def package_path(metadata):
    manifest = Manifest.parse(metadata, metadata["archive"])
    folder = config_path().parent / "packages" / manifest.id / (manifest.version + "-" + manifest.sha256)
    return folder, folder / relative_path(manifest.entry_point)


def bundled_path(patch):
    folder = PROJECT / "patches" / patch
    return folder, folder / BUNDLED[patch][3]


def cache_package(manifest, *, archive_path=None):
    metadata = manifest.json()
    metadata["paths"] = list(manifest.paths)
    destination, entry = package_path(metadata)
    if entry.is_file():
        return metadata
    if archive_path is None and manifest.id in PREVIEW_PATCHES:
        local = PROJECT / "previews" / f"{manifest.sha256}.zip"
        if local.is_file():
            archive_path = local
    if archive_path is None:
        data = fetch(manifest.archive, MAX_PACKAGE)
    else:
        with archive_path.open("rb") as stream:
            data = stream.read(MAX_PACKAGE + 1)
        if len(data) > MAX_PACKAGE:
            raise ValueError("Local patch package is too large.")
    if hashlib.sha256(data).hexdigest() != manifest.sha256:
        raise ValueError("Patch package SHA-256 does not match its manifest.")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination.parent, prefix=".download-") as staging:
        folder = Path(staging) / "patch"
        folder.mkdir()
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            members = archive.infolist()
            if sum(item.file_size for item in members) > MAX_PACKAGE * 2 or len(members) > 4096:
                raise ValueError("Patch package expands to too many files or bytes.")
            seen = set()
            for item in members:
                relative = relative_path(item.filename)
                if relative in seen or stat.S_ISLNK(item.external_attr >> 16):
                    raise ValueError("Patch package contains a duplicate path or symlink.")
                seen.add(relative)
                target = folder / relative
                if item.is_dir():
                    target.mkdir(parents=True, exist_ok=True)
                else:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    with archive.open(item) as source, target.open("xb") as output:
                        shutil.copyfileobj(source, output)
        if not (folder / relative_path(manifest.entry_point)).is_file():
            raise ValueError("Patch entry point is missing from the package.")
        try:
            folder.rename(destination)
        except OSError:
            if not entry.is_file():
                raise
    return metadata
