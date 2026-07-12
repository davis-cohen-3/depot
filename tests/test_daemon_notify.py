from __future__ import annotations

import urllib.error


from depot.daemon.notify import Notification, build_notification, post_ntfy


def test_build_notification_is_metadata_only_with_deep_link() -> None:
    note = build_notification(
        state="needs-input",
        profile="claude",
        workspace="denpasar",
        chat_id="uuid-1",
        ts_host="mac.tail1234.ts.net",
    )

    assert note.title == "claude · denpasar"
    assert note.message == "needs input"
    assert note.click == "https://mac.tail1234.ts.net/chat/uuid-1"


def test_build_notification_done_label() -> None:
    note = build_notification(
        state="done", profile="claude", workspace="w", chat_id="c", ts_host=None
    )

    assert note.message == "done"
    assert note.click is None  # no ts_host -> no deep link


class FakeOpener:
    def __init__(self, status: int = 200, boom: Exception | None = None) -> None:
        self.status = status
        self.boom = boom
        self.request = None
        self.timeout = None

    def __call__(self, request, timeout=None):
        self.request = request
        self.timeout = timeout
        if self.boom:
            raise self.boom

        class Resp:
            status = self.status

            def __enter__(self_inner):
                return self_inner

            def __exit__(self_inner, *a):
                return False

        return Resp()


def test_post_ntfy_targets_server_topic_with_title_click_headers() -> None:
    opener = FakeOpener()
    note = Notification(title="claude · denpasar", message="needs input", click="https://h/chat/c")

    ok = post_ntfy("https://push.example", "secret-topic", note, opener=opener)

    assert ok is True
    req = opener.request
    assert req.full_url == "https://push.example/secret-topic"
    assert req.data == b"needs input"
    assert req.get_header("Title") == "claude · denpasar"
    assert req.get_header("Click") == "https://h/chat/c"
    assert opener.timeout is not None  # must not block the monitor forever


def test_post_ntfy_omits_click_header_when_absent() -> None:
    opener = FakeOpener()
    note = Notification(title="t", message="done", click=None)

    post_ntfy("https://push.example", "topic", note, opener=opener)

    assert opener.request.get_header("Click") is None


def test_post_ntfy_returns_false_on_network_error_without_raising() -> None:
    opener = FakeOpener(boom=urllib.error.URLError("boom"))
    note = Notification(title="t", message="m", click=None)

    assert post_ntfy("https://push.example", "topic", note, opener=opener) is False


def test_post_ntfy_returns_false_on_non_2xx() -> None:
    opener = FakeOpener(status=500)
    note = Notification(title="t", message="m", click=None)

    assert post_ntfy("https://push.example", "topic", note, opener=opener) is False
