"""Audit a clean public checkout or exported Git tree using this trusted release checker."""

import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import re
import stat
import sys
import unicodedata
from html.parser import HTMLParser
from zipfile import BadZipFile, ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import pack


BUNDLE = "docs/star-code-beta.zip"
BUNDLE_SHA256 = "ee1e6397744e7915b8e7eda0fd66cd60a2cba847ba8fdb2affc2f1d1a1c73e5c"
HERO = "docs/nebula.webp"
HERO_SHA256 = "0a326a0f151651dc7fd26261d1f8ba0e5297d91b52c24ac465dd8118b1fcddcf"
SHARE_CARD = "docs/share-card.jpg"
SHARE_CARD_SHA256 = "b7f844c60150903390bcc836f555a378b452678707942e233c3218f4503c59f3"
READER_SCRIPT = "docs/code.js"
READER_SHA256 = "fe22ada3eda6d55af840170d8135f18d74ff5ef52a3b56e0c95f6679c9772bbb"
EXAMPLES_SCRIPT = "docs/examples.js"
EXAMPLES_SHA256 = "23cde8e25d6c1b119efa5445f2005e35748d00a027cd4fde82433fce66929cad"
INSTALL_SCRIPT = "docs/install.js"
INSTALL_HELPER = "docs/install-star-code.py"
INSTALL_RECIPE = "docs/install.txt"
INSTALL_PROMPT = "docs/install-prompt.txt"
RELEASES_CATALOG = "docs/releases.json"
INSTALL_SHA256 = {
    INSTALL_SCRIPT: "a32793dcd10dda33cad06f212bf67624745989f6111d63936c510224df724fe9",
    INSTALL_HELPER: "140af7d465286324547c2cdedfbe3a2b1abe59e50cce6351d0145c5f87a67cad",
    INSTALL_RECIPE: "ca3318c6dfa0e3c26fb1df2876dd990aa24f54ca9a37eabeebdff2484a746122",
    RELEASES_CATALOG: "f4203086010f85d128e8f2753ce20df80ab4b4ab2b11bebae3dc7087cb489fbb",
}
SITE_ROOT = "https://starlight-gaming.github.io/star-code/experimental/"
PROMPT_TEXT = (
    "Install Star Code EXPERIMENTAL (v0.4-experimental — unvalidated active development, not formally tested) "
    f"in this project using the opt-in Experimental setup at {SITE_ROOT}install.txt"
)
PUBLIC_FILES = {BUNDLE, HERO, SHARE_CARD, READER_SCRIPT, EXAMPLES_SCRIPT, "docs/.nojekyll", "docs/index.html", "docs/code.html",
                "docs/style.css", "tools/check_public.py", "tools/pack_manual.py",
                "tools/stage_testing_site.py", "tools/test_stage_testing_site.py",
                ".github/workflows/pages.yml",
                INSTALL_SCRIPT, INSTALL_HELPER, INSTALL_RECIPE, INSTALL_PROMPT, RELEASES_CATALOG}
REPOSITORY = "https://github.com/Starlight-Gaming/star-code"
EXPERIMENTAL_BRANCH = REPOSITORY + "/tree/Experimental"
SITE_LINKS = {REPOSITORY, EXPERIMENTAL_BRANCH, "../", "../testing/", "index.html", "star-code-beta.zip", "code.html"} | {
    f"code.html?file=adapters/{name}.md" for name in ("ANTIGRAVITY", "CHATGPT", "CLAUDE", "OPENCODE")
}
CSP = "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; base-uri 'none'; form-action 'none'"
READER_CSP = "default-src 'none'; script-src 'self'; connect-src 'self'; style-src 'self'; img-src 'self'; base-uri 'none'; form-action 'none'"
EXTRA_PRIVATE = re.compile(rb"(?i)(?:file:/{2}|/Volum[e]s/)[^\s\"')]+|github_pat_[a-z0-9_]{20,}|xox[baprs]-[\w-]{20,}")


def folded(text):
    return unicodedata.normalize("NFKC", text).casefold()


def check_text(name, data, private_terms):
    text = folded(data.decode("utf-8"))
    pack.inspect_text(name, data, ())
    if EXTRA_PRIVATE.search(data) or any(term in text for term in private_terms):
        raise ValueError(f"Privacy check failed in {name}")


class SiteCheck(HTMLParser):
    CDATA_CONTENT_ELEMENTS = HTMLParser.CDATA_CONTENT_ELEMENTS + ("textarea",)
    allowed_tags = set("html head meta title link body header nav a span div main section img h1 h2 h3 "
                       "p br figure figcaption strong small details summary pre code footer".split())
    allowed_attrs = set("alt aria-current aria-hidden aria-label aria-labelledby charset class content download "
                        "fetchpriority href http-equiv id lang name property rel src".split())

    def __init__(self, reader, release_names):
        super().__init__()
        self.policy = READER_CSP if reader else CSP
        self.reader = reader
        self.policy_seen = False
        self.script_count = 0
        self.manual_link_count = 0
        self.required_scripts = ["code.js"] if reader else ["install.js", "examples.js"]
        self.in_script = False
        self.in_head = False
        self.expected_prompt = None if reader else PROMPT_TEXT
        self.in_prompt = False
        self.page_prompt = None
        self.in_title = False
        self.title = ""
        self.description = ""
        self.share_tags = {}
        self.links = SITE_LINKS
        if reader:
            self.allowed_tags = self.allowed_tags | {"aside", "input", "label", "noscript"}
            self.allowed_attrs = self.allowed_attrs | set("aria-controls aria-current autocapitalize autocomplete for "
                                                         "placeholder role spellcheck tabindex type".split())
            self.links = SITE_LINKS | {
                "index.html", "index.html#first-chat", "index.html#roadmap",
                "index.html#efficiency", "index.html#maps", "index.html#verification", "index.html#setup",
            }
            self.links |= {f"code.html?file={name}" for name in release_names}
        else:
            self.allowed_tags = self.allowed_tags | {"article", "button", "dialog", "label", "li", "noscript", "textarea", "ul"}
            self.allowed_attrs = self.allowed_attrs | set("aria-controls aria-describedby draggable for hidden readonly role rows spellcheck tabindex type".split())
            self.links = SITE_LINKS | {"install-prompt.txt"} | {f"code.html?file={name}" for name in release_names}

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if tag == "head":
            self.in_head = True
        if tag == "title":
            self.in_title = True
        if tag not in {"html", "head", "meta"} and not self.policy_seen:
            raise ValueError("Content policy must be early in the document head")
        if self.in_prompt:
            raise ValueError("Unexpected markup in the install prompt")
        if values.get("id") == "install-prompt":
            if self.reader or tag != "textarea" or "readonly" not in values or self.page_prompt is not None:
                raise ValueError("Unexpected installation prompt element")
            self.in_prompt = True
            self.page_prompt = ""
        if tag == "script":
            if (self.script_count >= len(self.required_scripts) or len(attrs) != 2
                    or values != {"src": self.required_scripts[self.script_count], "defer": None}):
                raise ValueError("Unexpected script on the public page")
            self.script_count += 1
            self.in_script = True
            return
        if tag not in self.allowed_tags or len(values) != len(attrs):
            raise ValueError("Unexpected element or duplicate attribute on the public page")
        if "property" in values or (values.get("name") or "").lower().startswith(("og:", "twitter:")):
            attribute = "property" if "property" in values else "name"
            key = values[attribute] or ""
            prefix = "og:" if attribute == "property" else "twitter:"
            if (tag != "meta" or not self.in_head or not key.startswith(prefix) or key in self.share_tags
                    or set(values) != {attribute, "content"}):
                raise ValueError("Unexpected or duplicate shared-link metadata")
            self.share_tags[key] = values["content"]
        if tag == "meta" and values.get("name") == "description":
            self.description = values.get("content") or ""
        for name, value in attrs:
            if name not in self.allowed_attrs:
                raise ValueError("Unexpected active or network attribute on the public page")
            if name == "src" and (tag != "img" or value != "nebula.webp"):
                raise ValueError("Unexpected source on the public page")
            if name == "href":
                allowed = tag == "a" and (value in self.links or (value or "").startswith("#"))
                if not allowed and (tag != "link" or values.get("rel") != "stylesheet" or value != "style.css"):
                    raise ValueError("Unexpected link on the public page")
                if value == EXPERIMENTAL_BRANCH:
                    self.manual_link_count += 1
        if tag == "meta" and "http-equiv" in values:
            if ((values["http-equiv"] or "").lower() != "content-security-policy" or
                    values.get("content") != self.policy or not self.in_head or self.policy_seen):
                raise ValueError("Unexpected HTTP directive on the public page")
            self.policy_seen = True

    def handle_endtag(self, tag):
        if tag == "title":
            self.in_title = False
        if tag == "textarea":
            self.in_prompt = False
        if tag == "script":
            self.in_script = False
        if tag == "head":
            self.in_head = False

    def handle_data(self, data):
        if self.in_title:
            self.title += data
        if self.in_prompt:
            self.page_prompt += data
        if self.in_script and data.strip():
            raise ValueError("Unexpected inline script content")

    def close(self):
        super().close()
        if not self.policy_seen or self.script_count != len(self.required_scripts):
            raise ValueError("Missing content policy or incorrect script count on the public page")
        if not self.reader and self.manual_link_count < 1:
            raise ValueError("Experimental homepage must link to the GitHub Experimental branch")
        if self.in_prompt or self.page_prompt != self.expected_prompt:
            raise ValueError("Displayed prompt differs from the reviewed download")
        image = SITE_ROOT + "share-card.jpg"
        alt = self.share_tags.get("og:image:alt") or ""
        expected = {
            "og:type": "website", "og:site_name": "Star Code", "og:title": self.title,
            "og:description": self.description, "og:url": SITE_ROOT + ("code.html" if self.reader else ""),
            "og:image": image, "og:image:type": "image/jpeg", "og:image:width": "1200",
            "og:image:height": "630", "og:image:alt": alt, "twitter:card": "summary_large_image",
            "twitter:title": self.title, "twitter:description": self.description,
            "twitter:image": image, "twitter:image:alt": alt,
        }
        if (self.share_tags != expected or not all(value.strip() for value in (self.title, self.description, alt))
                or any("://" in value for value in (self.title, self.description, alt))):
            raise ValueError("Missing or incorrect shared-link metadata")


def regular(path):
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValueError("Public tree contains a linked or special file")
    return path.read_bytes()


def check_tree(root, expected):
    directories = {str(parent) for name in expected for parent in Path(name).parents}
    seen = set()

    def fail_walk(error):
        raise error

    for folder, children, files in os.walk(root, onerror=fail_walk):
        current = Path(folder)
        if current == root and ".git" in children:
            children.remove(".git")
        if current == root and ".git" in files and not (current / ".git").is_symlink():
            files = [f for f in files if f != ".git"]
        for child in children:
            path = current / child
            if path.is_symlink() or path.relative_to(root).as_posix() not in directories:
                raise ValueError("Unexpected directory in public export")
        seen.update((current / name).relative_to(root).as_posix() for name in files)
    if seen != expected:
        raise ValueError("Public export has missing or extra files")


def audit(root, private_terms):
    if any(path.is_symlink() for path in (root, *root.parents, root / "docs")):
        raise ValueError("Choose an unlinked public export")
    blob = regular(root / BUNDLE)
    if hashlib.sha256(blob).hexdigest() != BUNDLE_SHA256:
        raise ValueError("Public download differs from the reviewed release")
    with ZipFile(io.BytesIO(blob)) as archive:
        names = json.loads(archive.read(pack.INDEX))
        expected = set(names) | PUBLIC_FILES
        check_tree(root, expected)
        for name in expected:
            check_text("public filename", name.encode(), private_terms)
        manifest = []
        for name in names:
            data = regular(root / name)
            if data != archive.read(name):
                raise ValueError(f"Source differs from the reviewed download in {name}")
            check_text(name, data, private_terms)
            manifest.append(f"{pack.digest(data)}  {name}\n")
        if set(archive.namelist()) != set(names) | {pack.CHECKSUMS} or archive.read(pack.CHECKSUMS) != "".join(manifest).encode():
            raise ValueError("Distribution membership or manifest mismatch")
    if regular(root / INSTALL_PROMPT) != PROMPT_TEXT.encode():
        raise ValueError("Downloadable prompt differs from the official install text")
    for name in PUBLIC_FILES - {HERO, BUNDLE, SHARE_CARD}:
        data = regular(root / name)
        check_text(name, data, private_terms)
        if name in {"docs/index.html", "docs/code.html"}:
            page = SiteCheck(reader=name == "docs/code.html", release_names=names)
            page.feed(data.decode())
            page.close()
        if name == EXAMPLES_SCRIPT and pack.digest(data) != EXAMPLES_SHA256:
            raise ValueError("Website demo script differs from the reviewed JavaScript")
        if name == READER_SCRIPT:
            if pack.digest(data) != READER_SHA256:
                raise ValueError("Source reader script differs from the reviewed JavaScript")
            match = re.search(rb'const releaseDigest = "([a-f0-9]{64})";', data)
            if not match or match.group(1).decode("ascii") != BUNDLE_SHA256:
                raise ValueError("Source reader releaseDigest does not match BUNDLE_SHA256")
        if name in INSTALL_SHA256 and pack.digest(data) != INSTALL_SHA256[name]:
            raise ValueError(f"Installer asset differs from its reviewed version in {name}")
        if name == INSTALL_RECIPE:
            recipe = json.loads(data)
            helper = {"url": SITE_ROOT + "install-star-code.py", "sha256": INSTALL_SHA256[INSTALL_HELPER]}
            package = {"url": SITE_ROOT + "star-code-beta.zip", "sha256": BUNDLE_SHA256,
                       "version": "v0.4-experimental", "bytes": len(blob)}
            if recipe.get("helper") != helper or recipe.get("package") != package:
                raise ValueError("Install recipe must pin the Experimental helper and reviewed archive")
            command = recipe.get("command", "")
            if (set(re.findall(r"https?://[\w./-]+", command, re.I)) != {helper["url"]} or
                    set(re.findall(r"\b[a-f0-9]{64}\b", command)) != {helper["sha256"]}):
                raise ValueError("Install command must use the reviewed helper URL and digest")
        if name == RELEASES_CATALOG:
            catalog = json.loads(data)
            if catalog.get("format") != 1 or catalog.get("latest") != "v0.4-experimental" or not catalog.get("releases"):
                raise ValueError("Release catalog must advertise the Experimental v0.4 build")
            top = catalog["releases"][0]
            if (top.get("display_version") != "v0.4-experimental" or top.get("tag") != "v0.4.0-experimental.1"
                    or top.get("version") != "0.4.0-experimental.1" or top.get("channel") != "experimental"
                    or top.get("url") != SITE_ROOT + "star-code-beta.zip"
                    or top.get("sha256") != BUNDLE_SHA256 or top.get("bytes") != len(blob)):
                raise ValueError("Release catalog top entry must pin the Experimental archive")
        if name == "docs/style.css":
            styles = data.replace(b'url("nebula.webp")', b"")
            if re.search(rb"(?i)@import|(?:url|image(?:-set)?|src)\s*\(|\\", styles):
                raise ValueError("Unexpected resource or escape in the public stylesheet")
        if name == "docs/.nojekyll" and data:
            raise ValueError("Static site marker must be empty")
    art = regular(root / HERO)
    chunk_size = int.from_bytes(art[16:20], "little")
    if (art[:4] != b"RIFF" or art[8:16] != b"WEBPVP8 " or int.from_bytes(art[4:8], "little") + 8 != len(art)
            or 20 + chunk_size + chunk_size % 2 != len(art) or hashlib.sha256(art).hexdigest() != HERO_SHA256):
        raise ValueError("Hero art differs from the visually reviewed metadata-free WebP")
    card = regular(root / SHARE_CARD)
    if not card.startswith(b"\xff\xd8") or not card.endswith(b"\xff\xd9") or pack.digest(card) != SHARE_CARD_SHA256:
        raise ValueError("Share image differs from the reviewed 1200 by 630 JPEG")
    return len(expected)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("export", type=Path, help="A clean public tree. Git metadata is checked separately.")
    parser.add_argument("--private-terms-stdin", action="store_true", help="One private term per line; matches are never echoed.")
    args = parser.parse_args()
    terms = tuple(folded(line.strip()) for line in sys.stdin if line.strip()) if args.private_terms_stdin else ()
    try:
        count = audit(args.export.absolute(), terms)
    except (OSError, UnicodeError, ValueError, BadZipFile) as error:
        if isinstance(error, (OSError, UnicodeError)):
            sys.exit("Public audit failed while reading the export")
        sys.exit(str(error))
    print(f"Verified {count} public files, the release archive and the static site.")


if __name__ == "__main__":
    main()
