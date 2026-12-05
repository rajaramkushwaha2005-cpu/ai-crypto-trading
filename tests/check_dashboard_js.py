from html.parser import HTMLParser
from pathlib import Path
import subprocess
import tempfile


class InlineScriptParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.in_inline_script = False
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if tag.lower() == "script" and not dict(attrs).get("src"):
            self.in_inline_script = True

    def handle_endtag(self, tag):
        if tag.lower() == "script":
            self.in_inline_script = False

    def handle_data(self, data):
        if self.in_inline_script:
            self.parts.append(data)


html_path = Path(__file__).resolve().parents[1] / "templates" / "index.html"
parser = InlineScriptParser()
parser.feed(html_path.read_text(encoding="utf-8"))
script = "\n".join(parser.parts)
if not script.strip():
    raise SystemExit("No inline dashboard JavaScript found")
with tempfile.NamedTemporaryFile("w", suffix=".js", encoding="utf-8") as handle:
    handle.write(script)
    handle.flush()
    subprocess.run(["node", "--check", handle.name], check=True)
print("Dashboard JavaScript syntax: OK")
