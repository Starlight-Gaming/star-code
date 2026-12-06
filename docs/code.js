"use strict";

const releaseDigest = "ee1e6397744e7915b8e7eda0fd66cd60a2cba847ba8fdb2affc2f1d1a1c73e5c";
const defaultFile = "examples/count.py";
const decoder = new TextDecoder("utf-8", {fatal: true, ignoreBOM: true});
const filter = document.getElementById("file-filter");
const fileList = document.getElementById("file-list");
const filePath = document.getElementById("file-path");
const fileLink = document.getElementById("file-link");
const code = document.getElementById("code-lines");
const status = document.getElementById("reader-status");
const fileCount = document.getElementById("file-count");

let members;
let files = [];
let selected = "";
let displayed = "";
let revision = 0;
let lineCount = 0;
let highlighted = null;

async function loadRelease() {
    if (!globalThis.crypto?.subtle || !globalThis.DecompressionStream) {
        throw new Error("This browser cannot open the release ZIP here. Download the ZIP to read the files.");
    }
    try {
        new DecompressionStream("deflate-raw");
    } catch {
        throw new Error("This browser cannot unpack these files. Use an updated browser or download the ZIP.");
    }
    const response = await fetch("star-code-beta.zip", {mode: "same-origin", credentials: "omit", redirect: "error"});
    if (!response.ok) throw new Error("The release ZIP could not be loaded. Reload the page to try again.");
    const buffer = await response.arrayBuffer();
    const digest = new Uint8Array(await crypto.subtle.digest("SHA-256", buffer));
    const hex = Array.from(digest, byte => byte.toString(16).padStart(2, "0")).join("");
    if (hex !== releaseDigest) throw new Error("The ZIP does not match the verified release. Please reload the page.");

    // pack.py writes local headers with known sizes, then the central directory.
    // Only process the exact release verified above. This is not a general ZIP reader.
    const view = new DataView(buffer);
    const bytes = new Uint8Array(buffer);
    const entries = new Map();
    let offset = 0;
    while (view.getUint32(offset, true) === 0x04034b50) {
        const nameStart = offset + 30;
        const nameEnd = nameStart + view.getUint16(offset + 26, true);
        const dataStart = nameEnd + view.getUint16(offset + 28, true);
        const dataEnd = dataStart + view.getUint32(offset + 18, true);
        const name = decoder.decode(bytes.subarray(nameStart, nameEnd));
        entries.set(name, bytes.subarray(dataStart, dataEnd));
        offset = dataEnd;
    }
    return entries;
}

async function readMember(name) {
    const stream = new Blob([members.get(name)]).stream().pipeThrough(new DecompressionStream("deflate-raw"));
    return decoder.decode(await new Response(stream).arrayBuffer());
}

function fileUrl(path, line = 0) {
    const url = new URL("code.html", location.href);
    url.searchParams.set("file", path);
    if (line) url.hash = "L" + line;
    return url;
}

function markCurrentFile() {
    for (const link of fileList.querySelectorAll("a[data-file]")) {
        if (link.dataset.file === selected) {
            link.setAttribute("aria-current", "page");
            link.closest("details").open = true;
        } else {
            link.removeAttribute("aria-current");
        }
    }
}

function renderFiles() {
    const query = filter.value.trim().toLowerCase();
    const groups = new Map();
    let found = 0;
    for (const path of files) {
        if (!path.toLowerCase().includes(query)) continue;
        found++;
        const slash = path.indexOf("/");
        const group = slash < 0 ? "Project root" : path.slice(0, slash);
        if (!groups.has(group)) {
            const details = document.createElement("details");
            details.className = "file-group";
            details.open = Boolean(query) || group === "Project root";
            const summary = document.createElement("summary");
            summary.textContent = group;
            details.append(summary);
            groups.set(group, details);
        }
        const link = document.createElement("a");
        link.className = "file-entry";
        link.dataset.file = path;
        link.href = fileUrl(path);
        link.title = path;
        link.textContent = path.slice(slash + 1);
        groups.get(group).append(link);
    }
    fileList.replaceChildren(...groups.values());
    fileCount.textContent = query ? found + " of " + files.length + " files" : files.length + " files";
    if (!found) {
        const empty = document.createElement("p");
        empty.textContent = "No files match. Try another name or clear the search.";
        fileList.append(empty);
    }
    markCurrentFile();
}

function renderSource(source, path) {
    const lines = source.split("\n");
    if (lines[lines.length - 1] === "") lines.pop();
    const result = document.createDocumentFragment();
    lines.forEach((text, index) => {
        const line = index + 1;
        const row = document.createElement("span");
        row.className = "code-row";
        row.id = "L" + line;
        const gutter = document.createElement("a");
        gutter.className = "line-number";
        gutter.dataset.line = line;
        gutter.href = fileUrl(path, line);
        gutter.tabIndex = index === 0 ? 0 : -1;
        gutter.setAttribute("aria-label", "Link to line " + line);
        const content = document.createElement("span");
        content.className = "line-text";
        content.textContent = text;
        row.append(gutter, content);
        result.append(row);
        if (line < lines.length || source.endsWith("\n")) result.append("\n");
    });
    code.replaceChildren(result);
    highlighted = null;
    lineCount = lines.length;
    code.parentElement.scrollTop = 0;
    code.parentElement.scrollLeft = 0;
}

function syncLine() {
    if (!displayed) return;
    const hash = location.hash;
    const line = /^#L[1-9]\d*$/.test(hash) ? Number(hash.slice(2)) : 0;
    const row = line > 0 && line <= lineCount ? document.getElementById("L" + line) : null;
    if (highlighted) {
        highlighted.classList.remove("is-target");
        highlighted.firstElementChild.tabIndex = -1;
    }
    highlighted = row;
    if (code.firstElementChild) code.firstElementChild.firstElementChild.tabIndex = row ? -1 : 0;
    if (row) {
        row.classList.add("is-target");
        row.firstElementChild.tabIndex = 0;
        const pane = code.parentElement;
        const bounds = pane.getBoundingClientRect();
        const place = row.getBoundingClientRect();
        if (place.top < bounds.top || place.bottom > bounds.bottom) {
            pane.scrollTop += place.top - bounds.top - pane.clientHeight / 2 + place.height / 2;
        }
    }
    fileLink.href = fileUrl(displayed, row ? line : 0);
    status.textContent = hash.startsWith("#L") && !row ? "This file has no line at that link." :
        lineCount + (lineCount === 1 ? " line" : " lines") + (row ? " · Line " + line : "");
}

async function showSelection() {
    if (!files.length) return;
    const path = new URL(location.href).searchParams.get("file") ?? defaultFile;
    if (displayed === path && displayed) {
        syncLine();
        return;
    }
    const request = ++revision;
    selected = path;
    displayed = "";
    code.replaceChildren();
    fileLink.removeAttribute("href");
    markCurrentFile();
    if (!files.includes(path)) {
        filePath.textContent = "File unavailable";
        status.textContent = "This file is outside the release. Choose a file from the list.";
        return;
    }
    filePath.textContent = path;
    status.textContent = "Opening file…";
    try {
        const text = await readMember(path);
        if (request !== revision) return;
        renderSource(text, path);
        displayed = path;
        syncLine();
    } catch {
        if (request === revision) status.textContent = "This file could not be read. Download the release ZIP to open it.";
    }
}

function followLink(event) {
    const link = event.target.closest("a[data-file], a[data-line]");
    if (!link || event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    if (link.href !== location.href) history.pushState(null, "", link.href);
    showSelection();
}

fileList.addEventListener("click", followLink);
code.addEventListener("click", followLink);
code.addEventListener("keydown", event => {
    const link = event.target.closest("a[data-line]");
    if (!link || !["ArrowUp", "ArrowDown"].includes(event.key)) return;
    event.preventDefault();
    const next = Number(link.dataset.line) + (event.key === "ArrowUp" ? -1 : 1);
    const adjacent = document.getElementById("L" + next)?.firstElementChild;
    if (adjacent) adjacent.focus();
});
filter.addEventListener("input", renderFiles);
window.addEventListener("popstate", showSelection);
window.addEventListener("hashchange", syncLine);

async function start() {
    filter.disabled = true;
    fileLink.removeAttribute("href");
    try {
        members = await loadRelease();
        files = JSON.parse(await readMember("package-files.json"));
        renderFiles();
        filter.disabled = false;
        await showSelection();
    } catch (error) {
        filePath.textContent = "Source unavailable";
        status.textContent = error instanceof TypeError ?
            "The release ZIP could not be loaded. Reload the page or use the download." : error.message;
    }
}

start();
