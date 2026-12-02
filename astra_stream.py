"""Local stdio Codex app-server transport; no network listener or copied token."""
import json
from PySide6.QtCore import QObject, QProcess, Signal


class AstraStream(QObject):
    delta = Signal(str)
    completed = Signal()
    failed = Signal(str)

    def __init__(self, executable, cwd, parent=None):
        super().__init__(parent)
        self.executable, self.cwd = executable, str(cwd)
        self.p = None
        self.ready = False
        self.active = False
        self.buffer = b""
        self.serial = 0
        self.requests = {}
        self.thread_id = None
        self.prompt = None
        self.model = "gpt-6.2-astra"
        self.turn_id = None

    def start(self):
        if self.p or not self.executable:
            return
        p = QProcess(self)
        self.p = p
        p.setProgram(self.executable)
        args = ["app-server", "--listen", "stdio://"]
        for feature in ("apps", "plugins", "shell_tool", "computer_use", "browser_use", "hooks"):
            args.extend(["--disable", feature])
        p.setArguments(args)
        p.setWorkingDirectory(self.cwd)
        p.started.connect(lambda: self.send("initialize", {"clientInfo": {
            "name": "underpin_call_companion", "version": "0.2.0"}}, "init"))
        p.readyReadStandardOutput.connect(lambda: self.read(p))
        p.readyReadStandardError.connect(lambda: p.readAllStandardError())
        p.finished.connect(lambda *_: self.exited(p))
        p.errorOccurred.connect(lambda _: self.exited(p) if p.state() == QProcess.NotRunning else None)
        p.start()

    def send(self, method, params, purpose=None):
        msg = {"method": method, "params": params}
        if purpose:
            self.serial += 1
            msg["id"] = self.serial
            self.requests[self.serial] = purpose
        self.p.write((json.dumps(msg) + "\n").encode())

    def ask(self, prompt):
        self.active = True
        self.prompt = prompt
        self.thread_id = self.turn_id = None
        if not self.p:
            self.start()
        if self.ready:
            self.begin_thread()

    def begin_thread(self):
        self.send("thread/start", {"model": self.model, "ephemeral": True,
            "cwd": self.cwd, "sandbox": "read-only", "approvalPolicy": "never",
            "baseInstructions": "Answer the provided question. Do not use tools or access files.",
            "config": {"model_reasoning_effort": "low", "web_search": "disabled"}}, "thread")

    def read(self, p):
        if p is not self.p:
            return
        self.buffer += bytes(p.readAllStandardOutput())
        while b"\n" in self.buffer:
            line, self.buffer = self.buffer.split(b"\n", 1)
            try:
                self.handle(json.loads(line))
            except (ValueError, KeyError, TypeError):
                continue

    def handle(self, msg):
        if "id" in msg and "method" in msg:
            # Never authorize tools, approvals or requests for additional input.
            self.p.write((json.dumps({"id": msg["id"], "error": {
                "code": -32601, "message": "Call companion does not support tool requests"}})+"\n").encode())
            return
        purpose = self.requests.pop(msg.get("id"), None)
        if purpose:
            if purpose == "interrupt":
                return  # A late cancellation acknowledgement cannot fail the replacement.
            if "error" in msg:
                self.fail(str(msg["error"]))
                return
            result = msg.get("result", {})
            if purpose == "init":
                self.send("initialized", {})
                self.ready = True
                if self.active:
                    self.begin_thread()
            elif purpose == "thread" and self.active:
                self.thread_id = result["thread"]["id"]
                self.send("turn/start", {"threadId": self.thread_id, "effort": "low",
                    "input": [{"type": "text", "text": self.prompt}]}, "turn")
            elif purpose == "turn" and self.active:
                self.turn_id = result.get("turn", {}).get("id")
            return
        params = msg.get("params", {})
        if not self.active or params.get("threadId") != self.thread_id:
            return
        if msg.get("method") == "item/agentMessage/delta":
            self.delta.emit(params["delta"])
        elif msg.get("method") == "turn/completed":
            turn = params["turn"]
            self.active = False
            if turn.get("status") == "completed":
                self.completed.emit()
            else:
                self.failed.emit(str(turn.get("error") or turn.get("status")))

    def fail(self, message):
        self.stop()
        self.failed.emit(message)

    def cancel_turn(self):
        """Interrupt an outdated answer but keep the initialized connection warm."""
        if self.p and self.ready and self.thread_id and self.turn_id:
            old_thread, old_turn = self.thread_id, self.turn_id
            self.active = False
            self.thread_id = self.turn_id = self.prompt = None
            self.requests.clear()
            self.send("turn/interrupt", {"threadId": old_thread, "turnId": old_turn}, "interrupt")
        else:
            self.stop()

    def exited(self, p):
        if p is not self.p:
            return
        was_active = self.active
        self.p = None
        self.ready = self.active = False
        self.buffer = b""
        self.requests.clear()
        if was_active:
            self.failed.emit("Codex connection closed. Check sign-in and try again.")
        p.deleteLater()

    def stop(self):
        p, self.p = self.p, None
        self.active = self.ready = False
        self.thread_id = self.prompt = None
        self.turn_id = None
        self.requests.clear()
        self.buffer = b""
        if p:
            p.kill()
            p.waitForFinished(2000)
            p.deleteLater()
