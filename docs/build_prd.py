"""Assemble docs/PRD.md from the template, the .mmd sources and measured results."""
import json, re, subprocess, sys, os
here = os.path.dirname(os.path.abspath(__file__))
root = os.path.dirname(here)
res = json.load(open(sys.argv[1] if len(sys.argv) > 1 else os.path.join(root, "bench_out4/results.json")))
mc = json.load(open(os.path.join(root, "bench/montecarlo.json")))
PAIRS = [{'u0', 'u1'}, {'u2', 'u5'}, {'u4', 'u6'}, {'u1', 'u7'}]
S = res["schemes"]
kp = {k.split()[1]: v for k, v in S.items() if k.startswith("KeyPrint")}
s1, s2, s3 = S["S1 one key over whole file"], S["S2 CENC-style (payload only)"], S["S3 re-encode per recipient"]
mb = lambda b: f"{b / 1e6:.1f}"

def timings():
    rows = ["| Scheme | Sender time (s) | Master on sender (MB) | File sent per recipient (MB) | Times plain | Add a recipient | Container readable by ffprobe | PSNR vs source (dB) |",
            "|---|---|---|---|---|---|---|---|"]
    rows.append(f"| S1 one key over whole file | {s1['sender_s']} | {mb(s1['bytes'])} | {mb(s1['bytes'])} | 1.00 | 0 s | no | n/a |")
    rows.append(f"| S2 CENC-style, payload only | {s2['sender_s']} | {mb(s2['bytes'])} | {mb(s2['bytes'])} | 1.00 | 0 s | **yes** (codec, size, duration visible) | n/a |")
    rows.append(f"| S3 watermark and re-encode per recipient | {s3['sender_s_per_recipient']} per recipient | none | {mb(s3['bytes_per_recipient'])} | {s3['x_size_per_recipient']:.2f} | {s3['add_recipient_s']} s (a full encode) | depends on wrapper | n/a |")
    for k, v in kp.items():
        label = {"light": "KeyPrint light (40% dual)", "balanced": "KeyPrint balanced (65% dual)", "strict": "KeyPrint strict (100% dual, AACS-style)"}[k]
        rows.append(f"| {label} | {v['sender_s']} | {mb(v['master_bytes'])} | {mb(v['recipient_file_bytes'])} | {v['x_size_recipient']:.2f} | {v['add_recipient_s']} s | no | {v['psnr_recipient_db']} (plain: {v['psnr_plain_encode_db']}) |")
    return "### 11.1 Timings, sizes, quality\n\n" + "\n".join(rows)

def comparison():
    rows = ["| Scheme | Sender time (s) | Per-recipient file (MB) | Extra work to add one recipient | Metadata exposed | Can name a leaker |",
            "|---|---|---|---|---|---|",
            f"| S1 one key over whole file | {s1['sender_s']} | {mb(s1['bytes'])} | none | no | no |",
            f"| S2 CENC-style | {s2['sender_s']} | {mb(s2['bytes'])} | none | yes | no |",
            f"| S3 re-encode per recipient | {s3['sender_s_per_recipient']} each | {mb(s3['bytes_per_recipient'])} | {s3['add_recipient_s']} s encode | depends | yes (needs a server or a phone encode per person) |"]
    for k, v in kp.items():
        rows.append(f"| KeyPrint {k} | {v['sender_s']} once | {mb(v['recipient_file_bytes'])} | {v['add_recipient_s']} s export | no | yes, see 11.2 |")
    return "\n".join(rows) + "\n\nS1 to S3 are minimal implementations I wrote for this comparison, not the commercial products they are named after."

def tracing():
    out = ["### 11.2 Tracing a leaked copy\n", "Each cell: how often the real leaker was ranked first / named by the accusation rule (threshold in the last column) / innocent people accused, over the trials shown. z values are of the true leaker.\n",
           "| Profile | Attack | Ranked first | Named | Innocents accused | z of true leaker | Threshold z |", "|---|---|---|---|---|---|---|"]
    for k, v in kp.items():
        thr = v["tracing"]["leaker_not_on_list"]["threshold"]
        for a, name in (("crf30", "re-encode CRF 30"), ("half", "half size, scaled back, CRF 30"), ("tone", "brightness, contrast, noise, CRF 30")):
            t = v["tracing"][a]
            out.append(f"| {k} ({v['dual_segments']} dual) | {name} | {t['ranked_first']} | {t['accused_correctly']} | {t['wrong_accusations']} | {', '.join(map(str, t['z_of_true_leaker']))} | {thr} |")
        l = v["tracing"]["leaker_not_on_list"]; c = v["tracing"]["collusion_2"]
        out.append(f"| {k} | leaker **not** on the list | n/a | n/a | {len(l['accused'])} | best innocent z {l['best_innocent_z']} | {thr} |")
        out.append(f"| {k} | two recipients average their copies, CRF 30 | both ranked top two: {c['top2_correct']} | formally accused in {sum(1 for x in c['formally_accused'] if x)} of 4 | {sum(1 for x, pr in zip(c['formally_accused'], PAIRS) for u in x if u not in pr)} | n/a | {thr} |")
    return "\n".join(out)

def montecarlo():
    sl, tc = mc["single_leaker"], mc["two_colluders"]
    out = ["### 11.3 How many dual segments are needed (Monte Carlo, no video)\n",
           "Smallest number of dual segments for which the real leaker is named at least 99% of the time while the chance of accusing any innocent person stays at or below 1 in a million. Uniform code words are `t = 0.5`; smaller `t` is the textbook Tardos bias.\n",
           "| Code bias t | Recipients | 0% bit errors | 5% | 10% |", "|---|---|---|---|---|"]
    for t in ("0.5", "0.2", "0.05"):
        for N in (10, 100):
            out.append(f"| {t} | {N} | " + " | ".join(str(sl[f't={t} N={N} err={e}']) for e in ("0.0", "0.05", "0.1")) + " |")
    out.append("\nTwo colluders who pick freely where their copies differ, 5% bit errors, 10 recipients, segments needed to name at least one of them: " +
               ", ".join(f"t={t}: {tc[f't={t} N=10 err=0.05']}" for t in ("0.5", "0.2", "0.05")) + ".")
    c39 = mc["catch_at_39"]
    out.append(f"\nWith exactly 39 dual segments and no errors, the leaker is named {c39['t=0.5 N=10 err=0']*100:.0f}% of the time with uniform codes (10 recipients) but only {c39['t=0.05 N=10 err=0']*100:.0f}% with t = 0.05. This is why the default is uniform codes.")
    return "\n".join(out)

def tests():
    p = subprocess.run([sys.executable, "-m", "pytest", "--collect-only", "-q", "tests"], cwd=root, capture_output=True, text=True, env={**os.environ, "PYTHONPATH": root})
    files = {}
    for line in p.stdout.splitlines():
        if "::" in line:
            files.setdefault(line.split("::")[0], []).append(line.split("::")[1])
    out = [f"{sum(len(v) for v in files.values())} tests in total."]
    for f, names in files.items():
        out.append(f"\n`{f}` ({len(names)}): " + ", ".join(f"`{n}`" for n in names))
    return "\n".join(out)

def metric(key):
    prof, m = key.split(".", 1)
    if prof == "all":
        n = wrong = 0
        for v in kp.values():
            for a in ("crf30", "half", "tone"):
                n += int(v["tracing"][a]["ranked_first"].split("/")[1]); wrong += v["tracing"][a]["wrong_accusations"]
            n += 1; wrong += len(v["tracing"]["leaker_not_on_list"]["accused"])
        return f"{wrong} in {n} trials"
    v = kp[prof]
    if m == "psnr_loss":
        return f"{v['psnr_plain_encode_db'] - v['psnr_recipient_db']:.1f}"
    if m == "rank1_all":
        a = [v["tracing"][x]["ranked_first"] for x in ("crf30", "half", "tone")]
        return f"{sum(int(x.split('/')[0]) for x in a)} of {sum(int(x.split('/')[1]) for x in a)}"
    return str(v[m])

t = open(os.path.join(here, "PRD.template.md")).read()
t = re.sub(r"\{\{mmd:(\w+)\}\}", lambda m: "```mermaid\n" + open(os.path.join(here, "mmd", m.group(1) + ".mmd")).read().strip() + "\n```", t)
t = re.sub(r"\{\{m:([\w.]+)\}\}", lambda m: metric(m.group(1)), t)
for name, fn in (("table:timings", timings), ("table:tracing", tracing), ("table:comparison", comparison), ("table:montecarlo", montecarlo), ("tests", tests)):
    t = t.replace("{{" + name + "}}", fn())
left = re.findall(r"\{\{[^}]+\}\}", t)
assert not left, left
open(os.path.join(here, "PRD.md"), "w").write(t)
print("PRD.md written,", len(t.splitlines()), "lines")
