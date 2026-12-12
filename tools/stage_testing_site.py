"""Stage Stable (main), Testing, and Experimental docs trees into one verified GitHub Pages output."""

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
TESTING_BRANCH_URL = REPOSITORY + "/tree/Testing"
EXPERIMENTAL_BRANCH_URL = REPOSITORY + "/tree/Experimental"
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
PATH_SEGMENT = re.compile(r"^[a-z0-9-]+$")
MANUAL_LINK_RE = re.compile(
    r'<a class="button" href="https://github\.com/Starlight-Gaming/star-code/releases/tag/[^"]+">[^<]+</a>'
)
CHANNEL_BAR_RE = re.compile(
    r'<nav class="channel-bar[^"]*" aria-label="Release channels">.*?</nav>',
    re.S,
)
PROMPT_TEXTAREA_RE = re.compile(
    r'(<textarea id="install-prompt" readonly rows="3" spellcheck="false">)(.*?)(</textarea>)',
    re.S,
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


def _channel_bar_html(
    channel: str,
    *,
    testing_segment: str,
    experimental_segment: str,
) -> str:
    if channel == "stable":
        links = (
            '<a class="channel-pill is-active" href="index.html" aria-current="page">Stable</a>\n'
            f'        <a class="channel-pill" href="{testing_segment}/">Testing</a>\n'
            f'        <a class="channel-pill" href="{experimental_segment}/">Experimental</a>'
        )
        note = (
            "<strong>Stable (recommended):</strong> approved, verified releases. "
            f'<a href="{testing_segment}/">Testing</a> holds release candidates under audit; '
            f'<a href="{experimental_segment}/">Experimental</a> holds active development not yet in formal testing.'
        )
        cls = "channel-bar channel-stable"
    elif channel == "testing":
        links = (
            '<a class="channel-pill" href="../">Stable</a>\n'
            '        <a class="channel-pill is-active" href="index.html" aria-current="page">Testing</a>\n'
            f'        <a class="channel-pill" href="../{experimental_segment}/">Experimental</a>'
        )
        note = (
            "<strong>Testing (release candidate):</strong> undergoing active testing and independent audits. "
            'Switch to <a href="../">Stable</a> for recommended releases, or '
            f'<a href="../{experimental_segment}/">Experimental</a> for active development.'
        )
        cls = "channel-bar channel-testing"
    elif channel == "experimental":
        links = (
            '<a class="channel-pill" href="../">Stable</a>\n'
            f'        <a class="channel-pill" href="../{testing_segment}/">Testing</a>\n'
            '        <a class="channel-pill is-active" href="index.html" aria-current="page">Experimental</a>'
        )
        note = (
            "<strong>Experimental (active development):</strong> not yet in formal testing or independent audit. "
            'Switch to <a href="../">Stable</a> for recommended releases, or '
            f'<a href="../{testing_segment}/">Testing</a> for audited release candidates.'
        )
        cls = "channel-bar channel-experimental"
    else:
        raise ValueError(f"Unknown channel: {channel!r}")

    return (
        f'<nav class="{cls}" aria-label="Release channels">\n'
        '    <div class="shell channel-bar-inner">\n'
        '      <div class="channel-links">\n'
        f"        {links}\n"
        "      </div>\n"
        f'      <p class="channel-note">{note}</p>\n'
        "    </div>\n"
        "  </nav>"
    )


def _detect_source_root(helper_text: str, site_root: str, channel_segment: str) -> str:
    candidates = [f"{site_root}{channel_segment}/", site_root]
    for candidate in candidates:
        if f'ARCHIVE_URL = "{candidate}star-code-beta.zip"' in helper_text:
            return candidate
    raise ValueError(
        f"Could not locate expected ARCHIVE_URL prefix ({site_root} or {site_root}{channel_segment}/) in install-star-code.py"
    )


def stage_channel_installer(
    channel_dir: Path,
    *,
    channel: str,
    site_root: str,
    channel_segment: str,
    target_url: str,
) -> tuple[str, str, str, int]:
    """Rewrite staged channel install assets with verified channel-specific SHA-256 hashes."""
    bundle_bytes = read_regular(channel_dir / "star-code-beta.zip")
    bundle_sha = digest(bundle_bytes)
    bundle_len = len(bundle_bytes)

    helper_raw = read_regular(channel_dir / "install-star-code.py")
    old_helper_len = len(helper_raw)
    old_helper_sha = digest(helper_raw)
    helper_text = helper_raw.decode("utf-8")
    source_root = _detect_source_root(helper_text, site_root, channel_segment)

    helper_text = replace_once(
        helper_text,
        f'ARCHIVE_URL = "{source_root}star-code-beta.zip"',
        f'ARCHIVE_URL = "{target_url}star-code-beta.zip"',
        "ARCHIVE_URL in install-star-code.py",
    )
    if f'ARCHIVE_SHA256 = "{bundle_sha}"' not in helper_text:
        raise ValueError(f"{channel} install-star-code.py ARCHIVE_SHA256 does not match ZIP")
    if f"ARCHIVE_BYTES = {bundle_len}" not in helper_text:
        raise ValueError(f"{channel} install-star-code.py ARCHIVE_BYTES does not match ZIP")
    new_helper_raw = helper_text.encode("utf-8")
    new_helper_len = len(new_helper_raw)
    new_helper_sha = digest(new_helper_raw)
    (channel_dir / "install-star-code.py").write_bytes(new_helper_raw)

    recipe = json.loads(read_regular(channel_dir / "install.txt").decode("utf-8"))
    package = recipe.get("package") or {}
    helper = recipe.get("helper") or {}
    if package.get("sha256") != bundle_sha or package.get("bytes") != bundle_len:
        raise ValueError(f"{channel} install.txt package pin does not match ZIP")
    if helper.get("sha256") != old_helper_sha:
        raise ValueError(f"{channel} install.txt helper pin does not match original helper")
    version = str(package.get("version") or channel.title())
    package["url"] = target_url + "star-code-beta.zip"
    helper["url"] = target_url + "install-star-code.py"
    helper["sha256"] = new_helper_sha

    command = str(recipe.get("command") or "")
    command = replace_once(
        command,
        f"url = '{source_root}install-star-code.py'",
        f"url = '{target_url}install-star-code.py'",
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
    (channel_dir / "install.txt").write_bytes((json.dumps(recipe, indent=2) + "\n").encode("utf-8"))

    if channel == "testing":
        prompt_text = (
            f"Install Star Code ({version} Testing preview) in this project using the Testing setup at "
            f"{target_url}install.txt"
        )
    elif channel == "experimental":
        prompt_text = (
            f"Install Star Code EXPERIMENTAL ({version} — unvalidated active development, not formally tested) "
            f"for every project (a global install) using the opt-in Experimental setup at {target_url}install.txt"
        )
    else:
        raise ValueError(f"Unsupported staged channel: {channel!r}")
    (channel_dir / "install-prompt.txt").write_bytes(prompt_text.encode("utf-8"))

    catalog = json.loads(read_regular(channel_dir / "releases.json").decode("utf-8"))
    releases = catalog.get("releases")
    if not isinstance(releases, list) or not releases:
        raise ValueError(f"{channel} releases.json has no releases")
    top = releases[0]
    if top.get("sha256") != bundle_sha or top.get("bytes") != bundle_len:
        raise ValueError(f"{channel} releases.json top entry does not match ZIP")
    top["url"] = target_url + "star-code-beta.zip"
    top["channel"] = "experimental" if channel == "experimental" else "prerelease"
    (channel_dir / "releases.json").write_bytes((json.dumps(catalog, indent=2) + "\n").encode("utf-8"))

    return version, prompt_text, new_helper_sha, new_helper_len


def _rewrite_channel_html(
    raw_html: str,
    *,
    channel: str,
    reader: bool,
    version: str,
    site_root: str,
    target_url: str,
    testing_segment: str,
    experimental_segment: str,
    prompt_text: str | None,
) -> str:
    page = raw_html
    suffix = "code.html" if reader else ""
    channel_segment = testing_segment if channel == "testing" else experimental_segment

    # Update title and social metadata for the channel URL.
    title_match = re.search(r"<title>([^<]+)</title>", page)
    if not title_match:
        raise ValueError("Missing <title> in HTML page")
    old_title = title_match.group(1)
    title_marker = "Testing preview" if channel == "testing" else "Experimental"
    if title_marker not in old_title:
        new_title = f"{old_title} · {title_marker}"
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

    # Rewrite og:url, og:image, and twitter:image from either site_root or site_root + channel_segment/.
    source_meta_root = None
    for candidate in (f"{site_root}{channel_segment}/", site_root):
        if f'<meta property="og:url" content="{candidate}{suffix}">' in page:
            source_meta_root = candidate
            break
    if source_meta_root is None:
        raise ValueError(f"Could not find og:url matching {site_root}{suffix} in {channel} HTML")
    page = replace_once(
        page,
        f'<meta property="og:url" content="{source_meta_root}{suffix}">',
        f'<meta property="og:url" content="{target_url}{suffix}">',
        "og:url",
    )
    page = replace_once(
        page,
        f'<meta property="og:image" content="{source_meta_root}share-card.jpg">',
        f'<meta property="og:image" content="{target_url}share-card.jpg">',
        "og:image",
    )
    page = replace_once(
        page,
        f'<meta name="twitter:image" content="{source_meta_root}share-card.jpg">',
        f'<meta name="twitter:image" content="{target_url}share-card.jpg">',
        "twitter:image",
    )

    # Remove any legacy single-link nav-testing anchor if an older checkout still contains it.
    page = page.replace('\n        <a class="nav-testing" href="testing/">Testing</a>', "")

    # Ensure consistent three-channel navigation bar (Stable / Testing / Experimental).
    new_bar = _channel_bar_html(
        channel,
        testing_segment=testing_segment,
        experimental_segment=experimental_segment,
    )
    if CHANNEL_BAR_RE.search(page):
        page, count = CHANNEL_BAR_RE.subn(new_bar, page)
        if count != 1:
            raise ValueError(f"Expected 1 channel-bar block, found {count}")
    else:
        page = replace_once(page, "</header>", "</header>\n  " + new_bar, "</header>")

    # Ensure prominent channel status banner exists directly below the channel bar.
    safe_version = html.escape(version, quote=True)
    if channel == "testing" and 'class="preview-banner' not in page:
        banner = (
            '\n  <div class="preview-banner preview-banner-testing" role="region" aria-label="Testing branch preview">\n'
            '    <div class="shell preview-banner-inner">\n'
            f'      <p><strong>Testing branch preview</strong> · Release candidate ({safe_version}) '
            'from the <code>Testing</code> branch, undergoing active testing and independent audits.</p>\n'
            '      <a href="../">Back to Stable <span aria-hidden="true">→</span></a>\n'
            "    </div>\n"
            "  </div>"
        )
        page = replace_once(page, new_bar, new_bar + banner, "channel bar for testing banner")
    elif channel == "experimental" and 'class="preview-banner preview-banner-experimental"' not in page:
        banner = (
            '\n  <div class="preview-banner preview-banner-experimental" role="region" aria-label="Experimental channel notice">\n'
            '    <div class="shell preview-banner-inner">\n'
            f'      <p><strong>EXPERIMENTAL — Active Development</strong> · Pre-testing build ({safe_version}) '
            'from the <code>Experimental</code> branch. Not yet formally tested or independently audited; local checks do not change channel status.</p>\n'
            f'      <span class="banner-actions"><a href="../{testing_segment}/">Go to Testing</a> · '
            '<a href="../">Back to Stable <span aria-hidden="true">→</span></a></span>\n'
            "    </div>\n"
            "  </div>"
        )
        page = replace_once(page, new_bar, new_bar + banner, "channel bar for experimental banner")

    if not reader:
        if prompt_text is None:
            raise ValueError(f"Missing prompt text for {channel} index.html")
        updated_prompt, pcount = PROMPT_TEXTAREA_RE.subn(
            lambda m: f"{m.group(1)}{html.escape(prompt_text, quote=False)}{m.group(3)}",
            page,
        )
        if pcount != 1:
            raise ValueError(f"Expected 1 #install-prompt textarea in {channel} index.html, found {pcount}")
        page = updated_prompt

        if MANUAL_LINK_RE.search(page):
            label = "Download Experimental ZIP" if channel == "experimental" else "Download Testing ZIP"
            page, _ = MANUAL_LINK_RE.subn(
                f'<a class="button" href="star-code-beta.zip" download>{label}</a>',
                page,
            )

    return page


class StagedPageCheck(HTMLParser):
    CDATA_CONTENT_ELEMENTS = HTMLParser.CDATA_CONTENT_ELEMENTS + ("textarea",)

    def __init__(
        self,
        *,
        channel: str,
        reader: bool,
        target_url: str,
        expected_prompt: str | None,
        release_names: set[str],
        testing_segment: str,
        experimental_segment: str,
    ):
        super().__init__()
        self.channel = channel
        self.reader = reader
        self.target_url = target_url
        self.expected_prompt = expected_prompt
        self.policy = READER_CSP if reader else CSP
        self.policy_seen = False
        self.in_head = False
        self.in_title = False
        self.in_prompt = False
        self.in_script = False
        self.in_channel_pill = False
        self.current_pill_text = ""
        self.channel_pills: list[tuple[str, str]] = []
        self.title = ""
        self.description = ""
        self.page_prompt = None
        self.share_tags: dict[str, str] = {}
        self.script_count = 0
        self.required_scripts = ["code.js"] if reader else ["install.js", "examples.js"]
        self.banner_seen = False
        self.experimental_banner_seen = False
        self.branch_link_seen = False

        base_links = {
            REPOSITORY,
            TESTING_BRANCH_URL,
            EXPERIMENTAL_BRANCH_URL,
            "../",
            f"../{testing_segment}/",
            f"../{experimental_segment}/",
            "index.html",
            "star-code-beta.zip",
            "code.html",
            *(f"code.html?file=adapters/{name}.md" for name in ("ANTIGRAVITY", "CHATGPT", "CLAUDE", "OPENCODE")),
            *(f"code.html?file={name}" for name in release_names),
        }
        if reader:
            base_links |= {
                "index.html#first-chat",
                "index.html#privacy",
                "index.html#maps",
                "index.html#roadmap",
                "index.html#efficiency",
                "index.html#verification",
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
        cls = values.get("class") or ""
        if "preview-banner" in cls.split():
            self.banner_seen = True
        if "preview-banner-experimental" in cls.split():
            self.experimental_banner_seen = True
        if tag == "a" and "channel-pill" in cls.split():
            self.in_channel_pill = True
            self.current_pill_text = ""
            self._current_pill_href = values.get("href") or ""
        if values.get("id") == "install-prompt":
            if self.reader or tag != "textarea" or "readonly" not in values or self.page_prompt is not None:
                raise ValueError(f"Unexpected install prompt element in staged {self.channel} page")
            self.in_prompt = True
            self.page_prompt = ""
        if tag == "script":
            if (
                self.script_count >= len(self.required_scripts)
                or len(attrs) != 2
                or values != {"src": self.required_scripts[self.script_count], "defer": None}
            ):
                raise ValueError(f"Unexpected script tag in staged {self.channel} page")
            self.script_count += 1
            self.in_script = True
            return
        if tag not in ALLOWED_TAGS or len(values) != len(attrs):
            raise ValueError(f"Unexpected tag or duplicate attribute in staged {self.channel} page: <{tag}>")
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
                raise ValueError(f"Unexpected or duplicate share metadata in staged {self.channel} page")
            self.share_tags[key] = values["content"] or ""
        if tag == "meta" and values.get("name") == "description":
            self.description = values.get("content") or ""
        for name, value in attrs:
            if name not in ALLOWED_ATTRS:
                raise ValueError(f"Unexpected attribute in staged {self.channel} page: {name}")
            if name == "src" and (tag != "img" or value != "nebula.webp"):
                raise ValueError(f"Unexpected src in staged {self.channel} page: {value}")
            if name == "href":
                if value == EXPERIMENTAL_BRANCH_URL:
                    self.branch_link_seen = True
                allowed = tag == "a" and (value in self.allowed_links or (value or "").startswith("#"))
                if not allowed and (tag != "link" or values.get("rel") != "stylesheet" or value != "style.css"):
                    raise ValueError(f"Unexpected href in staged {self.channel} page: {value}")
        if tag == "meta" and "http-equiv" in values:
            if (
                (values["http-equiv"] or "").lower() != "content-security-policy"
                or values.get("content") != self.policy
                or not self.in_head
                or self.policy_seen
            ):
                raise ValueError(f"Unexpected CSP meta tag in staged {self.channel} page")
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
        if tag == "a" and self.in_channel_pill:
            self.channel_pills.append((self.current_pill_text.strip(), self._current_pill_href))
            self.in_channel_pill = False

    def handle_data(self, data):
        if self.in_title:
            self.title += data
        if self.in_prompt:
            self.page_prompt += data
        if self.in_channel_pill:
            self.current_pill_text += data
        if self.in_script and data.strip():
            raise ValueError(f"Unexpected inline script content in staged {self.channel} page")

    def close(self):
        super().close()
        if not self.policy_seen or self.script_count != len(self.required_scripts):
            raise ValueError(f"Missing CSP or script mismatch in staged {self.channel} page")
        if [label for label, _ in self.channel_pills] != ["Stable", "Testing", "Experimental"]:
            raise ValueError(
                f"Staged {self.channel} page must show Stable, Testing, Experimental links; got {self.channel_pills}"
            )
        if not self.banner_seen:
            raise ValueError(f"Staged {self.channel} page is missing status banner")
        if self.channel == "experimental" and not self.experimental_banner_seen:
            raise ValueError("Staged experimental page is missing EXPERIMENTAL status banner")
        if self.channel == "experimental" and not self.reader and not self.branch_link_seen:
            raise ValueError("Staged experimental homepage is missing GitHub Experimental branch link")
        if self.in_prompt or self.page_prompt != self.expected_prompt:
            raise ValueError(f"Staged {self.channel} page prompt differs from staged install-prompt.txt")
        image = self.target_url + "share-card.jpg"
        alt = self.share_tags.get("og:image:alt") or ""
        expected = {
            "og:type": "website",
            "og:site_name": "Star Code",
            "og:title": self.title,
            "og:description": self.description,
            "og:url": self.target_url + ("code.html" if self.reader else ""),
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
        marker = "Testing preview" if self.channel == "testing" else "Experimental"
        if self.share_tags != expected or marker not in self.title:
            raise ValueError(f"Staged {self.channel} share metadata mismatch")


def _verify_staged_channel(
    source_root_dir: Path,
    staged_dir: Path,
    *,
    channel: str,
    target_url: str,
    testing_segment: str,
    experimental_segment: str,
) -> dict:
    ensure_unlinked(staged_dir)
    src_zip = read_regular(source_root_dir / "docs" / "star-code-beta.zip")
    dst_zip = read_regular(staged_dir / "star-code-beta.zip")
    if dst_zip != src_zip:
        raise ValueError(f"Staged {channel} ZIP differs from source docs/star-code-beta.zip")
    zip_sha = digest(dst_zip)
    zip_len = len(dst_zip)

    with ZipFile(io.BytesIO(dst_zip)) as archive:
        release_names = set(json.loads(archive.read("package-files.json").decode("utf-8")))

    code_js = read_regular(staged_dir / "code.js")
    if code_js != read_regular(source_root_dir / "docs" / "code.js"):
        raise ValueError(f"Staged {channel} code.js differs from source docs/code.js")
    match = re.search(rb'const releaseDigest = "([a-f0-9]{64})";', code_js)
    if not match or match.group(1).decode("ascii") != zip_sha:
        raise ValueError(f"Staged {channel} code.js releaseDigest does not match ZIP")

    helper_raw = read_regular(staged_dir / "install-star-code.py")
    helper_sha = digest(helper_raw)
    helper_len = len(helper_raw)
    helper_text = helper_raw.decode("utf-8")
    if f'ARCHIVE_URL = "{target_url}star-code-beta.zip"' not in helper_text:
        raise ValueError(f"Staged {channel} helper ARCHIVE_URL mismatch")
    if f'ARCHIVE_SHA256 = "{zip_sha}"' not in helper_text or f"ARCHIVE_BYTES = {zip_len}" not in helper_text:
        raise ValueError(f"Staged {channel} helper archive pin mismatch")

    recipe = json.loads(read_regular(staged_dir / "install.txt").decode("utf-8"))
    if recipe.get("helper") != {"url": target_url + "install-star-code.py", "sha256": helper_sha}:
        raise ValueError(f"Staged {channel} install.txt helper block mismatch")
    if (
        recipe.get("package", {}).get("url") != target_url + "star-code-beta.zip"
        or recipe.get("package", {}).get("sha256") != zip_sha
        or recipe.get("package", {}).get("bytes") != zip_len
    ):
        raise ValueError(f"Staged {channel} install.txt package block mismatch")
    command = recipe.get("command", "")
    if set(re.findall(r"https?://[\w.:/-]+", command, re.I)) != {target_url + "install-star-code.py"}:
        raise ValueError(f"Staged {channel} install.txt command URL mismatch")
    if set(re.findall(r"\b[a-f0-9]{64}\b", command)) != {helper_sha}:
        raise ValueError(f"Staged {channel} install.txt command SHA-256 mismatch")
    if f"len(data) != {helper_len}" not in command or f"response.read({helper_len + 1})" not in command:
        raise ValueError(f"Staged {channel} install.txt command byte-length mismatch")

    prompt_text = read_regular(staged_dir / "install-prompt.txt").decode("utf-8")
    if f"{target_url}install.txt" not in prompt_text:
        raise ValueError(f"Staged {channel} install-prompt.txt URL mismatch")
    if channel == "experimental" and "EXPERIMENTAL" not in prompt_text:
        raise ValueError("Staged experimental install-prompt.txt must clearly mark EXPERIMENTAL")

    catalog = json.loads(read_regular(staged_dir / "releases.json").decode("utf-8"))
    top = catalog["releases"][0]
    expected_catalog_channel = "experimental" if channel == "experimental" else "prerelease"
    if (
        top.get("url") != target_url + "star-code-beta.zip"
        or top.get("sha256") != zip_sha
        or top.get("bytes") != zip_len
        or top.get("channel") != expected_catalog_channel
    ):
        raise ValueError(f"Staged {channel} releases.json top entry mismatch")

    for filename, is_reader in (("index.html", False), ("code.html", True)):
        checker = StagedPageCheck(
            channel=channel,
            reader=is_reader,
            target_url=target_url,
            expected_prompt=None if is_reader else prompt_text,
            release_names=release_names,
            testing_segment=testing_segment,
            experimental_segment=experimental_segment,
        )
        checker.feed(read_regular(staged_dir / filename).decode("utf-8"))
        checker.close()

    return {
        "version": recipe["package"].get("version"),
        "zip_sha256": zip_sha,
        "zip_bytes": zip_len,
        "helper_sha256": helper_sha,
        "helper_bytes": helper_len,
        "files": len(list(staged_dir.iterdir())),
    }


def verify_staged_output(
    main_root: Path,
    testing_root_dir: Path | None,
    output_dir: Path,
    *,
    site_root: str = SITE_ROOT,
    testing_segment: str = "testing",
    testing_url: str | None = None,
    experimental_root_dir: Path | None = None,
    experimental_segment: str = "experimental",
    experimental_url: str | None = None,
) -> dict:
    """Strictly verify the staged _site/ output before uploading to GitHub Pages."""
    ensure_unlinked(output_dir)
    main_docs = main_root / "docs"
    main_files = sorted(p.name for p in main_docs.iterdir())
    for name in main_files:
        if read_regular(output_dir / name) != read_regular(main_docs / name):
            raise ValueError(f"Staged root file differs from main/docs/{name}")

    # Confirm Stable root keeps experimental builds out of default catalog/installers.
    root_catalog = json.loads(read_regular(output_dir / "releases.json").decode("utf-8"))
    for entry in root_catalog.get("releases", []):
        if entry.get("channel") == "experimental" or "/experimental/" in str(entry.get("url", "")):
            raise ValueError("Stable releases.json must not include experimental builds")

    summary: dict[str, object] = {
        "main_files": len(main_files),
        "main_zip_sha256": digest(read_regular(output_dir / "star-code-beta.zip")),
        "testing_staged": False,
        "experimental_staged": False,
    }

    if testing_root_dir is not None:
        target = testing_url if testing_url is not None else f"{site_root}{testing_segment}/"
        info = _verify_staged_channel(
            testing_root_dir,
            output_dir / testing_segment,
            channel="testing",
            target_url=target,
            testing_segment=testing_segment,
            experimental_segment=experimental_segment,
        )
        summary.update(
            testing_staged=True,
            testing_version=info["version"],
            testing_zip_sha256=info["zip_sha256"],
            testing_zip_bytes=info["zip_bytes"],
            testing_helper_sha256=info["helper_sha256"],
            testing_helper_bytes=info["helper_bytes"],
            testing_files=info["files"],
        )

    if experimental_root_dir is not None:
        target = experimental_url if experimental_url is not None else f"{site_root}{experimental_segment}/"
        info = _verify_staged_channel(
            experimental_root_dir,
            output_dir / experimental_segment,
            channel="experimental",
            target_url=target,
            testing_segment=testing_segment,
            experimental_segment=experimental_segment,
        )
        summary.update(
            experimental_staged=True,
            experimental_version=info["version"],
            experimental_zip_sha256=info["zip_sha256"],
            experimental_zip_bytes=info["zip_bytes"],
            experimental_helper_sha256=info["helper_sha256"],
            experimental_helper_bytes=info["helper_bytes"],
            experimental_files=info["files"],
        )

    for current, dirs, files in os.walk(output_dir):
        base = Path(current)
        for name in (*dirs, *files):
            if (base / name).is_symlink():
                raise ValueError(f"Symlink found in staged output: {base / name}")

    return summary


def _validate_target_url(url: str, label: str) -> str:
    if not url.endswith("/"):
        url = url + "/"
    if not (url.startswith("https://") or url.startswith(("http://127.0.0.1:", "http://localhost:"))):
        raise ValueError(f"{label} URL must use HTTPS (or loopback for local tests): {url!r}")
    return url


def stage_site(
    main_root: Path,
    testing_root_dir: Path | None,
    output_dir: Path,
    *,
    site_root: str = SITE_ROOT,
    testing_segment: str = "testing",
    testing_url: str | None = None,
    experimental_root_dir: Path | None = None,
    experimental_segment: str = "experimental",
    experimental_url: str | None = None,
) -> dict:
    if not site_root.endswith("/"):
        site_root = site_root + "/"
    for seg in (testing_segment, experimental_segment):
        if not PATH_SEGMENT.fullmatch(seg):
            raise ValueError(f"Invalid channel path segment: {seg!r}")
    if testing_segment == experimental_segment:
        raise ValueError("Testing and Experimental path segments must be distinct")

    resolved_testing_url = _validate_target_url(
        testing_url if testing_url is not None else f"{site_root}{testing_segment}/",
        "Testing preview",
    )
    resolved_experimental_url = _validate_target_url(
        experimental_url if experimental_url is not None else f"{site_root}{experimental_segment}/",
        "Experimental preview",
    )

    ensure_unlinked(main_root)
    if testing_root_dir is not None:
        ensure_unlinked(testing_root_dir)
    if experimental_root_dir is not None:
        ensure_unlinked(experimental_root_dir)
    if output_dir.exists():
        ensure_unlinked(output_dir)
        shutil.rmtree(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    copy_docs(main_root / "docs", output_dir, include_nojekyll=True)

    for channel, source_dir, segment, target_url in (
        ("testing", testing_root_dir, testing_segment, resolved_testing_url),
        ("experimental", experimental_root_dir, experimental_segment, resolved_experimental_url),
    ):
        if source_dir is None:
            continue
        staged_dir = output_dir / segment
        copy_docs(source_dir / "docs", staged_dir, include_nojekyll=False)
        version, prompt_text, _, _ = stage_channel_installer(
            staged_dir,
            channel=channel,
            site_root=site_root,
            channel_segment=segment,
            target_url=target_url,
        )
        for filename, is_reader in (("index.html", False), ("code.html", True)):
            raw = read_regular(staged_dir / filename).decode("utf-8")
            rewritten = _rewrite_channel_html(
                raw,
                channel=channel,
                reader=is_reader,
                version=version,
                site_root=site_root,
                target_url=target_url,
                testing_segment=testing_segment,
                experimental_segment=experimental_segment,
                prompt_text=None if is_reader else prompt_text,
            )
            (staged_dir / filename).write_bytes(rewritten.encode("utf-8"))

    return verify_staged_output(
        main_root,
        testing_root_dir,
        output_dir,
        site_root=site_root,
        testing_segment=testing_segment,
        testing_url=resolved_testing_url,
        experimental_root_dir=experimental_root_dir,
        experimental_segment=experimental_segment,
        experimental_url=resolved_experimental_url,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--main", type=Path, required=True, help="Verified main (Stable) branch checkout")
    parser.add_argument("--testing", type=Path, default=None, help="Optional verified Testing branch checkout")
    parser.add_argument("--experimental", type=Path, default=None, help="Optional verified Experimental branch checkout")
    parser.add_argument("--output", type=Path, required=True, help="Output directory for GitHub Pages artifact")
    parser.add_argument("--site-root", default=SITE_ROOT, help="Production site root URL")
    parser.add_argument("--testing-path", default="testing", help="Subdirectory name for Testing preview")
    parser.add_argument("--testing-url", default=None, help="Optional override base URL for Testing preview")
    parser.add_argument("--experimental-path", default="experimental", help="Subdirectory name for Experimental preview")
    parser.add_argument("--experimental-url", default=None, help="Optional override base URL for Experimental preview")
    args = parser.parse_args(argv)
    try:
        summary = stage_site(
            args.main.resolve(),
            args.testing.resolve() if args.testing is not None else None,
            args.output.absolute(),
            site_root=args.site_root,
            testing_segment=args.testing_path,
            testing_url=args.testing_url,
            experimental_root_dir=args.experimental.resolve() if args.experimental is not None else None,
            experimental_segment=args.experimental_path,
            experimental_url=args.experimental_url,
        )
    except (OSError, ValueError, KeyError, json.JSONDecodeError) as exc:
        sys.stderr.write(f"Pages staging failed: {exc}\n")
        return 1
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
