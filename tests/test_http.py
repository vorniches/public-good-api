import httpx
import pytest

from public_good.http import USER_AGENT, ForbiddenURL, PoliteClient, RobotsRules


class FakeTime:
    def __init__(self):
        self.now = 1000.0
        self.sleeps: list[float] = []

    def clock(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


def make_client(handler, fake, **kwargs):
    return PoliteClient(
        transport=httpx.MockTransport(handler),
        sleep=fake.sleep,
        clock=fake.clock,
        respect_robots=False,
        **kwargs,
    )


def ok(request):
    return httpx.Response(200, text="ok")


def test_user_agent_names_the_repository():
    seen = []

    def handler(request):
        seen.append(request.headers["user-agent"])
        return ok(request)

    with make_client(handler, FakeTime()) as client:
        client.get("https://tochno.st/datasets.md")
    assert seen == [USER_AGENT]
    assert "github.com" in USER_AGENT


def test_x5_requests_are_spaced_five_seconds():
    fake = FakeTime()
    times = []

    def handler(request):
        times.append(fake.now)
        return ok(request)

    with make_client(handler, fake) as client:
        for slug in ("a", "b", "c"):
            client.get(f"https://x5region.ru/{slug}")
    assert [b - a for a, b in zip(times, times[1:], strict=False)] == [5.0, 5.0]


def test_other_hosts_are_spaced_one_second_and_hosts_are_independent():
    fake = FakeTime()
    times: dict[str, list[float]] = {}

    def handler(request):
        times.setdefault(request.url.host, []).append(fake.now)
        return ok(request)

    with make_client(handler, fake) as client:
        client.get("https://tochno.st/a")
        client.get("https://esg.x5.ru/a")
        client.get("https://tochno.st/b")
    tochno = times["tochno.st"]
    assert tochno[1] - tochno[0] == pytest.approx(1.0)
    assert fake.sleeps == [1.0]  # the esg.x5.ru request did not wait


def test_no_wait_when_enough_time_has_passed():
    fake = FakeTime()
    with make_client(ok, fake) as client:
        client.get("https://x5region.ru/a")
        fake.now += 30
        client.get("https://x5region.ru/b")
    assert fake.sleeps == []


def test_x5_403_waits_20_seconds_and_retries_at_most_three_times():
    fake = FakeTime()
    calls = []

    def handler(request):
        calls.append(fake.now)
        return httpx.Response(403)

    with make_client(handler, fake) as client:
        resp = client.get("https://x5region.ru/foodsharing")
    assert resp.status_code == 403
    assert len(calls) == 4  # first attempt plus 3 retries
    assert fake.sleeps == [20.0, 20.0, 20.0]


def test_403_then_success():
    fake = FakeTime()
    statuses = iter([403, 200])

    def handler(request):
        return httpx.Response(next(statuses), text="body")

    with make_client(handler, fake) as client:
        resp = client.get("https://x5region.ru/safety")
    assert resp.status_code == 200
    assert resp.text == "body"


def test_404_is_not_retried():
    fake = FakeTime()
    calls = []

    def handler(request):
        calls.append(request.url)
        return httpx.Response(404)

    with make_client(handler, fake) as client:
        assert client.get("https://x5region.ru/vologda").status_code == 404
    assert len(calls) == 1
    assert fake.sleeps == []


def test_429_honours_retry_after_and_5xx_backs_off():
    fake = FakeTime()
    responses = iter(
        [
            httpx.Response(429, headers={"Retry-After": "7"}),
            httpx.Response(503),
            httpx.Response(200, text="ok"),
        ]
    )

    with make_client(lambda request: next(responses), fake) as client:
        assert client.get("https://esg.x5.ru/page").status_code == 200
    assert fake.sleeps == [7.0, 4.0]  # Retry-After, then 2 * 2**1


def test_transport_errors_are_retried_then_raised():
    fake = FakeTime()
    calls = []

    def handler(request):
        calls.append(1)
        raise httpx.ConnectError("down", request=request)

    with make_client(handler, fake) as client, pytest.raises(httpx.ConnectError):
        client.get("https://tochno.st/datasets.md")
    assert len(calls) == 4


@pytest.mark.parametrize(
    "url",
    [
        "https://api.xn--80adk2ars2a3a.xn--p1ai/items/news",
        "https://tochno.st/api/datasets",
        "https://xn--80adk2ars2a3a.xn--p1ai/news?page=2",
    ],
)
def test_forbidden_urls_are_never_requested(url):
    calls = []

    def handler(request):
        calls.append(request)
        return ok(request)

    with make_client(handler, FakeTime()) as client, pytest.raises(ForbiddenURL):
        client.get(url)
    assert calls == []


def test_robots_rules_with_wildcards():
    rules = RobotsRules.parse(
        "User-agent: *\n\nDisallow: /*?*\n\nDisallow: /404/\n\nAllow: /\n"
        "User-agent: GPTBot\nDisallow: /\n"
    )
    assert rules.allowed("https://example.org/news/a")
    assert not rules.allowed("https://example.org/news?x=1")
    assert not rules.allowed("https://example.org/404/")
    assert RobotsRules.parse("User-agent: GPTBot\nDisallow: /\n").allowed("https://e.org/a")


def test_robots_txt_is_fetched_and_applied():
    fake = FakeTime()
    requested = []

    def handler(request):
        requested.append(request.url.path)
        if request.url.path == "/robots.txt":
            return httpx.Response(
                200, text="User-agent: *\nDisallow: /map/\n", headers={"content-type": "text/plain"}
            )
        return ok(request)

    client = PoliteClient(
        transport=httpx.MockTransport(handler), sleep=fake.sleep, clock=fake.clock
    )
    with client:
        client.get("https://tochno.st/datasets.md")
        with pytest.raises(ForbiddenURL):
            client.get("https://tochno.st/map/x")
    assert requested == ["/robots.txt", "/datasets.md"]
