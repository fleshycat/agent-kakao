"""Run: python tests/reply_react_check.py. reply and react (#71) above the backend: which loaded message a --to-text
names (find_messages), and Bridge.reply / Bridge.react on a fake window: the switches, safe mode, approval, several
fitting messages coming back as candidates, and what the backend is handed."""
from fakes import FakeWin, ROOM, code, room, run_all

from agent_kakao import bridge
from agent_kakao.backends import macos
from agent_kakao.messages import find_messages

DAY = "2026년 12월 13일"
LONG = "가" * 520  # KakaoTalk cuts a long bubble at about 500 characters and adds "..."


def msg(sender, time, text, date=DAY):
    out = {"sender": sender, "time": time, "text": text}
    if date is not None:
        out["date"] = date
    return out


def test_find_prefers_the_exact_text_over_a_part():
    msgs = [msg("상대", "오후 2:01", "회의 3시"), msg("상대", "오후 2:02", "회의 3시로 바꿀까요"), msg("나", "오후 2:03", "회의")]
    assert find_messages(msgs, "회의 3시") == [0], "the exact text wins over the longer one that contains it"
    assert find_messages(msgs, "3시") == [0, 1], "no exact text: every message that contains it"
    assert find_messages(msgs, "바꿀까") == [1]
    assert find_messages(msgs, "  회의 3시  ") == [0], "surrounding blanks do not count"
    assert find_messages(msgs, "없는 말") == []
    for blank in ("", "   ", "\n"):
        assert find_messages(msgs, blank) == [], "a blank text names nothing"


def test_find_matches_a_cut_message_by_its_full_text():
    msgs = [msg("상대", "오후 2:01", LONG[:500] + "..."), msg("상대", "오후 2:02", "다른 말")]
    assert find_messages(msgs, LONG) == [0], "the cut bubble is the long message"
    assert find_messages(msgs, "가" * 30) == [0], "and a part of it still finds it"


def test_find_filters_by_sender_date_and_time():
    msgs = [msg("상대", "오후 2:01", "네"), msg("나", "오후 2:01", "네"), msg("상대", "오후 3:15", "네"),
            msg("상대", "오후 2:01", "네", date="2026년 12월 12일")]
    assert find_messages(msgs, "네") == [0, 1, 2, 3]
    assert find_messages(msgs, "네", sender="나") == [1]
    assert find_messages(msgs, "네", sender=" 상대 ") == [0, 2, 3], "blanks around a name do not count"
    for day in ("2026-12-13", DAY, "2026.12.13"):
        assert find_messages(msgs, "네", date=day) == [0, 1, 2], day
    assert find_messages(msgs, "네", date="2026-12-12") == [3]
    for clock in ("오후 2:01", "14:01"):
        assert find_messages(msgs, "네", time=clock) == [0, 1, 3], clock
    assert find_messages(msgs, "네", sender="상대", date="2026-12-13", time="15:15") == [2]
    assert find_messages(msgs, "네", sender="모르는 사람") == []


def test_find_fails_closed_on_a_message_without_the_value():
    msgs = [msg("상대", "오후 2:01", "네", date=None), msg("상대", "", "네")]
    assert find_messages(msgs, "네") == [0, 1]
    assert find_messages(msgs, "네", date="2026-12-13") == [1], "a message without a date never fits a date filter"
    assert find_messages(msgs, "네", time="14:01") == [0], "a message without a time never fits a time filter"


def test_find_refuses_a_date_or_time_it_cannot_read():
    for kw in ({"date": "내일"}, {"date": "12/13"}, {"time": "두시"}, {"time": "25"}):
        try:
            find_messages([msg("상대", "오후 2:01", "네")], "네", **kw)
        except ValueError as e:
            assert "must look like" in str(e) and repr(next(iter(kw.values()))) in str(e), e
            continue
        raise AssertionError(f"{kw} was accepted")


def test_reaction_kinds_agree():
    assert tuple(macos.REACTION_KINDS) == bridge.REACTIONS, "react --type and the macOS picker disagree"
    assert FakeWin.REACTIONS == bridge.REACTIONS
    from agent_kakao.backends import windows
    assert windows.Win32.REACTIONS == bridge.REACTIONS, "react --type and the Windows picker columns disagree"


class Win(FakeWin):
    """Reads like macOS: last_meta marks which messages are replies (the backend's reply_text adds one)."""

    def __init__(self, lines):
        super().__init__()
        self.lines, self.replied = [DAY, *lines], set()

    def reply_text(self, hwnd, target, text):
        super().reply_text(hwnd, target, text)
        self.replied.add(len(self.lines) - 1)

    def read_raw(self, hwnd):
        self.last_meta = {"reply": [i in self.replied for i in range(1, len(self.lines))]}
        return super().read_raw(hwnd)


def chat(*lines, **kw):
    return room({"a": dict(ROOM)}, win=Win(list(lines)), **kw)


def replies(c):
    return [x for x in c.win.calls if x[0] == "reply_text"]


def test_reply_to_the_one_message():
    with chat("[상대] [오후 2:01] 내일 회의 몇 시예요?", "[상대] [오후 2:02] 장소는요?") as c:
        out = c.b.reply("a", "3시요", "회의 몇 시")
        assert out["sent"] is True and out["verified"] is True and out["is_reply"] is True, out
        assert out["reply_to"] == {"date": DAY, "time": "오후 2:01", "sender": "상대", "text": "내일 회의 몇 시예요?"}, out
        assert c.win.sent == ["3시요"]
        (_, target, text), = replies(c)
        assert text == "3시요" and target["nth"] == 1 and target["of"] == 1, target
        assert target["text"] == "내일 회의 몇 시예요?" and target["sender"] == "상대"
        assert not c.asked, "no approval asked unless the room wants it"


def test_reply_with_several_fitting_messages_sends_nothing():
    lines = ("[상대] [오후 2:01] 네", "[나] [오후 2:02] 네", "[상대] [오후 3:10] 네")
    with chat(*lines) as c:
        out = c.b.reply("a", "확인", "네")
        assert out["sent"] is False and out["ambiguous"] is True and len(out["candidates"]) == 3, out
        assert "nothing was done" in out["note"] and c.win.sent == [] and not replies(c)
        assert all(not {"nth", "of"} & set(m) for m in out["candidates"]), "the place in the room is internal"
        out = c.b.reply("a", "확인", "네", time="15:10")
        assert out["sent"] is True and out["reply_to"]["time"] == "오후 3:10", out
        assert replies(c)[-1][1]["nth"] == 2 and replies(c)[-1][1]["of"] == 2, "the second 네 of 상대 today"
    with chat(*lines) as c:
        out = c.b.reply("a", "확인", "네", sender="나")
        assert out["sent"] is True and out["reply_to"]["sender"] == "나" and not {"nth", "of"} & set(out["reply_to"])
        assert replies(c)[-1][1]["nth"] == 1 and replies(c)[-1][1]["of"] == 1


def test_reply_refusals():
    with chat("[상대] [오후 2:01] 안녕") as c:
        assert code(lambda: c.b.reply("a", "x", "없는 말")) == "message_not_found"
        assert code(lambda: c.b.reply("a", "x", "안녕", date="내일")) == "invalid_args"
        assert code(lambda: c.b.reply("a", "x", "안녕", sender="다른 사람")) == "message_not_found"
        assert c.win.sent == []
    with room({"a": {"title": "방", "send": False}}, win=Win(["[상대] [오후 2:01] 안녕"])) as c:
        assert code(lambda: c.b.reply("a", "x", "안녕")) == "send_disabled"
        assert code(lambda: c.b.reply("a", "x", "안녕", dry_run=True)) == "send_disabled"
        assert code(lambda: c.b.react("a", "안녕", "like")) == "send_disabled"
    with chat("[상대] [오후 2:01] 안녕", send_enabled=False) as c:
        assert code(lambda: c.b.react("a", "안녕", "like")) == "send_disabled"
        assert not [x for x in c.win.calls if x[0] in ("reply_text", "react")]


def test_reply_asks_with_the_quoted_message():
    with room({"a": {**ROOM, "approve": True}}, win=Win(["[상대] [오후 2:01] 내일 봐요"])) as c:
        assert c.b.reply("a", "좋아요", "내일 봐요")["sent"] is True
        title, shown = c.asked[-1]
        assert title == "방" and shown == "[reply to 상대: 내일 봐요]\n좋아요", shown
    with room({"a": {**ROOM, "approve": True}}, win=Win(["[상대] [오후 2:01] 내일 봐요"]), approve=False) as c:
        assert code(lambda: c.b.reply("a", "좋아요", "내일 봐요")) == "not_approved"
        assert c.win.sent == [] and not replies(c)


def test_reply_dry_run_sends_nothing():
    with chat("[상대] [오후 2:01] 내일 봐요") as c:
        out = c.b.reply("a", "좋아요", "내일", dry_run=True)
        assert out["dry_run"] is True and out["sent"] is False and out["would_send"] == "좋아요", out
        assert out["reply_to"] == {"date": DAY, "time": "오후 2:01", "sender": "상대", "text": "내일 봐요"}, out
        assert c.win.sent == [] and not replies(c) and not c.asked


def test_strict_refuses_reply_and_react_but_not_a_dry_run():
    with chat("[상대] [오후 2:01] 안녕", safe_mode="strict") as c:
        assert code(lambda: c.b.reply("a", "x", "안녕")) == "safe_mode"
        assert code(lambda: c.b.react("a", "안녕", "like")) == "safe_mode"
        assert c.b.reply("a", "x", "안녕", dry_run=True)["reply_to"]["text"] == "안녕"
        assert c.win.sent == [] and not [x for x in c.win.calls if x[0] in ("reply_text", "react")]


def reacts(c):
    return [x for x in c.win.calls if x[0] == "react"]


def test_react_checks_its_arguments_first():
    with chat("[상대] [오후 2:01] 안녕") as c:
        for kind in (None, "", "angry", "사랑"):
            assert code(lambda k=kind: c.b.react("a", "안녕", k)) == "invalid_args", kind
        assert code(lambda: c.b.react("a", "안녕", "like", remove=True)) == "invalid_args"
        assert not reacts(c)
        c.win.REACTIONS = ()
        assert code(lambda: c.b.react("a", "안녕", "like")) == "react_unsupported"
        assert code(lambda: c.b.react("a", "없는 말", remove=True)) == "react_unsupported", "before the room is read"


def test_react_on_the_one_message():
    with chat("[상대] [오후 2:01] 안녕", "[상대] [오후 2:05] 잘 지내?") as c:
        out = c.b.react("a", "안녕", "heart")
        assert out["reacted"] is True and out["removed"] is False and out["type"] == "heart" and out["verified"], out
        assert out["to"] == {"date": DAY, "time": "오후 2:01", "sender": "상대", "text": "안녕"} and "note" not in out
        (_, target, kind), = reacts(c)
        assert kind == "heart" and target["nth"] == 1 and target["of"] == 1
        out = c.b.react("a", "안녕", remove=True)
        assert out["reacted"] is False and out["removed"] is True and out["type"] is None, out
        assert reacts(c)[-1][2] is None, "remove hands the backend no kind"
        assert code(lambda: c.b.react("a", "없는 말", "like")) == "message_not_found"
        assert c.win.sent == [], "a reaction sends no message"


def test_react_with_several_fitting_messages_changes_nothing():
    with chat("[상대] [오후 2:01] ㅋㅋ", "[상대] [오후 2:03] ㅋㅋ") as c:
        out = c.b.react("a", "ㅋㅋ", "smile")
        assert out["reacted"] is False and out["ambiguous"] is True and len(out["candidates"]) == 2, out
        assert not reacts(c)
        assert c.b.react("a", "ㅋㅋ", "smile", time="오후 2:03")["reacted"] is True
        assert reacts(c)[-1][1]["nth"] == 2 and reacts(c)[-1][1]["of"] == 2


def test_react_asks_and_reports_an_unconfirmed_click():
    with room({"a": {**ROOM, "approve": True}}, win=Win(["[상대] [오후 2:01] 안녕"]), approve=False) as c:
        assert code(lambda: c.b.react("a", "안녕", "check")) == "not_approved"
        assert c.asked[-1] == ("방", "[react check] 상대: 안녕") and not reacts(c)
    with chat("[상대] [오후 2:01] 안녕") as c:
        c.win.react = lambda hwnd, target, kind: {"verified": False}
        out = c.b.react("a", "안녕", "wow")
        assert out["reacted"] is True and out["verified"] is False and "could not be confirmed" in out["note"], out
        c.win.react = lambda hwnd, target, kind: None
        assert c.b.react("a", "안녕", "wow")["verified"] is False


def test_unconfirmed_sends_stop_reactions_too():
    with chat("[상대] [오후 2:01] 안녕", defaults={"max_unconfirmed": 2}) as c:
        state = c.b.state()
        state["unconfirmed"] = 2
        c.b._save_state(state)
        assert code(lambda: c.b.react("a", "안녕", "like")) == "circuit_open" and not reacts(c)


def test_a_reaction_counts_as_a_send_for_the_limits_meant_for_clicks():
    with chat("[상대] [오후 2:01] 안녕", defaults={"max_per_minute": 2, "min_interval_s": 60}) as c:
        c.win.react = lambda hwnd, target, kind: {"verified": False}
        c.b.react("a", "안녕", "like")
        assert c.b.state()["unconfirmed"] == 1 and len(c.b.state()["sends"]) == 1, "an unconfirmed click counts"
        c.win.react = lambda hwnd, target, kind: {"verified": True}
        c.b.react("a", "안녕", remove=True)  # min_interval_s is for messages: no wait between reactions
        assert c.b.state()["unconfirmed"] == 0, "a confirmed one resets the count"
        assert code(lambda: c.b.react("a", "안녕", "like")) == "rate_limited", "the per-minute limit holds"
        c.clock.t += 61
        assert c.b.react("a", "안녕", "like")["reacted"] is True


run_all(globals(), "reply react")
