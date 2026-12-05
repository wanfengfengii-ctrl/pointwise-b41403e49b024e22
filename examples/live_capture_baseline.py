"""Exercise the original capture contract with a delayed observation response."""
import json
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory

from examples.demo import dispatch_picture, expect, prepare, running, show_picture
from tests.support import SampleGates


def run_example(directory, *, reopen):
    program = directory / "exhibition.sqlite"
    screens = directory / "screens.sqlite"
    gates = SampleGates()
    with ExitStack() as stack:
        control = stack.enter_context(running("control", db_path=program, display_path=screens))
        observer = stack.enter_context(running("observer", display_path=screens, observation_gate=gates))
        signer = stack.enter_context(running("signer", db_path=program, source=observer))
        day = prepare(control)
        expect(control, "/open", body={"session": day["session"]})
        p = show_picture(control, day, "A", "P", "P1")["presentation"]
        r = show_picture(control, day, "B", "R", "R1")["presentation"]
        next_picture, next_action = ("P", "P2") if reopen else ("X", "X1")
        dispatch_picture(control, day, "A", next_picture, next_action)
        fields = {"capture": "historical", "left": "A", "right": "B"}
        with ThreadPoolExecutor(max_workers=1) as pool, gates.hold(
            ("after", "A"), ("after", "B"), ("after", "A"),
        ) as (first, middle, last):
            future = pool.submit(expect, signer, "/capture", body=fields)
            first.wait()
            first.release.set()
            middle.wait()
            middle.release.set()
            last.wait()
            if reopen:
                expect(control, "/device/reopen", body={"screen": "A"})
                blank = expect(control, "/observe", query={"screen": "A"})["sample"]
                if blank is not None:
                    raise AssertionError(f"Expected an empty screen after reopening, got {blank!r}")
            expect(control, "/present", body={"screen": "A", "action": next_action})
            actual = expect(control, "/observe", query={"screen": "A"})["sample"]
            last.release.set()
            signed = future.result(timeout=20)
        if signed["state"] != "issued" or not signed["artifact"]:
            raise AssertionError(f"Expected the original historical capture to succeed, got {signed!r}")
        artifact = signed["artifact"]
        expected_pair = [(side["screen"], side["picture"], side["occurrence"]) for side in (p, r)]
        pair = [(side["screen"], side["picture"], side["occurrence"]) for side in artifact["origins"]]
        if pair != expected_pair or (actual["picture"], actual["occurrence"]) != (next_picture, p["occurrence"] + 1):
            raise AssertionError(f"Historical pair and actual screen disagree with the scenario: {pair!r}, {actual!r}")
        closed = expect(control, "/close", body={"session": day["session"]})
        stored = expect(signer, "/retrieve", query={"number": artifact["number"]})
        if closed["signatures"] != [artifact["number"]] or stored["artifact"] != artifact:
            raise AssertionError("The historical signature was not preserved in the closeout")
        return {"reopened": reopen, "signed": pair, "current_A": [actual["picture"], actual["occurrence"]],
                "closeout": closed["signatures"]}


def main():
    for reopen in (False, True):
        with TemporaryDirectory(prefix="qinghe-capture-example-") as directory:
            print(json.dumps(run_example(Path(directory), reopen=reopen), ensure_ascii=False))


if __name__ == "__main__":
    main()
