"""Stage main and Testing docs trees into one verified GitHub Pages output directory."""

from __future__ import annotations

import argparse
import hashlib
import html
from html.parser import HTMLParser
import io
import json
import os
from pathlib import Path
import re
import shutil
import stat
import sys
from zipfile import ZipFile

SITE_ROOT = "https://starlight-gaming.github.io/star-code/"
REPOSITORY = "https://github.com/Starlight-Gaming/star-code"
CSP = "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; base-uri 'none'; form-action 'none'"
READER_CSP = "default-src 'none'; script-src 'self'; connect-src 'self'; style-src 'self'; img-src 'self'; base-uri 'none'; form-action 'none'"
ALLOWED_TAGS = frozenset(
    "html head meta title link body header nav a span div main section img h1 h2 h3 "
    "p br figure figcaption strong small details summary pre code footer "
    "article aside button dialog input label li noscript textarea ul".split()
)
ALLOWED_ATTRS = frozenset(
    "alt aria-controls aria-current aria-describedby aria-hidden aria-label aria-labelledby "
    "autocapitalize autocomplete charset class content download draggable fetchpriority for "
    "hidden href http-equiv id lang name placeholder property readonly rel role rows "
    "spellcheck src tabindex type".split()
)
TESTING_SEGMENT = re.compile(r"^[a-z0-9-]+$")
MANUAL_LINK_RE = re.compile(
    r'<a class="button" href="https://github\.com/Starlight-Gaming/star-code/releases/tag/[^"]+">[^<]+</a>'
)


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def ensure_unlinked(path: Path) -> None:
    for component in (*reversed(path.parents), path):
        if component.is_symlink():
            raise ValueError(f"Refusing symlinked path component: {component}")


def read_regular(path: Path) -> bytes:
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValueError(f"Expected regular unlinked file: {path}")
    return path.read_bytes()


def replace_once(text: str, old: str, new: str, label: str) -> str:
    count = text.count(old)
    if count != 1:
        raise ValueError(f"Expected exactly 1 occurrence of {label}, found {count}")
    return text.replace(old, new, 1)


def copy_docs(source_docs: Path, destination: Path, *, include_nojekyll: bool) -> list[str]:
    ensure_unlinked(source_docs)
    if not source_docs.is_dir():
        raise ValueError(f"Missing docs directory: {source_docs}")
    destination.mkdir(parents=True, exist_ok=True)
    copied: list[str] = []
    for entry in sorted(source_docs.iterdir(), key=lambda p: p.name):
        if entry.is_symlink() or not entry.is_file():
            raise ValueError(f"Unexpected non-regular entry in docs/: {entry.name}")
        if entry.name == ".nojekyll" and not include_nojekyll:
            continue
        data = read_regular(entry)
        (destination / entry.name).write_bytes(data)
        copied.append(entry.name)
    return copied


def stage_testing_installer(
    testing_dir: Path,
    site_root: str,
    testing_root: str,
) -> tuple[str, str, str, int]:
    """Rewrite staged /testing/ install assets with verified SHA-256 hashes."""
    bundle_bytes = read_regular(testing_dir / "star-code-beta.zip")
    bundle_sha = digest(bundle_bytes)
    bundle_len = len(bundle_bytes)

    # 1. Rewrite install-star-code.py to download from /testing/star-code-beta.zip.
    helper_raw = read_regular(testing_dir / "install-star-code.py")
    old_helper_len = len(helper_raw)
    old_helper_sha = digest(helper_raw)
    helper_text = helper_raw.decode("utf-8")
    helper_text = replace_once(
        helper_text,
        f'ARCHIVE_URL = "{site_root}star-code-beta.zip"',
        f'ARCHIVE_URL = "{testing_root}star-code-beta.zip"',
        "ARCHIVE_URL in install-star-code.py",
    )
    if f'ARCHIVE_SHA256 = "{bundle_sha}"' not in helper_text:
        raise ValueError("Testing install-star-code.py ARCHIVE_SHA256 does not match ZIP")
    if f"ARCHIVE_BYTES = {bundle_len}" not in helper_text:
        raise ValueError("Testing install-star-code.py ARCHIVE_BYTES does not match ZIP")
    new_helper_raw = helper_text.encode("utf-8")
    new_helper_len = len(new_helper_raw)
    new_helper_sha = digest(new_helper_raw)
    (testing_dir / "install-star-code.py").write_bytes(new_helper_raw)

    # 2. Rewrite install.txt to pin the staged /testing/ helper and ZIP.
    recipe = json.loads(read_regular(testing_dir / "install.txt").decode("utf-8"))
    package = recipe.get("package") or {}
    helper = recipe.get("helper") or {}
    if package.get("sha256") != bundle_sha or package.get("bytes") != bundle_len:
        raise ValueError("Testing install.txt package pin does not match ZIP")
    if helper.get("sha256") != old_helper_sha:
        raise ValueError("Testing install.txt helper pin does not match original helper")
    version = str(package.get("version") or "Testing")
    package["url"] = testing_root + "star-code-beta.zip"
    helper["url"] = testing_root + "install-star-code.py"
    helper["sha256"] = new_helper_sha

    command = str(recipe.get("command") or "")
    command = replace_once(
        command,
        f"url = '{site_root}install-star-code.py'",
        f"url = '{testing_root}install-star-code.py'",
        "helper URL in install.txt command",
    )
    command = replace_once(
        command,
        f"response.read({old_helper_len + 1})",
        f"response.read({new_helper_len + 1})",
        "helper read cap in install.txt command",
    )
    command = replace_once(
        command,
        f"len(data) != {old_helper_len}",
        f"len(data) != {new_helper_len}",
        "helper byte length in install.txt command",
    )
    command = replace_once(
        command,
        old_helper_sha,
        new_helper_sha,
        "helper SHA-256 in install.txt command",
    )
    recipe["command"] = command
    (testing_dir / "install.txt").write_bytes((json.dumps(recipe, indent=2) + "\n").encode("utf-8"))

    # 3. Write matching Testing install prompt.
    prompt_text = (
        f"Install Star Code ({version} Testing preview) in this project using the Testing setup at "
        f"{testing_root}install.txt"
    )
    (testing_dir / "install-prompt.txt").write_bytes(prompt_text.encode("utf-8"))

    # 4. Retarget top catalog entry in releases.json to /testing/star-code-beta.zip.
    catalog = json.loads(read_regular(testing_dir / "releases.json").decode("utf-8"))
    releases = catalog.get("releases")
    if not isinstance(releases, list) or not releases:
        raise ValueError("Testing releases.json has no releases")
    top = releases[0]
    if top.get("sha256") != bundle_sha or top.get("bytes") != bundle_len:
        raise ValueError("Testing releases.json top entry does not match ZIP")
    top["url"] = testing_root + "star-code-beta.zip"
    top["channel"] = "prerelease"
    (testing_dir / "releases.json").write_bytes((json.dumps(catalog, indent=2) + "\n").encode("utf-8"))

    return version, prompt_text, new_helper_sha, new_helper_len


def _rewrite_html_page(
    raw_html: str,
    *,
    reader: bool,
    version: str,
    site_root: str,
    testing_root: str,
    prompt_text: str | None,
) -> str:
    page = raw_html
    suffix = "code.html" if reader else ""

    # Update title and social metadata for the Testing preview URL.
    title_match = re.search(r"<title>([^<]+)</title>", page)
    if not title_match:
        raise ValueError("Missing <title> in HTML page")
    old_title = title_match.group(1)
    new_title = f"{old_title} · Testing preview"
    page = replace_once(page, f"<title>{old_title}</title>", f"<title>{new_title}</title>", "<title>")
    page = replace_once(
        page,
        f'<meta property="og:title" content="{old_title}">',
        f'<meta property="og:title" content="{new_title}">',
        "og:title",
    )
    page = replace_once(
        page,
        f'<meta name="twitter:title" content="{old_title}">',
        f'<meta name="twitter:title" content="{new_title}">',
        "twitter:title",
    )
    page = replace_once(
        page,
        f'<meta property="og:url" content="{site_root}{suffix}">',
        f'<meta property="og:url" content="{testing_root}{suffix}">',
        "og:url",
    )
    page = replace_once(
        page,
        f'<meta property="og:image" content="{site_root}share-card.jpg">',
        f'<meta property="og:image" content="{testing_root}share-card.jpg">',
        "og:image",
    )
    page = replace_once(
        page,
        f'<meta name="twitter:image" content="{site_root}share-card.jpg">',
        f'<meta name="twitter:image" content="{testing_root}share-card.jpg">',
        "twitter:image",
    )

    # Flip nav switcher from Testing -> Stable so /testing/ never links to /testing/testing/.
    page = replace_once(
        page,
        '<a class="nav-testing" href="testing/">Testing</a>',
        '<a class="nav-testing" href="../">Stable</a>',
        "nav-testing link",
    )

    # Insert clear pre-release preview banner directly below the masthead.
    safe_version = html.escape(version, quote=True)
    banner = (
        "\n  <div class=\"preview-banner\" role=\"region\" aria-label=\"Testing branch preview\">\n"
        "    <div class=\"shell preview-banner-inner\">\n"
        f"      <p><strong>Testing branch preview</strong> · Pre-release build ({safe_version}) "
        "from the <code>Testing</code> branch, updated automatically on push.</p>\n"
        "      <a href=\"../\">Back to stable release <span aria-hidden=\"true\">→</span></a>\n"
        "    </div>\n"
        "  </div>"
    )
    page = replace_once(page, "</header>", "</header>" + banner, "</header>")

    if not reader:
        if prompt_text is None:
            raise ValueError("Missing prompt text for index.html")
        page = replace_once(
            page,
            f'<textarea id="install-prompt" readonly rows="3" spellcheck="false">'
            f'Install Star Code in this project using the official setup at {site_root}install.txt</textarea>',
            f'<textarea id="install-prompt" readonly rows="3" spellcheck="false">'
            f'{html.escape(prompt_text, quote=False)}</textarea>',
            "#install-prompt textarea",
        )
        # Avoid 404 on unreleased manual-release GitHub tags while previewing Testing.
        updated, count = MANUAL_LINK_RE.subn(
            '<a class="button" href="star-code-beta.zip" download>Download Testing ZIP</a>',
            page,
        )
        if count != 1:
            raise ValueError(f"Expected exactly 1 manual release button on index.html, found {count}")
        page = updated

    return page


class StagedPageCheck(HTMLParser):
    CDATA_CONTENT_ELEMENTS = HTMLParser.CDATA_CONTENT_ELEMENTS + ("textarea",)

    def __init__(self, *, reader: bool, testing_root: str, expected_prompt: str | None, release_names: set[str]):
        super().__init__()
        self.reader = reader
        self.testing_root = testing_root
        self.expected_prompt = expected_prompt
        self.policy = READER_CSP if reader else CSP
        self.policy_seen = False
        self.in_head = False
        self.in_title = False
        self.in_prompt = False
        self.in_script = False
        self.title = ""
        self.description = ""
        self.page_prompt = None
        self.share_tags: dict[str, str] = {}
        self.script_count = 0
        self.required_scripts = ["code.js"] if reader else ["install.js", "examples.js"]
        self.banner_seen = False
        self.stable_link_seen = False
        base_links = {
            REPOSITORY,
            "../",
            "star-code-beta.zip",
            "code.html",
            *(f"code.html?file=adapters/{name}.md" for name in ("ANTIGRAVITY", "CHATGPT", "CLAUDE", "OPENCODE")),
            *(f"code.html?file={name}" for name in release_names),
        }
        if reader:
            base_links |= {
                "index.html",
                "index.html#first-chat",
                "index.html#privacy",
                "index.html#maps",
                "index.html#setup",
            }
        else:
            base_links |= {"install-prompt.txt"}
        self.allowed_links = base_links

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if tag == "head":
            self.in_head = True
        if tag == "title":
            self.in_title = True
        if tag not in {"html", "head", "meta"} and not self.policy_seen:
            raise ValueError("CSP meta tag must appear early in <head>")
        if values.get("class") == "preview-banner":
            self.banner_seen = True
        if values.get("id") == "install-prompt":
            if self.reader or tag != "textarea" or "readonly" not in values or self.page_prompt is not None:
                raise ValueError("Unexpected install prompt element in staged Testing page")
            self.in_prompt = True
            self.page_prompt = ""
        if tag == "script":
            if (
                self.script_count >= len(self.required_scripts)
                or len(attrs) != 2
                or values != {"src": self.required_scripts[self.script_count], "defer": None}
            ):
                raise ValueError("Unexpected script tag in staged Testing page")
            self.script_count += 1
            self.in_script = True
            return
        if tag not in ALLOWED_TAGS or len(values) != len(attrs):
            raise ValueError(f"Unexpected tag or duplicate attribute in staged Testing page: <{tag}>")
        if "property" in values or (values.get("name") or "").lower().startswith(("og:", "twitter:")):
            attr_name = "property" if "property" in values else "name"
            key = values[attr_name] or ""
            prefix = "og:" if attr_name == "property" else "twitter:"
            if (
                tag != "meta"
                or not self.in_head
                or not key.startswith(prefix)
                or key in self.share_tags
                or set(values) != {attr_name, "content"}
            ):
                raise ValueError("Unexpected or duplicate share metadata in staged Testing page")
            self.share_tags[key] = values["content"] or ""
        if tag == "meta" and values.get("name") == "description":
            self.description = values.get("content") or ""
        for name, value in attrs:
            if name not in ALLOWED_ATTRS:
                raise ValueError(f"Unexpected attribute in staged Testing page: {name}")
            if name == "src" and (tag != "img" or value != "nebula.webp"):
                raise ValueError(f"Unexpected src in staged Testing page: {value}")
            if name == "href":
                if value == "../":
                    self.stable_link_seen = True
                allowed = tag == "a" and (value in self.allowed_links or (value or "").startswith("#"))
                if not allowed and (tag != "link" or values.get("rel") != "stylesheet" or value != "style.css"):
                    raise ValueError(f"Unexpected href in staged Testing page: {value}")
        if tag == "meta" and "http-equiv" in values:
            if (
                (values["http-equiv"] or "").lower() != "content-security-policy"
                or values.get("content") != self.policy
                or not self.in_head
                or self.policy_seen
            ):
                raise ValueError("Unexpected CSP meta tag in staged Testing page")
            self.policy_seen = True

    def handle_endtag(self, tag):
        if tag == "head":
            self.in_head = False
        if tag == "title":
            self.in_title = False
        if tag == "textarea":
            self.in_prompt = False
        if tag == "script":
            self.in_script = False

    def handle_data(self, data):
        if self.in_title:
            self.title += data
        if self.in_prompt:
            self.page_prompt += data
        if self.in_script and data.strip():
            raise ValueError("Unexpected inline script content in staged Testing page")

    def close(self):
        super().close()
        if not self.policy_seen or self.script_count != len(self.required_scripts):
            raise ValueError("Missing CSP or script mismatch in staged Testing page")
        if not self.banner_seen or not self.stable_link_seen:
            raise ValueError("Staged Testing page is missing preview banner or link back to stable site")
        if self.in_prompt or self.page_prompt != self.expected_prompt:
            raise ValueError("Staged Testing page prompt differs from staged install-prompt.txt")
        image = self.testing_root + "share-card.jpg"
        alt = self.share_tags.get("og:image:alt") or ""
        expected = {
            "og:type": "website",
            "og:site_name": "Star Code",
            "og:title": self.title,
            "og:description": self.description,
            "og:url": self.testing_root + ("code.html" if self.reader else ""),
            "og:image": image,
            "og:image:type": "image/jpeg",
            "og:image:width": "1200",
            "og:image:height": "630",
            "og:image:alt": alt,
            "twitter:card": "summary_large_image",
            "twitter:title": self.title,
            "twitter:description": self.description,
            "twitter:image": image,
            "twitter:image:alt": alt,
        }
        if self.share_tags != expected or "Testing preview" not in self.title:
            raise ValueError("Staged Testing share metadata mismatch")


def verify_staged_output(
    main_root: Path,
    testing_root_dir: Path | None,
    output_dir: Path,
    *,
    site_root: str,
    testing_segment: str,
    testing_url: str | None = None,
) -> dict:
    """Strictly verify the staged _site/ output before uploading to GitHub Pages."""
    ensure_unlinked(output_dir)
    main_docs = main_root / "docs"
    main_files = sorted(p.name for p in main_docs.iterdir())
    for name in main_files:
        if read_regular(output_dir / name) != read_regular(main_docs / name):
            raise ValueError(f"Staged root file differs from main/docs/{name}")

    summary: dict[str, object] = {
        "main_files": len(main_files),
        "testing_staged": False,
    }
    if testing_root_dir is None:
        return summary

    target_url = testing_url if testing_url is not None else f"{site_root}{testing_segment}/"
    staged_testing = output_dir / testing_segment
    ensure_unlinked(staged_testing)

    # Verify ZIP and code.js match Testing checkout byte-for-byte.
    src_zip = read_regular(testing_root_dir / "docs" / "star-code-beta.zip")
    dst_zip = read_regular(staged_testing / "star-code-beta.zip")
    if dst_zip != src_zip:
        raise ValueError("Staged Testing ZIP differs from Testing/docs/star-code-beta.zip")
    zip_sha = digest(dst_zip)
    zip_len = len(dst_zip)

    with ZipFile(io.BytesIO(dst_zip)) as archive:
        release_names = set(json.loads(archive.read("package-files.json").decode("utf-8")))

    code_js = read_regular(staged_testing / "code.js")
    if code_js != read_regular(testing_root_dir / "docs" / "code.js"):
        raise ValueError("Staged Testing code.js differs from Testing/docs/code.js")
    match = re.search(rb'const releaseDigest = "([a-f0-9]{64})";', code_js)
    if not match or match.group(1).decode("ascii") != zip_sha:
        raise ValueError("Staged Testing code.js releaseDigest does not match Testing ZIP")

    # Verify helper, recipe, prompt, and catalog pins match each other.
    helper_raw = read_regular(staged_testing / "install-star-code.py")
    helper_sha = digest(helper_raw)
    helper_len = len(helper_raw)
    helper_text = helper_raw.decode("utf-8")
    if f'ARCHIVE_URL = "{target_url}star-code-beta.zip"' not in helper_text:
        raise ValueError("Staged Testing helper ARCHIVE_URL mismatch")
    if f'ARCHIVE_SHA256 = "{zip_sha}"' not in helper_text or f"ARCHIVE_BYTES = {zip_len}" not in helper_text:
        raise ValueError("Staged Testing helper archive pin mismatch")

    recipe = json.loads(read_regular(staged_testing / "install.txt").decode("utf-8"))
    if recipe.get("helper") != {"url": target_url + "install-star-code.py", "sha256": helper_sha}:
        raise ValueError("Staged Testing install.txt helper block mismatch")
    if (
        recipe.get("package", {}).get("url") != target_url + "star-code-beta.zip"
        or recipe.get("package", {}).get("sha256") != zip_sha
        or recipe.get("package", {}).get("bytes") != zip_len
    ):
        raise ValueError("Staged Testing install.txt package block mismatch")
    command = recipe.get("command", "")
    if set(re.findall(r"https?://[\w.:/-]+", command, re.I)) != {target_url + "install-star-code.py"}:
        raise ValueError("Staged Testing install.txt command URL mismatch")
    if set(re.findall(r"\b[a-f0-9]{64}\b", command)) != {helper_sha}:
        raise ValueError("Staged Testing install.txt command SHA-256 mismatch")
    if f"len(data) != {helper_len}" not in command or f"response.read({helper_len + 1})" not in command:
        raise ValueError("Staged Testing install.txt command byte-length mismatch")

    prompt_text = read_regular(staged_testing / "install-prompt.txt").decode("utf-8")
    if f"{target_url}install.txt" not in prompt_text:
        raise ValueError("Staged Testing install-prompt.txt URL mismatch")

    catalog = json.loads(read_regular(staged_testing / "releases.json").decode("utf-8"))
    top = catalog["releases"][0]
    if top.get("url") != target_url + "star-code-beta.zip" or top.get("sha256") != zip_sha or top.get("bytes") != zip_len:
        raise ValueError("Staged Testing releases.json top entry mismatch")

    # Verify both HTML pages pass strict CSP, link, banner, and prompt parity checks.
    for filename, is_reader in (("index.html", False), ("code.html", True)):
        checker = StagedPageCheck(
            reader=is_reader,
            testing_root=target_url,
            expected_prompt=None if is_reader else prompt_text,
            release_names=release_names,
        )
        checker.feed(read_regular(staged_testing / filename).decode("utf-8"))
        checker.close()

    # Reject any symlinks anywhere inside the staged output.
    for current, dirs, files in os.walk(output_dir):
        base = Path(current)
        for name in (*dirs, *files):
            if (base / name).is_symlink():
                raise ValueError(f"Symlink found in staged output: {base / name}")

    summary.update(
        testing_staged=True,
        testing_version=recipe["package"].get("version"),
        testing_zip_sha256=zip_sha,
        testing_zip_bytes=zip_len,
        testing_helper_sha256=helper_sha,
        testing_helper_bytes=helper_len,
        testing_files=len(list(staged_testing.iterdir())),
    )
    return summary


def stage_site(
    main_root: Path,
    testing_root_dir: Path | None,
    output_dir: Path,
    *,
    site_root: str = SITE_ROOT,
    testing_segment: str = "testing",
    testing_url: str | None = None,
) -> dict:
    if not site_root.endswith("/"):
        site_root = site_root + "/"
    if not TESTING_SEGMENT.fullmatch(testing_segment):
        raise ValueError(f"Invalid testing path segment: {testing_segment!r}")
    target_url = testing_url if testing_url is not None else f"{site_root}{testing_segment}/"
    if not target_url.endswith("/"):
        target_url = target_url + "/"
    if not (
        target_url.startswith("https://")
        or target_url.startswith(("http://127.0.0.1:", "http://localhost:"))
    ):
        raise ValueError(f"Testing preview URL must use HTTPS (or loopback for local tests): {target_url!r}")
    ensure_unlinked(main_root)
    if testing_root_dir is not None:
        ensure_unlinked(testing_root_dir)
    if output_dir.exists():
        ensure_unlinked(output_dir)
        shutil.rmtree(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    copy_docs(main_root / "docs", output_dir, include_nojekyll=True)

    if testing_root_dir is not None:
        staged_testing = output_dir / testing_segment
        copy_docs(testing_root_dir / "docs", staged_testing, include_nojekyll=False)
        version, prompt_text, _, _ = stage_testing_installer(staged_testing, site_root, target_url)
        for filename, is_reader in (("index.html", False), ("code.html", True)):
            raw = read_regular(staged_testing / filename).decode("utf-8")
            rewritten = _rewrite_html_page(
                raw,
                reader=is_reader,
                version=version,
                site_root=site_root,
                testing_root=target_url,
                prompt_text=None if is_reader else prompt_text,
            )
            (staged_testing / filename).write_bytes(rewritten.encode("utf-8"))

    return verify_staged_output(
        main_root,
        testing_root_dir,
        output_dir,
        site_root=site_root,
        testing_segment=testing_segment,
        testing_url=target_url,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--main", type=Path, required=True, help="Verified main branch checkout")
    parser.add_argument("--testing", type=Path, default=None, help="Optional verified Testing branch checkout")
    parser.add_argument("--output", type=Path, required=True, help="Output directory for GitHub Pages artifact")
    parser.add_argument("--site-root", default=SITE_ROOT, help="Production site root URL")
    parser.add_argument("--testing-path", default="testing", help="Subdirectory name for Testing preview")
    parser.add_argument("--testing-url", default=None, help="Optional override base URL for Testing preview (HTTPS or loopback)")
    args = parser.parse_args(argv)
    try:
        summary = stage_site(
            args.main.resolve(),
            args.testing.resolve() if args.testing is not None else None,
            args.output.absolute(),
            site_root=args.site_root,
            testing_segment=args.testing_path,
            testing_url=args.testing_url,
        )
    except (OSError, ValueError, KeyError, json.JSONDecodeError) as exc:
        sys.stderr.write(f"Pages staging failed: {exc}\n")
        return 1
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
