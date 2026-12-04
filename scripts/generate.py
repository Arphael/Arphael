"""Generate the public profile in staging; never modify published files on failure."""

import argparse
import base64
import html
import io
import json
import os
from pathlib import Path
import re
import textwrap
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

from PIL import Image, ImageOps

ROOT = Path(__file__).resolve().parents[1]
THEMES = {
    "dark": {"bg": "#0D1117", "panel": "#151D18", "fg": "#E5F2DC", "muted": "#B4C5AD", "accent": "#BEF264", "line": "#344531"},
    "light": {"bg": "#F6F9F1", "panel": "#FFFFFF", "fg": "#17351E", "muted": "#45623C", "accent": "#326112", "line": "#C5D6B9"},
}
SLUG = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")


def esc(value):
    return html.escape(str(value), quote=True)


def request(url, token=""):
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme != "https" or parsed.hostname not in {"api.github.com", "avatars.githubusercontent.com"}:
        raise ValueError("HTTP destination not allowed")
    headers = {"User-Agent": "Arphael-profile-generator", "Accept": "application/vnd.github+json"}
    if token and parsed.hostname == "api.github.com":
        headers["Authorization"] = f"Bearer {token}"
    # Reject redirects so credentials cannot leave the API origin.
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, hdrs, newurl):
            return None
    with urllib.request.build_opener(NoRedirect).open(urllib.request.Request(url, headers=headers), timeout=40) as response:
        data = response.read(8_000_001)
    if len(data) > 8_000_000:
        raise ValueError("Response too large")
    return data


def api(path, token):
    return json.loads(request("https://api.github.com/" + path, token))


def validate_config(config):
    if not re.fullmatch(r"[A-Za-z0-9-]{1,39}", config["username"]):
        raise ValueError("Invalid username")
    if not 1 <= len(config["projects"]) <= 4:
        raise ValueError("Select one to four projects")
    repos = [p["repo"] for p in config["projects"]]
    if any(not SLUG.fullmatch(repo) for repo in repos) or len(set(repos)) != len(repos):
        raise ValueError("Invalid or duplicate repositories")
    for key in ("display_name", "location", "role", "bio", "learning"):
        if not isinstance(config[key], str) or len(config[key]) > 300:
            raise ValueError(f"Invalid field: {key}")
    for key in ("stack", "interests", "experience"):
        if not isinstance(config.get(key, []), list) or len(config.get(key, [])) > 12 or any(not isinstance(s, str) or len(s) > (300 if key == "experience" else 80) for s in config.get(key, [])):
            raise ValueError(f"Invalid field: {key}")
    for key in ("background", "availability"):
        if not isinstance(config.get(key, ""), str) or len(config.get(key, "")) > 300:
            raise ValueError(f"Invalid field: {key}")
    if not isinstance(config.get("languages", []), list) or any(not isinstance(s, str) or len(s) > 100 for s in config.get("languages", [])):
        raise ValueError("Invalid languages")
    cases = config.get("case_studies", [])
    if not isinstance(cases, list) or len(cases) > 4:
        raise ValueError("Select at most four case studies")
    for case in cases:
        for key in ("name", "status", "summary", "outcome"):
            if not isinstance(case.get(key), str) or not case[key] or len(case[key]) > 400:
                raise ValueError(f"Invalid case study field: {key}")
        for key in ("stack", "highlights"):
            if not isinstance(case.get(key), list) or len(case[key]) > 12 or any(not isinstance(s, str) or len(s) > 300 for s in case[key]):
                raise ValueError(f"Invalid case study list: {key}")


def contacts(config, html_output=False):
    result = []
    for label, url in config.get("links", {}).items():
        if not url or url.startswith(("EDITAR", "EDIT")):
            continue
        parsed = urllib.parse.urlsplit(url)
        if parsed.scheme not in ("https", "mailto") or any(c in url for c in '\r\n<>" ') or (parsed.scheme == "https" and (not parsed.hostname or parsed.username)):
            raise ValueError("Use valid HTTPS or mailto links")
        if any(c in label for c in "[]\r\n"):
            raise ValueError("Invalid contact label")
        safe_url = url.replace('(', '%28').replace(')', '%29')
        result.append(f'<a href="{esc(safe_url)}">{esc(label)}</a>' if html_output else f"[{label}]({safe_url})")
    return result


def fetch(config):
    token = os.environ.get("GITHUB_TOKEN", "") if os.environ.get("GITHUB_ACTIONS") == "true" else ""
    username = config["username"]
    user = api(f"users/{username}", token)
    repos = []
    for page in range(1, 101):
        batch = api(f"users/{username}/repos?type=owner&per_page=100&page={page}", token)
        repos.extend(r for r in batch if not r["private"])
        if len(batch) < 100:
            break
    else:
        raise ValueError("Too many repository pages")
    selected = []
    for project in config["projects"]:
        repo = api(f"repos/{project['repo']}", token)
        if repo["private"] or repo.get("visibility", "public") != "public":
            raise ValueError("Only public repositories are allowed")
        selected.append({k: repo.get(k) for k in ("full_name", "name", "description", "language", "stargazers_count", "forks_count", "html_url")})
    avatar = request(user["avatar_url"] + "&s=256")
    return {
        "user": {k: user.get(k) for k in ("login", "name", "location", "public_repos", "followers", "following", "html_url")},
        "stars": sum(r["stargazers_count"] for r in repos),
        "projects": selected,
        "avatar": base64.b64encode(avatar).decode("ascii"),
        "source": f"https://api.github.com/users/{username}",
    }


def avatar_lines(encoded, columns=48):
    with Image.open(io.BytesIO(base64.b64decode(encoded))) as original:
        gray = ImageOps.grayscale(ImageOps.fit(original.convert("RGB"), (columns, 28)))
        gray = ImageOps.autocontrast(gray)
        ramp = " .,:;irsXA253hMHGS#9B&@"
        pixels = list(gray.get_flattened_data())
    return ["".join(ramp[p * (len(ramp) - 1) // 255] for p in pixels[y * columns:(y + 1) * columns]) for y in range(28)]


def svg_start(width, height, colors, title, description):
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img" aria-labelledby="title desc">
<title id="title">{esc(title)}</title><desc id="desc">{esc(description)}</desc>
<rect x=".5" y=".5" width="{width-1}" height="{height-1}" rx="16" fill="{colors['bg']}" stroke="{colors['line']}"/>
<g font-family="ui-monospace, SFMono-Regular, Consolas, monospace" fill="{colors['fg']}">'''


def text(x, y, value, size=14, fill=None, weight=None):
    return f'<text x="{x}" y="{y}" font-size="{size}"' + (f' fill="{fill}"' if fill else '') + (f' font-weight="{weight}"' if weight else '') + f'>{esc(value)}</text>'


def wrapped(x, y, value, width, size=14, fill=None, leading=22):
    lines = textwrap.wrap(value, width=width, break_long_words=True) or [""]
    return "\n".join(text(x, y + i * leading, line, size, fill) for i, line in enumerate(lines)), y + len(lines) * leading


def terminal(config, data, theme, mobile=False):
    c = THEMES[theme]
    rows = [("Role", config["role"]), ("Location", config["location"])]
    w = 420 if mobile else 960
    info_x = 24 if mobile else 366
    info_y = 423 if mobile else 151
    info, y = "", info_y
    for label, value in rows:
        part, y = wrapped(info_x, y, f"{label}: {value}", 39 if mobile else 61, fill=c["muted"])
        info += part
    part, y = wrapped(info_x, y + 8, config["bio"], 39 if mobile else 61, fill=c["fg"])
    info += part
    h = max(680 if mobile else 458, y + 140)
    out = svg_start(w, h, c, config['display_name'], f"Public profile of {config['username']}. Role: {config['role']}. Location: {config['location']}.")
    out += text(24, 33, f"{config['username'].lower()}@github:~$ whoami", 13, c["accent"])
    out += f'<path d="M24 51H{w-24}" stroke="{c["line"]}"/>'
    ax, ay = (50, 80) if mobile else (30, 88)
    for i, line in enumerate(avatar_lines(data["avatar"])):
        out += f'<text x="{ax}" y="{ay+i*10.7:.1f}" font-size="10" fill="{c["accent"]}" xml:space="preserve">{esc(line)}</text>'
    out += text(info_x, 395 if mobile else 106, config["display_name"], 22 if mobile else 27, c["accent"], "700")
    out += info
    out += f'<path d="M{info_x} {y+18}H{w-24}" stroke="{c["line"]}"/>'
    stats = [(data["user"]["public_repos"], "public repos"), (data["user"]["followers"], "followers"), (data["stars"], "public stars")]
    for i, (value, label) in enumerate(stats):
        sx = info_x + i * (126 if mobile else 184)
        out += text(sx, y+58, value, 25, c["accent"], "700") + text(sx, y+81, label, 13 if mobile else 12, c["muted"])
    return out + "</g></svg>"


def card(project, spec, theme, mobile=False):
    c = THEMES[theme]
    desc = spec.get("description") or project.get("description") or "Public repository on GitHub."
    width = 420 if mobile else 960
    body, bottom = wrapped(24, 102, desc, 36 if mobile else 91, size=16, leading=25, fill=c["muted"])
    height = max(196, bottom + 66)
    out = svg_start(width, height, c, project["name"], desc)
    out += text(24, 44, project["name"][:23] if mobile else project["name"][:50], 23 if mobile else 25, c["accent"], "700")
    out += text(24, 69, project["full_name"][:44] if mobile else project["full_name"], 12, c["muted"]) + body
    footer = f"{project.get('language') or 'No language detected'} / {project['stargazers_count']} stars / {project['forks_count']} forks"
    if mobile:
        summary, _ = wrapped(24, height-35, footer, 41, size=13, leading=18)
        out += summary
    else:
        out += text(24, height-25, footer, 13, c["fg"])
        out += text(825, 44, "VIEW REPO ->", 12, c["accent"])
    return out + "</g></svg>"


def picture(stem, alt, mobile=False):
    sources = ""
    if mobile:
        sources = f'<source media="(max-width: 600px) and (prefers-color-scheme: dark)" srcset="assets/{stem}-mobile-dark.svg">\n<source media="(max-width: 600px)" srcset="assets/{stem}-mobile-light.svg">\n'
    return f'<picture>\n{sources}<source media="(prefers-color-scheme: dark)" srcset="assets/{stem}-dark.svg">\n<img src="assets/{stem}-light.svg" alt="{esc(alt)}" width="960">\n</picture>'


def case_card(case, theme, mobile=False):
    c = THEMES[theme]
    width = 420 if mobile else 960
    body, bottom = wrapped(24, 104, case["summary"], 36 if mobile else 91, size=16, leading=25, fill=c["muted"])
    tech, end = wrapped(24, bottom+16, " / ".join(case["stack"]), 43 if mobile else 110, size=13, fill=c["accent"], leading=20)
    out = svg_start(width, end+32, c, case["name"], case["summary"])
    out += text(24, 44, case["name"], 25, c["accent"], "700")
    out += text(24, 72, case["status"], 13, c["muted"])
    return out + body + tech + "</g></svg>"


def profile_body(config):
    """Use the same GitHub-compatible HTML in the README and local preview."""
    out = "<h2>About me</h2>\n"
    out += f'<p>{esc(config.get("background", ""))}</p>\n<ul>\n'
    rows = [("Working stack", ", ".join(config["stack"])), ("Interests", ", ".join(config["interests"])), ("Currently learning", config["learning"]), ("Languages", ", ".join(config.get("languages", [])))]
    out += "\n".join(f"<li><strong>{label}:</strong> {esc(value)}</li>" for label, value in rows if value) + "\n</ul>\n"
    if config.get("experience"):
        out += '<p><strong>Hands-on experience</strong></p>\n<ul>\n' + "\n".join(f'<li>{esc(item)}</li>' for item in config["experience"]) + '\n</ul>\n'
    if config.get("availability"):
        out += f'<p><strong>{esc(config["availability"])}</strong></p>\n'
    out += "<h2>Selected work</h2>\n"
    for i, case in enumerate(config.get("case_studies", [])):
        out += picture(f"case-{i+1}", f"{case['name']}: {case['summary']}", True) + "\n"
        out += "<details><summary>Technical focus and project status</summary>\n<ul>\n"
        out += "\n".join(f"<li>{esc(item)}</li>" for item in case["highlights"]) + f'\n</ul><p>{esc(case["outcome"])}</p>\n</details>\n<br>\n'
    for i, project in enumerate(config["projects"]):
        out += f'<a href="https://github.com/{esc(project["repo"])}">\n' + picture(f"project-{i+1}", f"View {project['repo']} on GitHub", True) + "\n</a>\n<br>\n"
    out += "<h2>Activity</h2>\n" + picture("activity", "3D contributions, activity radar, and languages. The image indicates whether the first sync is pending.", True)
    out += '\n<p><a href="assets/activity-dark.svg">Open full-size chart</a></p>\n<details><summary>How to read these statistics</summary><p>The language chart groups commits by each repository\'s primary language. It does not measure skill or lines of code.</p></details>\n'
    out += '<h2>Get in touch</h2>\n<p>' + " / ".join([f'<a href="https://github.com/{config["username"]}">GitHub</a>', *contacts(config, html_output=True)]) + "</p>\n"
    out += '<sub>Original profile design inspired by Andrew6rant, DenverCoder1, and walidbosso. 3D calendar by yoshi389111/github-profile-3d-contrib (MIT), with visual inspiration from ganji759. <a href="THIRD_PARTY_NOTICES.md">Credits and licenses</a>.</sub>\n'
    return out


def markdown(config, data):
    return "<!-- Generated by scripts/generate.py. Edit profile.json. -->\n\n" + picture("terminal", f"{config['display_name']}: ASCII profile and public GitHub statistics", True) + "\n\n" + profile_body(config)


def pending(theme, mobile=False):
    c = THEMES[theme]
    if mobile:
        out = svg_start(420, 280, c, "3D activity pending", "First GitHub Actions sync pending.")
        out += text(24, 40, "$ sync --public --3d", 14, c["accent"])
        heading, _ = wrapped(24, 90, "First sync pending", 25, size=23, fill=c["accent"], leading=29)
        detail, _ = wrapped(24, 173, "GitHub Actions will generate your real calendar, radar, and languages.", 36, size=15, leading=23)
        return out + heading + detail + text(24, 250, "Actions > Update profile", 13, c["muted"]) + "</g></svg>"
    out = svg_start(960, 240, c, "3D activity pending", "The first GitHub Actions run will generate the real calendar, radar, and languages.")
    out += text(28, 48, "$ sync --public --3d", 16, c["accent"])
    out += text(28, 103, "First sync pending", 26, c["accent"], "700")
    out += text(28, 148, "GitHub Actions will generate your real calendar, radar, and languages.", 16, c["fg"])
    out += text(28, 190, "Actions > Update profile > Run workflow", 14, c["muted"])
    return out + "</g></svg>"


def generate(config, data, output, live_assets=ROOT / "assets"):
    validate_config(config)
    contacts(config)
    if data["user"]["login"].lower() != config["username"].lower():
        raise ValueError("Snapshot username mismatch")
    if [p["full_name"].lower() for p in data["projects"]] != [p["repo"].lower() for p in config["projects"]]:
        raise ValueError("Snapshot projects do not match configuration")
    files = {}
    for theme in THEMES:
        files[f"assets/terminal-{theme}.svg"] = terminal(config, data, theme)
        files[f"assets/terminal-mobile-{theme}.svg"] = terminal(config, data, theme, True)
        for i, project in enumerate(data["projects"]):
            files[f"assets/project-{i+1}-{theme}.svg"] = card(project, config["projects"][i], theme)
            files[f"assets/project-{i+1}-mobile-{theme}.svg"] = card(project, config["projects"][i], theme, True)
        for i, case in enumerate(config.get("case_studies", [])):
            files[f"assets/case-{i+1}-{theme}.svg"] = case_card(case, theme)
            files[f"assets/case-{i+1}-mobile-{theme}.svg"] = case_card(case, theme, True)
        current = live_assets / f"activity-{theme}.svg"
        files[f"assets/activity-{theme}.svg"] = current.read_text(encoding="utf-8") if current.exists() and not any(marker in current.read_text(encoding="utf-8") for marker in ("First sync pending", "Primera sincronizacion pendiente")) else pending(theme)
        current_mobile = live_assets / f"activity-mobile-{theme}.svg"
        files[f"assets/activity-mobile-{theme}.svg"] = current_mobile.read_text(encoding="utf-8") if current_mobile.exists() and not any(marker in current_mobile.read_text(encoding="utf-8") for marker in ("First sync pending", "Primera sincronizacion pendiente")) else pending(theme, True)
    files["README.md"] = markdown(config, data)
    for path, content in files.items():
        if path.endswith(".svg"):
            ET.fromstring(content)
    output.mkdir(parents=True, exist_ok=True)
    for path, content in files.items():
        target = output / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content.encode("utf-8"))
    return files


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", type=Path, help="Use previously captured public data without network access")
    parser.add_argument("--output", type=Path, default=ROOT / ".profile-build")
    parser.add_argument("--save-snapshot", type=Path)
    args = parser.parse_args()
    config = json.loads((ROOT / "profile.json").read_text(encoding="utf-8"))
    validate_config(config)
    contacts(config)
    data = json.loads(args.snapshot.read_text(encoding="utf-8")) if args.snapshot else fetch(config)
    files = generate(config, data, args.output)
    if args.save_snapshot:
        args.save_snapshot.parent.mkdir(parents=True, exist_ok=True)
        args.save_snapshot.write_text(json.dumps(data, indent=2, ensure_ascii=True) + "\n", encoding="utf-8")
    print(f"Generated {len(files)} staged files; published files unchanged.")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, OSError, urllib.error.URLError) as error:
        # No response bodies or headers: they may contain sensitive API diagnostics.
        raise SystemExit(f"Generation cancelled ({type(error).__name__}). Published assets preserved.") from None
