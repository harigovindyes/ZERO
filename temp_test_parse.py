import sys
sys.path.insert(0, '.')
from html.parser import HTMLParser

class TestParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.results = []
        self._current = None
        self._in_result = False
        self._in_title = False
        self._buffer = ""

    def handle_starttag(self, tag, attrs):
        attr_dict = dict(attrs)
        cls = attr_dict.get("class", "")
        print(f"Start tag: {tag}, class: {cls}, href: {attr_dict.get('href', '')}")

        if tag == "div" and "result" in cls.split():
            self._in_result = True
            self._current = {"title": "", "url": "", "snippet": ""}

        if self._in_result and tag == "a":
            if "result__a" in cls.split():
                self._in_title = True
                self._current["url"] = attr_dict.get("href", "")
            elif "result__snippet" in cls.split():
                self._in_snippet = True

        self._buffer = ""

    def handle_data(self, data):
        self._buffer += data

    def handle_endtag(self, tag):
        if self._in_title and tag == "a":
            self._current["title"] = self._buffer.strip()
            self._in_title = False
        elif tag == "div" and self._in_result:
            self._in_result = False
            if self._current and self._current["title"] and self._current["url"]:
                self.results.append(dict(self._current))
            self._current = None

parser = TestParser()
html = '''<html><body>
<div class="result">
<a class="result__a" href="/l/?uddg=https%3A%2F%2Freal-site.com%2Fpage">Wrapped URL</a>
</div>
</body></html>'''
parser.feed(html)
parser.close()
print("Results:", parser.results)