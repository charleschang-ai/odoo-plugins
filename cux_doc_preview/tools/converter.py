"""Kind of a Word file, cleaning of Word web pages, conversion to PDF with LibreOffice."""
import logging
import os
import pathlib
import re
import shutil
import signal
import subprocess
import tempfile
import threading

from lxml import etree
from lxml import html as lxml_html

from .word_binary import CFB_SIGNATURE

_logger = logging.getLogger(__name__)

ZIP_SIGNATURE = b"PK\x03\x04"
# input file name suffix given to LibreOffice for each kind
SUFFIXES = {
    "docx": ".docx",
    "doc": ".doc",
    "rtf": ".rtf",
    "wordml": ".xml",
    "mht": ".mht",
    "html": ".html",
}
_SOFFICE_PATHS = {
    "nt": [
        r"C:\Program Files\LibreOffice\program\soffice.exe",
        r"C:\Program Files (x86)\LibreOffice\program\soffice.exe",
    ],
    "posix": [
        "/usr/bin/soffice",
        "/usr/lib/libreoffice/program/soffice",
        "/opt/libreoffice/program/soffice",
        "/Applications/LibreOffice.app/Contents/MacOS/soffice",
    ],
}
# at most this many conversions at the same time in one server process
_CONVERSIONS = threading.BoundedSemaphore(2)

_CHARSET = re.compile(rb"""charset\s*=\s*["']?([A-Za-z0-9._:-]+)""", re.IGNORECASE)
_GB_CHARSETS = {"gb2312", "gbk", "x-gbk", "gb_2312-80", "cp936", "euc-cn"}
_DROPPED_TAGS = {
    "script", "noscript", "iframe", "frame", "frameset", "object", "embed", "applet",
    "base", "form", "link", "meta", "title", "template",
}
_LINK_ATTRIBUTES = {"href", "xlink:href"}
_SOURCE_ATTRIBUTES = {"src", "action", "background", "lowsrc", "dynsrc", "poster", "srcset", "data"}
_SAFE_LINK = re.compile(r"^\s*(https?:|mailto:|#)", re.IGNORECASE)
# pictures are shown only when they are in the page: nothing is loaded from outside
_SAFE_SOURCE = re.compile(r"^\s*data:image/", re.IGNORECASE)


class ConversionError(Exception):
    """LibreOffice could not convert the file."""


def sniff(raw):
    """Kind of a Word file from its content (the name may lie: web pages and
    RTF files are often saved as ".doc").

    :return: "docx", "doc" (Word 97-2003 or WPS binary), "rtf", "html",
        "mht", "wordml" (Word 2003 XML) or "unknown"
    """
    head = bytes(raw[:4096])
    if head.startswith(ZIP_SIGNATURE):
        return "docx"
    if head.startswith(CFB_SIGNATURE):
        return "doc"
    text = head.lstrip(b"\xef\xbb\xbf \t\r\n")
    lower = text.lower()
    if lower.startswith(b"{\\rtf"):
        return "rtf"
    if lower.startswith(b"mime-version:") or b"multipart/related" in lower[:1024]:
        return "mht"
    if lower.startswith(b"<?xml") and b"<w:worddocument" in lower:
        return "wordml"
    if b"<html" in lower or b"<!doctype html" in lower or b"<body" in lower:
        return "html"
    return "unknown"


def decode_html(raw):
    """Text of a web page saved by Word or WPS (often in GB2312)."""
    raw = bytes(raw)
    if raw.startswith(b"\xef\xbb\xbf"):
        return raw[3:].decode("utf-8", "replace")
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16", "replace")
    encodings = []
    match = _CHARSET.search(raw[:4096])
    if match:
        name = match.group(1).decode("ascii", "ignore").lower()
        encodings.append("gb18030" if name in _GB_CHARSETS else name)
    encodings += ["utf-8", "gb18030"]
    for encoding in encodings:
        try:
            return raw.decode(encoding)
        except (LookupError, UnicodeDecodeError):
            continue
    return raw.decode("latin-1")


def clean_html(raw):
    """Styles and body of a web page saved as a Word file, without anything
    active (scripts, frames, forms, event handlers, links to other schemes
    than http(s), mailto and anchors).

    :return: dict with ``head`` (the ``<style>`` elements) and ``body`` (the
        content of the body)
    """
    text = decode_html(raw)
    text = re.sub(r"^\s*<\?xml[^>]*>", "", text)
    try:
        document = lxml_html.document_fromstring(text)
    except (etree.ParserError, ValueError):
        return {"head": "", "body": ""}
    for node in list(document.iter(etree.Comment, etree.ProcessingInstruction)):
        _drop(node)
    for element in list(document.iter()):
        if not isinstance(element.tag, str):
            continue
        tag = element.tag.lower().rsplit(":", 1)[-1]
        if tag in _DROPPED_TAGS:
            _drop(element)
            continue
        for name in list(element.attrib):
            lower = name.lower()
            if lower.startswith("on") or lower == "srcdoc":
                del element.attrib[name]
            elif lower in _LINK_ATTRIBUTES and not _SAFE_LINK.match(element.attrib[name]):
                del element.attrib[name]
            elif lower in _SOURCE_ATTRIBUTES and not _SAFE_SOURCE.match(element.attrib[name]):
                del element.attrib[name]
            elif lower == "style" and re.search(r"expression\s*\(|url\s*\(", element.attrib[name], re.I):
                element.attrib[name] = re.sub(r"(expression|url)\s*\([^)]*\)", "none", element.attrib[name],
                                              flags=re.I)
    styles = [
        lxml_html.tostring(style, encoding="unicode", method="html")
        for style in document.iter("style")
    ]
    body = document.find("body")
    if body is None:
        return {"head": "".join(styles), "body": ""}
    for style in list(body.iter("style")):
        _drop(style)
    parts = [body.text or ""]
    parts += [lxml_html.tostring(child, encoding="unicode", method="html") for child in body]
    return {"head": "".join(styles), "body": "".join(parts)}


def _drop(node):
    """Remove a node, keeping the text that follows it."""
    parent = node.getparent()
    if parent is None:
        return
    tail = node.tail
    previous = node.getprevious()
    parent.remove(node)
    if tail:
        if previous is not None:
            previous.tail = (previous.tail or "") + tail
        else:
            parent.text = (parent.text or "") + tail


def find_soffice(configured=None):
    """Path of the LibreOffice program, or None when it is not installed.

    :param configured: path set in the system parameter ``cux_doc_preview.soffice_path``
    """
    candidates = [configured] if configured else []
    candidates += [shutil.which("soffice"), shutil.which("libreoffice")]
    candidates += _SOFFICE_PATHS.get(os.name, [])
    for path in candidates:
        if path and os.path.isfile(path) and os.access(path, os.X_OK):
            return path
    if configured:
        _logger.warning("cux_doc_preview: LibreOffice not found at %s", configured)
    return None


def convert_to_pdf(soffice, content, suffix, timeout=60):
    """Convert a document to PDF with LibreOffice (headless).

    Each conversion uses its own temporary LibreOffice profile, so that
    conversions never wait on each other's profile lock nor on a LibreOffice
    opened on the desktop.

    :param str soffice: path of the LibreOffice program
    :param bytes content: the document
    :param str suffix: file name suffix that tells LibreOffice the format
    :param int timeout: seconds before LibreOffice is stopped
    :return: the PDF
    :raise ConversionError: when LibreOffice failed or took too long
    """
    if not _CONVERSIONS.acquire(timeout=timeout):
        raise ConversionError("too many conversions at the same time")
    try:
        with tempfile.TemporaryDirectory(prefix="cux_doc_preview_") as folder:
            source = os.path.join(folder, "document" + suffix)
            with open(source, "wb") as file:
                file.write(content)
            profile = pathlib.Path(folder, "profile").as_uri()
            command = [
                soffice, "--headless", "--invisible", "--nologo", "--nodefault", "--nolockcheck",
                "--norestore", f"-env:UserInstallation={profile}",
                "--convert-to", "pdf", "--outdir", folder, source,
            ]
            options = {}
            if os.name == "posix":
                options["start_new_session"] = True
            else:
                options["creationflags"] = (
                    subprocess.CREATE_NEW_PROCESS_GROUP | getattr(subprocess, "CREATE_NO_WINDOW", 0)
                )
            process = subprocess.Popen(
                command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, **options
            )
            try:
                out, err = process.communicate(timeout=timeout)
            except subprocess.TimeoutExpired:
                _kill_tree(process)
                process.communicate()
                raise ConversionError(f"LibreOffice did not finish within {timeout} seconds") from None
            target = os.path.join(folder, "document.pdf")
            if not os.path.isfile(target) or not os.path.getsize(target):
                message = (err or out or b"").decode("utf-8", "replace").strip()
                raise ConversionError(message[-500:] or f"LibreOffice exit code {process.returncode}")
            with open(target, "rb") as file:
                return file.read()
    finally:
        _CONVERSIONS.release()


def _kill_tree(process):
    """Stop LibreOffice and the processes it started (soffice.bin)."""
    try:
        if os.name == "posix":
            os.killpg(process.pid, signal.SIGKILL)
        else:
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(process.pid)],
                           capture_output=True, check=False)
    except OSError:
        process.kill()
