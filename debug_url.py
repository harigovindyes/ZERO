from urllib.parse import urlparse, parse_qs, unquote

html_url = "/l/?uddg=https%3A%2F%2Freal-site.com%2Fpage"
parsed = urlparse(html_url)
qs = parse_qs(parsed.query)
print("Query:", qs)
if "uddg" in qs:
    decoded = unquote(qs["uddg"][0])
    print("Decoded:", decoded)
    parsed2 = urlparse(decoded)
    print("Scheme:", parsed2.scheme)
    print("Hostname:", parsed2.hostname)
    print("Path:", parsed2.path)