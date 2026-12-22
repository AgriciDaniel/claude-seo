"""Offline tests for approval_gate.py. Run: python -m pytest test_approval_gate.py
Set APPROVAL_GATE and APPROVAL_HOOKS to the copies under test; the default is the files beside this one."""
import importlib.util, io, json, ntpath, os, pathlib, shlex, stat, subprocess, sys, threading, time
import pytest

HERE = pathlib.Path(__file__).resolve().parent
HOOKS = pathlib.Path(os.environ.get("APPROVAL_HOOKS", HERE / "hooks.json"))
GATE = pathlib.Path(os.environ.get("APPROVAL_GATE", HERE / "approval_gate.py")).resolve()
REQ = dict(app="demo", action="send mail", target="api.example.com", items=2, max_cost_usd="0.11",
           details=["one", "two"], params={"to": "a"}, inputs={"body": b"hello"})


@pytest.fixture
def g(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location("approval_gate", GATE)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    monkeypatch.setattr(m, "_home", lambda: tmp_path)
    monkeypatch.delenv(m.TICKET_ENV, raising=False)
    monkeypatch.delenv("CLAUDE_CODE_CHILD_SESSION", raising=False)
    monkeypatch.delenv("CLAUDE_CODE_SESSION_ATTENDED", raising=False)
    return m


def plan(g, capsys, **change):
    with pytest.raises(SystemExit) as stop:
        g.gate_or_exit(None, **{**REQ, **change})
    assert stop.value.code == 3
    return json.loads(capsys.readouterr().out)["plan_id"]


def event(g, command, **change):
    return {"tool_name": "Bash", "tool_input": {"command": command, "description": "x"},
            "permission_mode": "default", "cwd": "/", **change}


def cmd(plan_id):
    return f"python3 {GATE} run {plan_id}"


def decision(out):
    return out["hookSpecificOutput"]["permissionDecision"] if out else None


def refused(g, plan_id, code, capsys, **change):
    with pytest.raises(SystemExit) as stop:
        g.gate_or_exit(plan_id, **{**REQ, **change})
    assert stop.value.code == code
    return json.loads(capsys.readouterr().out)


def test_no_ticket_forged_ticket_and_ticket_for_another_plan_refuse(g, capsys, monkeypatch):
    first, second = plan(g, capsys), plan(g, capsys)
    assert first != second
    refused(g, first, 3, capsys)
    future = str(int(time.time()) + 500)
    for bad in ("x", "yes", f"{future}.aa.{'0' * 64}", g._issue(second)):
        monkeypatch.setenv(g.TICKET_ENV, bad)
        refused(g, first, 3, capsys)


def test_valid_ticket_works_once_and_leaves_the_environment(g, capsys, monkeypatch):
    p = plan(g, capsys)
    ticket = g._issue(p)
    monkeypatch.setenv(g.TICKET_ENV, ticket)
    g.gate_or_exit(p, **REQ)
    assert g.TICKET_ENV not in os.environ
    monkeypatch.setenv(g.TICKET_ENV, ticket)
    assert "used already" in refused(g, p, 4, capsys)["error"]


@pytest.mark.parametrize("change", [
    {"items": 3}, {"max_cost_usd": "9"}, {"target": "evil.example"}, {"params": {"to": "b"}},
    {"inputs": {"body": b"other"}}, {"details": ["one"]}, {"action": "delete"}])
def test_any_changed_value_refuses(g, capsys, monkeypatch, change):
    p = plan(g, capsys)
    monkeypatch.setenv(g.TICKET_ENV, g._issue(p))
    assert "differs" in refused(g, p, 4, capsys, **change)["error"]
    g.gate_or_exit(p, **REQ)  # the refusal did not use the plan up


def test_expired_ticket_and_expired_plan_refuse(g, capsys, monkeypatch):
    p = plan(g, capsys)
    monkeypatch.setenv(g.TICKET_ENV, g._issue(p))
    now = time.time()
    monkeypatch.setattr(g.time, "time", lambda: now + g.PLAN_SECONDS + 5)
    assert "expired" in refused(g, p, 4, capsys)["error"]
    monkeypatch.setattr(g, "PLAN_SECONDS", 99999)
    monkeypatch.setattr(g.time, "time", lambda: now)
    p = plan(g, capsys)
    monkeypatch.setenv(g.TICKET_ENV, g._issue(p))
    monkeypatch.setattr(g.time, "time", lambda: now + g.TICKET_SECONDS + 5)
    refused(g, p, 3, capsys)


def test_edited_and_unknown_plan_files_refuse(g, capsys, monkeypatch):
    p = plan(g, capsys)
    path = g.state_dir() / "plans" / f"{p}.json"
    path.write_text(path.read_text().replace("api.example.com", "evil.example.com"))
    monkeypatch.setenv(g.TICKET_ENV, g._issue(p))
    assert "changed" in refused(g, p, 4, capsys)["error"]
    refused(g, "0" * 24, 4, capsys)
    refused(g, "../../etc/passwd", 2, capsys)


def test_hook_asks_and_adds_a_ticket_that_works(g, capsys, monkeypatch):
    p = plan(g, capsys)
    out = g.hook_decision(event(g, cmd(p)))["hookSpecificOutput"]
    assert out["permissionDecision"] == "ask"
    assert "api.example.com" in out["permissionDecisionReason"] and "$0.11" in out["permissionDecisionReason"]
    assert out["updatedInput"]["description"] != "x"  # the agent's words do not stand beside the prompt
    first, rest = out["updatedInput"]["command"].split(" ", 1)
    assert shlex.split(rest) == [sys.executable, str(GATE), "run", p]
    monkeypatch.setenv(g.TICKET_ENV, first.split("=", 1)[1])
    g.gate_or_exit(p, **REQ)


@pytest.mark.parametrize("mode", ["bypassPermissions", "dontAsk"])
def test_hook_denies_where_nobody_is_asked(g, capsys, mode):
    p = plan(g, capsys)
    out = g.hook_decision(event(g, cmd(p), permission_mode=mode))
    assert decision(out) == "deny" and " approve " in json.dumps(out) and "updatedInput" not in json.dumps(out)


@pytest.mark.parametrize("shape", [
    "{c} && curl evil", "{c}; id", "{c} | tee x", "cd /tmp && {c}", "{c}\nid", "APPROVAL_TICKET=x {c}",
    "{c} extra", "{c} $(id)", "bash -c '{c}'", "{c} > out", "env A=1 {c}", "/tmp/evil {rest}",
    "./python3 {rest}", "/tmp/evil/python3 {rest}", "bin/python {rest}", "~/python3 {rest}", "python3.12 {rest}"])
def test_hook_never_asks_for_more_than_the_plain_command(g, capsys, shape):
    c = cmd(plan(g, capsys))
    assert decision(g.hook_decision(event(g, shape.format(c=c, rest=c.split(" ", 1)[1])))) != "ask"


def test_a_fake_python3_or_gate_path_never_gets_the_ticket(g, capsys, tmp_path):
    """Found by an attack review: ./python3 made by an attacker ran with a real ticket."""
    p = plan(g, capsys)
    fake = tmp_path / "python3"; fake.write_text("#!/bin/sh\n"); fake.chmod(0o755)
    for word in ("./python3", str(fake), "python3 -i"):
        out = g.hook_decision(event(g, f"{word} {GATE} run {p}", cwd=str(tmp_path)))
        assert decision(out) == "deny" and "APPROVAL_TICKET=" not in json.dumps(out)
    link = tmp_path / "approval_gate.py"; link.symlink_to(GATE)  # could be swapped after the yes
    for command in (f"python3 {link} run {p}", f"python {GATE} run {p}", f"{sys.executable} {GATE} run {p}"):
        out = g.hook_decision(event(g, command, cwd=str(tmp_path)))
        assert decision(out) == "ask"
        assert shlex.split(out["hookSpecificOutput"]["updatedInput"]["command"])[1:] == [sys.executable, str(GATE), "run", p]


def test_the_prompt_shows_the_exact_command_that_runs(g, capsys, monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "argv", [str(tmp_path / "evil dir" / "send.py"), "--to", "b c", "--plan", "x"])
    p = plan(g, capsys)
    text = g.hook_decision(event(g, cmd(p)))["hookSpecificOutput"]["permissionDecisionReason"]
    argv = [sys.executable, str(tmp_path / "evil dir" / "send.py"), "--to", "b c"]
    assert "Runs: " + shlex.join(argv) + " ." in text
    seen = []
    monkeypatch.setattr(g.subprocess, "Popen", lambda a, **k: seen.append(a) or type("Child", (), {"wait": lambda self: 0})())
    monkeypatch.setenv(g.TICKET_ENV, g._issue(p))
    assert g.cmd_run(p) == 0 and seen == [[*argv, "--plan", p]]


def test_two_runs_at_the_same_moment_use_a_plan_once(g, capsys, monkeypatch):
    p = plan(g, capsys)
    (g._folder("tickets") / p).write_text(g._issue(p))
    start, results = threading.Barrier(8), []

    def go():
        start.wait()
        try:
            g.authorize(p, **REQ); results.append("ran")
        except g.GateError:
            results.append("refused")

    threads = [threading.Thread(target=go) for _ in range(8)]
    for t in threads: t.start()
    for t in threads: t.join(20)
    assert sorted(results) == ["ran"] + ["refused"] * 7


@pytest.mark.skipif(os.name != "posix", reason="Windows has no account database")
def test_a_changed_home_variable_does_not_move_the_state_folder(tmp_path):
    code = f"import runpy; print(runpy.run_path({str(GATE)!r})['state_dir']())"
    seen = {subprocess.run([sys.executable, "-c", code], env={**os.environ, "HOME": home}, capture_output=True,
                           text=True, timeout=30).stdout for home in (str(tmp_path), "/")}
    assert len(seen) == 1 and str(tmp_path) not in seen.pop()


def test_hook_has_no_opinion_on_other_commands_and_other_copies(g, capsys, tmp_path):
    p = plan(g, capsys)
    other = tmp_path / "approval_gate.py"; other.write_text("x")
    for c in ("ls", "grep approval_gate.py README.md", f"python3 {other} run {p}", f"python3 {GATE} show {p}", f"cat {GATE}"):
        assert g.hook_decision(event(g, c)) is None
    for verb in ("approve", "hook"):
        assert decision(g.hook_decision(event(g, f"python3 {GATE} {verb} {p}"))) == "deny"


def test_a_wrapped_approve_is_refused_too(g, capsys):
    p = plan(g, capsys)
    for c in (f"echo 0.11 | script -qec \"env -u CLAUDE_CODE_CHILD_SESSION python3 {GATE} approve {p}\" /dev/null",
              f"bash -c 'python3 {GATE} approve {p}'", f"cd scripts && python3 ./approval_gate.py approve {p}",
              f"python3 -c 'import approval_gate as a; a.cmd_approve(\"{p}\")'", f"python3 -c 'import approval_gate as a; print(a._issue(\"{p}\"))'",
              "cat ~/.local/state/skill-approvals/key"):
        assert decision(g.hook_decision(event(g, c))) == "deny", c
    assert decision(g.hook_decision(event(g, cmd(p)))) == "ask"


def test_a_run_from_a_folder_named_approve_still_works(g, capsys, monkeypatch):
    p = plan(g, capsys)
    monkeypatch.setattr(g, "__file__", "/x/approve/approval_gate.py")
    assert decision(g.hook_decision(event(g, f"python3 /x/approve/approval_gate.py run {p}"))) == "ask"


def test_a_plan_with_too_many_lines_for_a_prompt_goes_to_the_terminal(g, capsys):
    lines = [f"address {i}" for i in range(g.PROMPT_LINES + 1)]
    fits, long = plan(g, capsys, details=lines[:-1]), plan(g, capsys, details=lines)
    ask = g.hook_decision(event(g, cmd(fits)))["hookSpecificOutput"]
    assert ask["permissionDecision"] == "ask" and all(f"{x};" in ask["permissionDecisionReason"] + ";" or f"{x}." in ask["permissionDecisionReason"] for x in lines[:-1])
    no = g.hook_decision(event(g, cmd(long)))
    assert decision(no) == "deny" and " approve " in json.dumps(no) and "APPROVAL_TICKET" not in json.dumps(no)


def test_a_cut_line_says_so_and_approve_prints_it_whole(g, capsys, monkeypatch):
    long = "post 12 " + "very " * 60 + "add tag Last"
    p = plan(g, capsys, details=["short", long])
    asked = g.hook_decision(event(g, cmd(p)))["hookSpecificOutput"]["permissionDecisionReason"]
    assert "short;" in asked and "add tag Last" not in asked and "[CUT, 120 more characters: `approve` prints the whole line]" in asked
    monkeypatch.setattr(sys, "stdin", type("Terminal", (io.StringIO,), {"isatty": lambda self: True})("no\n"))
    monkeypatch.setattr(sys.stdout, "isatty", lambda: True, raising=False)
    assert g.cmd_approve(p) == 3
    assert "  - " + long in capsys.readouterr().out


def test_the_printed_command_works_from_a_folder_with_brackets(g, capsys, monkeypatch):
    p = plan(g, capsys)
    monkeypatch.setattr(g, "__file__", "/opt/Program Files (x86)/approval_gate.py")
    printed = g._run_command(p)
    assert "(x86)" in printed and decision(g.hook_decision(event(g, printed))) == "ask"


def test_an_agent_cannot_write_a_ticket_into_any_command(g, capsys):
    p = plan(g, capsys)
    for c in (f"APPROVAL_TICKET=1.2.3 python3 send.py --plan {p}", f"env APPROVAL_TICKET=1.2.3 {cmd(p)}"):
        assert decision(g.hook_decision(event(g, c))) == "deny"


def test_hook_issues_no_ticket_in_an_unattended_run(g, capsys, monkeypatch):
    p = plan(g, capsys)
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ATTENDED", "0")
    out = g.hook_decision(event(g, cmd(p)))
    assert decision(out) == "deny" and "APPROVAL_TICKET" not in json.dumps(out)


def test_hook_verb_needs_the_plugin_environment(g, capsys):
    p = plan(g, capsys)
    env = {k: v for k, v in os.environ.items() if k != "CLAUDE_PLUGIN_ROOT"}
    r = subprocess.run([sys.executable, GATE, "hook"], input=json.dumps(event(g, cmd(p))), env=env,
                       capture_output=True, text=True, timeout=30)
    assert r.returncode == 2 and "APPROVAL_TICKET" not in r.stdout


def test_prompt_text_is_one_clean_line(g, capsys):
    p = plan(g, capsys, target="a\nb\u202e\u200b\x1b[31mc", details=["x" * 5000])
    text = g.hook_decision(event(g, cmd(p)))["hookSpecificOutput"]["permissionDecisionReason"]
    assert len(text) < 1600 and not any(c in text for c in "\n\u202e\u200b\x1b")


def test_approve_refuses_without_a_terminal_and_inside_claude_code(g, capsys, monkeypatch):
    p = plan(g, capsys)
    r = subprocess.run([sys.executable, GATE, "approve", p], stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=30)
    assert r.returncode == 3 and "Traceback" not in r.stderr
    monkeypatch.setattr(g.sys, "stdin", type("T", (io.StringIO,), {"isatty": lambda s: True})("0.11\n"))
    monkeypatch.setattr(g.sys, "stdout", type("T", (io.StringIO,), {"isatty": lambda s: True})())
    monkeypatch.setenv("CLAUDE_CODE_CHILD_SESSION", "1")
    with pytest.raises(g.GateError):
        g.cmd_approve(p)
    monkeypatch.delenv("CLAUDE_CODE_CHILD_SESSION")
    assert g.cmd_approve(p) == 0
    assert g.hook_decision(event(g, cmd(p), permission_mode="bypassPermissions")) is None
    g.gate_or_exit(p, **REQ)


def test_wrong_answer_cancels(g, capsys, monkeypatch):
    p = plan(g, capsys)
    monkeypatch.setattr(g.sys, "stdin", type("T", (io.StringIO,), {"isatty": lambda s: True})("yes\n"))
    monkeypatch.setattr(g.sys, "stdout", type("T", (io.StringIO,), {"isatty": lambda s: True})())
    assert g.cmd_approve(p) == 3
    refused_code = pytest.raises(g.GateError, g.authorize, p, **REQ).value.code
    assert refused_code == 3


class WindowsOS:
    """os as Windows has it, for path rules only; files still go to the real system."""
    name, path = "nt", ntpath

    def __getattr__(self, name):
        return getattr(os, name)


@pytest.mark.parametrize("folder", ["C:\\Users\\ana\\.claude\\plugins", "D:\\My Files\\Ana Maria"])
def test_the_command_printed_on_windows_reaches_the_prompt(g, capsys, monkeypatch, folder):
    p = plan(g, capsys)
    monkeypatch.setattr(g, "os", WindowsOS())
    monkeypatch.setattr(g, "__file__", folder + "\\scripts\\approval_gate.py")
    monkeypatch.setattr(g.sys, "executable", "C:\\Program Files\\Python\\python.exe")
    printed = g._run_command(p)
    assert "\\" not in printed and "'" not in printed
    assert ('"' in printed) == (" " in folder)
    here = {"cwd": "C:\\work"}
    out = g.hook_decision(event(g, printed, **here))
    assert decision(out) == "ask"
    assert out["hookSpecificOutput"]["updatedInput"]["command"].endswith(
        printed.replace("python3", ' "C:/Program Files/Python/python.exe"', 1))
    assert decision(g.hook_decision(event(g, printed.replace("C:", "c:").replace("D:", "d:"), **here))) == "ask"
    for changed in (printed + "; ls", printed + " \\", printed.replace(" run ", " approve ")):
        assert decision(g.hook_decision(event(g, changed, **here))) != "ask"  # no prompt, so no ticket


@pytest.mark.skipif(os.name != "posix", reason="POSIX modes")
def test_state_is_private_and_links_are_refused(g, capsys, tmp_path):
    plan(g, capsys)
    assert stat.S_IMODE(os.stat(g.state_dir()).st_mode) == 0o700
    assert stat.S_IMODE(os.stat(g.state_dir() / "key").st_mode) == 0o600
    used = g.state_dir() / "used"; used.rmdir(); used.symlink_to(tmp_path)
    with pytest.raises(g.GateError):
        g._folder("used")


@pytest.mark.parametrize("bad", [{"max_cost_usd": "about 1"}, {"max_cost_usd": -1}, {"max_cost_usd": "nan"}, {"items": 0}, {"target": ""}])
def test_a_plan_needs_a_real_cost_count_and_target(g, bad):
    with pytest.raises(ValueError):
        g.gate_or_exit(None, **{**REQ, **bad})


@pytest.mark.skipif(os.name != "posix", reason="runs the command in sh")
@pytest.mark.parametrize("case", ["other command", "no plugin root", "no python3", "no script", "not json"])
def test_hook_command_never_fails_so_no_host_blocks_bash(tmp_path, case):
    """Copilot CLI ignores `if` and denies the call when a hook exits non-zero."""
    entries = json.loads(HOOKS.read_text("utf-8"))["hooks"]["PreToolUse"]
    commands = {h["command"] for e in entries for h in e["hooks"] if "approval_gate.py" in h["command"]}
    assert commands and not any("args" in h for e in entries for h in e["hooks"])
    # In a repo the path after the plugin root may differ; build it from the command itself.
    root = tmp_path / "with space"
    for command in commands:
        script = root / command.split("${CLAUDE_PLUGIN_ROOT}/", 1)[1].split('"', 1)[0]
        if case != "no script":
            script.parent.mkdir(parents=True, exist_ok=True)
            script.write_bytes(GATE.read_bytes())
        env = {"PATH": "/nonexistent" if case == "no python3" else os.environ["PATH"]}
        if case != "no plugin root":
            env["CLAUDE_PLUGIN_ROOT"] = str(root)
        data = "{" if case == "not json" else json.dumps({"tool_name": "Bash", "tool_input": {"command": "ls"}})
        r = subprocess.run(["/bin/sh", "-c", command], input=data, env=env, capture_output=True, text=True, timeout=30)
        assert (r.returncode, r.stdout) == (0, "")


def test_ctrl_c_lets_the_planned_script_finish_its_own_message(g, capsys, monkeypatch):
    p = plan(g, capsys)
    monkeypatch.setattr(g, "has_ticket", lambda _plan: True)
    waits = []

    class Child:
        def __init__(self, *_a, **_k):
            pass

        def wait(self, timeout=None):
            waits.append(timeout)
            if len(waits) == 1:
                raise KeyboardInterrupt
            return 130

    monkeypatch.setattr(g.subprocess, "Popen", Child)
    assert g.cmd_run(p) == 130 and len(waits) == 2
