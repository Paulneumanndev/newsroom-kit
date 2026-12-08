import pytest

from newsroom_kit import article as art
from newsroom_kit import web


@pytest.mark.parametrize("url", [
    "http://localhost/", "http://127.0.0.1:8787/", "http://169.254.169.254/latest/meta-data/",
    "http://10.0.0.1/", "http://192.168.1.1/", "http://[::1]/", "file:///etc/passwd", "ftp://example.com/",
])
def test_private_and_odd_urls_blocked(url):
    with pytest.raises(art.BlockedURL):
        art.check_public(url)


def test_redirect_to_private_blocked():
    handler = art._GuardedRedirects()
    with pytest.raises(art.BlockedURL):
        handler.redirect_request(None, None, 302, "Found", {}, "http://127.0.0.1/admin")


def test_web_run_validates_input():
    assert web.run({})[0] == 400
    code, data = web.run({"url": "http://localhost/"})
    assert code == 400 and "not reachable" in data["error"]


def test_ai_off_by_default(monkeypatch):
    monkeypatch.delenv("DEMO_AI_ENABLED", raising=False)
    assert "switched off" in web._allow_ai("1.2.3.4")


def test_ai_rate_limit(monkeypatch):
    monkeypatch.setenv("DEMO_AI_ENABLED", "1")
    web._hits.clear(); web._day.clear()
    results = [web._allow_ai("9.9.9.9") for _ in range(web.AI_PER_IP_PER_HOUR + 1)]
    assert results[:-1] == [None] * web.AI_PER_IP_PER_HOUR
    assert "Hourly" in results[-1]


def test_publication_for_article_site():
    a = art.Article(url="https://www.news-site.org/2026/x/", title="t", image="https://cdn.news-site.org/i.jpg")
    pub = web.publication_for(a)
    assert pub.domain == "news-site.org" and pub.owns(a.url) and pub.image_host == "cdn.news-site.org"


def test_wsgi_app_static_and_traversal():
    import io
    from newsroom_kit.web import app
    seen = {}
    def start(status, headers):
        seen["status"] = status
    body = b"".join(app({"REQUEST_METHOD": "GET", "PATH_INFO": "/"}, start))
    assert seen["status"] == "200 OK" and b"newsroom-kit" in body
    app({"REQUEST_METHOD": "GET", "PATH_INFO": "/../pyproject.toml"}, start)
    assert seen["status"] == "404 Not Found"
    app({"REQUEST_METHOD": "GET", "PATH_INFO": "/api/run"}, start)
    assert seen["status"].startswith("405")
    out = b"".join(app({"REQUEST_METHOD": "POST", "PATH_INFO": "/api/run", "CONTENT_LENGTH": "2",
                        "wsgi.input": io.BytesIO(b"{}")}, start))
    assert b"error" in out
