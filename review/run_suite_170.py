"""Run each test group from the release in a separate process with the original CLI calls."""

from pathlib import Path
import concurrent.futures, inspect, json, shutil, subprocess, sys, re

sys.path.insert(0, str(Path("tests").resolve()))
import run_tests as t


def case(name):
    if name == "browser":
        fresh = t.project("browser")
        t.build(fresh)
        ren = t.project("browser-renumbered")
        t.build(ren)
        t.sync(ren, "--renumber", "3=4", "4=5")
        t.build(ren)
        t.t_browser(fresh, ren)
    elif name == "check_140":
        import check_140

        data = check_140.run(t, True)
        Path("../final170-results.json").write_text(
            json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    else:
        getattr(t, name)()
    assert t.RESULTS and all(p for _, p in t.RESULTS)


def run(name):
    proc = subprocess.run(
        [sys.executable, "-B", "-X", "utf8", __file__, name],
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    output = proc.stdout + proc.stderr
    print(name, proc.returncode, output.count("PASS  "), flush=True)
    if proc.returncode:
        print(output[-1200:])
    return proc.returncode, output


try:
    if len(sys.argv) > 1:
        case(sys.argv[1])
    else:
        src = inspect.getsource(t.main)
        groups = re.findall(r"^    (t_\w+)\(\)", src, re.M) + ["check_140", "browser"]
        assert set(groups) == {n for n in vars(t) if n.startswith("t_") and n != "t_browser"} | {
            "check_140",
            "browser",
        }
        priority = [
            "t_codex_170",
            "t_codex_160",
            "t_codex_150",
            "t_fuzz",
            "t_v114",
            "t_v115",
            "t_v116",
            "check_140",
            "t_codex_130",
            "t_v113",
            "t_codex_120",
            "t_v112",
        ]
        order = priority + [g for g in groups if g not in priority]
        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
            results = dict(zip(order, pool.map(run, order)))
        log = "".join(results[g][1] for g in groups)
        n = sum(l.startswith("PASS  ") for l in log.splitlines())
        fail = sum(rc != 0 for rc, _ in results.values())
        summary = f"{n}/{n} passed" if not fail else f"failed groups: {fail}"
        Path("../final170-suite.log").write_text(log + "\n" + summary + "\n", encoding="utf-8")
        print(summary)
        assert fail == 0 and n == 574
finally:
    shutil.rmtree(t.TMP, ignore_errors=True)
