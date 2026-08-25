#!/usr/bin/env python3
"""Build a dependency-free local HTML preview of the Notion-ready BAM report."""

from __future__ import annotations

import argparse
import html
import re
from pathlib import Path


def inline(text: str) -> str:
    escaped = html.escape(text, quote=False)
    escaped = re.sub(r"`([^`]+)`", r"<code>\1</code>", escaped)
    escaped = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", escaped)
    escaped = re.sub(r"\[([^]]+)\]\(([^)]+)\)", r'<a href="\2">\1</a>', escaped)
    return escaped


def slug(text: str) -> str:
    value = re.sub(r"[^0-9A-Za-z가-힣]+", "-", text).strip("-").lower()
    return value or "section"


def is_table_separator(line: str) -> bool:
    cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
    return bool(cells) and all(re.fullmatch(r":?-{3,}:?", cell) for cell in cells)


def render(markdown: str) -> tuple[str, list[tuple[int, str, str]]]:
    lines = markdown.splitlines()
    out: list[str] = []
    toc: list[tuple[int, str, str]] = []
    paragraph: list[str] = []
    index = 0

    def flush_paragraph() -> None:
        if paragraph:
            out.append(f"<p>{inline(' '.join(item.strip() for item in paragraph))}</p>")
            paragraph.clear()

    while index < len(lines):
        line = lines[index]
        stripped = line.strip()
        if not stripped:
            flush_paragraph()
            index += 1
            continue
        heading = re.match(r"^(#{1,6})\s+(.+)$", stripped)
        if heading:
            flush_paragraph()
            level = len(heading.group(1))
            title = heading.group(2)
            identifier = slug(title)
            toc.append((level, title, identifier))
            out.append(f'<h{level} id="{identifier}">{inline(title)}</h{level}>')
            index += 1
            continue
        image_match = re.fullmatch(r"!\[([^]]*)\]\(([^)]+)\)", stripped)
        if image_match:
            flush_paragraph()
            out.append(f'<figure><img src="{html.escape(image_match.group(2))}" alt="{html.escape(image_match.group(1))}" loading="lazy"></figure>')
            index += 1
            continue
        if stripped.startswith("|") and index + 1 < len(lines) and is_table_separator(lines[index + 1]):
            flush_paragraph()
            headers = [cell.strip() for cell in stripped.strip("|").split("|")]
            index += 2
            body = []
            while index < len(lines) and lines[index].strip().startswith("|"):
                body.append([cell.strip() for cell in lines[index].strip().strip("|").split("|")])
                index += 1
            out.append('<div class="table-wrap"><table><thead><tr>' + "".join(f"<th>{inline(cell)}</th>" for cell in headers) + "</tr></thead><tbody>")
            for row in body:
                out.append("<tr>" + "".join(f"<td>{inline(cell)}</td>" for cell in row) + "</tr>")
            out.append("</tbody></table></div>")
            continue
        if re.match(r"^-\s+", stripped):
            flush_paragraph()
            items = []
            while index < len(lines) and re.match(r"^-\s+", lines[index].strip()):
                items.append(re.sub(r"^-\s+", "", lines[index].strip()))
                index += 1
            out.append("<ul>" + "".join(f"<li>{inline(item)}</li>" for item in items) + "</ul>")
            continue
        if re.match(r"^\d+\.\s+", stripped):
            flush_paragraph()
            items = []
            while index < len(lines) and re.match(r"^\d+\.\s+", lines[index].strip()):
                items.append(re.sub(r"^\d+\.\s+", "", lines[index].strip()))
                index += 1
            out.append("<ol>" + "".join(f"<li>{inline(item)}</li>" for item in items) + "</ol>")
            continue
        if stripped.startswith("> "):
            flush_paragraph()
            quote = []
            while index < len(lines) and lines[index].strip().startswith("> "):
                quote.append(lines[index].strip()[2:])
                index += 1
            out.append(f"<blockquote>{inline(' '.join(quote))}</blockquote>")
            continue
        if stripped == "---":
            flush_paragraph(); out.append("<hr>"); index += 1; continue
        paragraph.append(stripped)
        index += 1
    flush_paragraph()
    return "\n".join(out), toc


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    markdown = args.input.read_text(encoding="utf-8")
    markdown = re.sub(
        r"<!-- REPORT_EXCLUDE_START -->.*?<!-- REPORT_EXCLUDE_END -->",
        "",
        markdown,
        flags=re.DOTALL,
    )
    body, toc = render(markdown)
    nav = "".join(
        f'<a class="toc-l{level}" href="#{identifier}">{html.escape(title)}</a>'
        for level, title, identifier in toc
        if level in {2, 3}
    )
    document = f"""<!doctype html>
<html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Auditing BAM’s Deterministic Execution Vision</title>
<style>
:root{{--paper:#fffdf9;--ink:#171923;--muted:#667085;--line:#e6e1d9;--coral:#ff6b6b;--teal:#4ecdc4;--violet:#7c3aed}}
*{{box-sizing:border-box}} html{{scroll-behavior:smooth}} body{{margin:0;background:#f2efe9;color:var(--ink);font-family:-apple-system,BlinkMacSystemFont,"Apple SD Gothic Neo","Noto Sans KR",sans-serif;line-height:1.78}}
.shell{{display:grid;grid-template-columns:250px minmax(0,1080px);gap:34px;max-width:1420px;margin:0 auto;padding:34px 24px 80px}}
nav{{position:sticky;top:24px;align-self:start;max-height:calc(100vh - 48px);overflow:auto;padding:20px 14px;background:rgba(255,253,249,.88);backdrop-filter:blur(12px);border:1px solid var(--line);border-radius:18px}}
nav .brand{{font-weight:800;font-size:13px;margin:0 8px 14px;color:var(--violet)}} nav a{{display:block;color:#555f70;text-decoration:none;font-size:12px;line-height:1.35;padding:7px 8px;border-radius:8px}} nav a:hover{{background:#f1ecff;color:var(--violet)}} nav .toc-l3{{padding-left:20px;color:#7b8494}}
article{{background:var(--paper);border:1px solid var(--line);border-radius:24px;padding:72px 82px;box-shadow:0 22px 60px rgba(28,25,23,.08)}}
h1{{font-family:"Comic Sans MS","Marker Felt",sans-serif;font-size:44px;line-height:1.13;margin:0 0 12px;letter-spacing:-1.2px}} h2{{font-size:28px;line-height:1.35;margin:70px 0 22px;padding-top:8px;border-top:1px solid var(--line)}} h1+h2{{font-family:"Comic Sans MS","Marker Felt",sans-serif;font-size:24px;color:var(--muted);border:0;margin:0 0 44px;padding:0}} h3{{font-size:19px;margin:36px 0 12px}} p{{font-size:16px;margin:0 0 20px}} strong{{color:#090b10}} a{{color:#5b3cc4;text-decoration-color:#c4b5fd;text-underline-offset:3px}} code{{font-family:"SFMono-Regular",Menlo,monospace;font-size:.88em;background:#f3f0ea;border-radius:5px;padding:2px 5px}}
figure{{margin:40px -42px 14px}} figure img{{display:block;width:100%;height:auto;border:1px solid var(--line);border-radius:16px;background:white}} figure+p{{color:#4d5666;font-size:14px;margin-bottom:36px}}
.table-wrap+blockquote, blockquote{{margin:30px 0;padding:20px 24px;border-left:5px solid var(--violet);background:#f4f0ff;border-radius:0 14px 14px 0;font-size:18px;line-height:1.6}}
.table-wrap{{overflow-x:auto;margin:26px 0 34px;border:1px solid var(--line);border-radius:14px}} table{{border-collapse:collapse;width:100%;font-size:13px;line-height:1.5}} th{{text-align:left;background:#f7f3ed;font-weight:700}} th,td{{padding:11px 13px;border-bottom:1px solid var(--line);vertical-align:top}} tr:last-child td{{border-bottom:0}} ul,ol{{padding-left:24px;margin:0 0 24px}} li{{margin:7px 0}} hr{{border:0;border-top:1px solid var(--line);margin:48px 0}}
@media(max-width:980px){{.shell{{display:block;padding:0}} nav{{display:none}} article{{border:0;border-radius:0;padding:42px 22px}} figure{{margin:32px 0 12px}} h1{{font-size:34px}}}}
@media print{{body{{background:white}} .shell{{display:block;max-width:none;padding:0}} nav{{display:none}} article{{border:0;box-shadow:none;padding:0}} figure{{break-inside:avoid}} h2{{break-after:avoid}}}}
</style></head><body><div class="shell"><nav><div class="brand">BAM EXECUTION AUDIT</div>{nav}</nav><article>{body}</article></div></body></html>"""
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(document, encoding="utf-8")


if __name__ == "__main__":
    main()
