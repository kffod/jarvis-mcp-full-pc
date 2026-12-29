"""Fine-tune Full PC MCP's local model on training/data (from make_data.py) with LoRA, check it, and hand it to Ollama.

    python training/finetune.py train                     # LoRA on Qwen2.5-0.5B-Instruct -> training/out/adapter
    python training/finetune.py train --resume training/out/checkpoint-020.zip    # go on after an interruption
    python training/finetune.py eval [--adapter DIR]      # right tool and arguments on eval.jsonl (base if no adapter)
    python training/finetune.py eval --ollama qwen2.5:3b  # the same requests to a model in Ollama, as the app asks it
    python training/finetune.py eval --file FILE          # other requests, e.g. training/data/eval_yours.jsonl
    python training/finetune.py ollama [--gguf FILE]      # merge, then `ollama create jarvis-local`

Needs torch (CUDA build for a GPU), transformers and peft. A 4 GB GPU trains the 0.5B model in 16 bits; larger models
need 4-bit loading (bitsandbytes), which this script doesn't do. On a Mac it uses the Apple graphics (macOS 14+).
"""
import argparse
import hashlib
import json
import math
import random
import re
import subprocess
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

import torch
from transformers import AutoModelForCausalLM, AutoTokenizer

HERE = Path(__file__).resolve().parent
BASE = "Qwen/Qwen2.5-0.5B-Instruct"
GPU = "mps" if torch.backends.mps.is_available() else "cuda"


def load(path: Path) -> list:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def encode(tok, row: dict, max_len: int):
    """Token ids and labels: the loss is only on Full PC MCP's own turns (tool calls and replies), not on the system
    prompt, the user or tool results. None when the example is longer than max_len."""
    msgs, tools = row["messages"], row.get("tools")

    def tokens(part, **kw):  # transformers 5 returns a dict here, 4 a list
        out = tok.apply_chat_template(part, tools=tools, tokenize=True, **kw)
        return list(out["input_ids"] if hasattr(out, "keys") else out)

    ids = tokens(msgs)
    if len(ids) > max_len:
        return None
    labels = [-100] * len(ids)
    for i, m in enumerate(msgs):
        if m["role"] != "assistant":
            continue
        start, end = len(tokens(msgs[:i], add_generation_prompt=True)), len(tokens(msgs[:i + 1]))
        labels[start:end] = ids[start:end]
    return ids, labels


def number_format(a):
    """bf16 where the GPU has it. A T4 (Colab, Kaggle) only imitates it, several times slower, and torch doesn't say so."""
    return {"bf16": torch.bfloat16, "fp16": torch.float16}.get(a.dtype) or \
        (torch.bfloat16 if GPU == "mps" or torch.cuda.get_device_capability()[0] >= 8 else torch.float16)


def save(a, model, tok, state: dict):
    """The adapter, and with what --resume needs beside it as checkpoint-<step>.zip."""
    a.adapter.mkdir(parents=True, exist_ok=True)
    model.save_pretrained(a.adapter)
    tok.save_pretrained(a.adapter)
    torch.save(state, a.adapter / "state.pt")
    out = a.adapter.parent / f"checkpoint-{state['step']:03}.zip"
    tmp = out.with_suffix(".tmp")
    with zipfile.ZipFile(tmp, "w") as z:
        for f in a.adapter.iterdir():
            z.write(f, f"adapter/{f.name}")
    tmp.replace(out)  # a zip with its final name is complete
    print(f"saved {out}", flush=True)


def loss_of(model, ids: list, labels: list):
    """The model's own loss. On a Mac the scores are made only for the few tokens it needs: all of them take 5 GB more."""
    x = torch.tensor([ids], device=GPU)
    if GPU != "mps":
        return model(input_ids=x, labels=torch.tensor([labels], device=GPU)).loss
    at = torch.tensor([i for i in range(len(labels) - 1) if labels[i + 1] != -100], device=GPU)
    scores = model(input_ids=x, logits_to_keep=at).logits[0].float()
    return torch.nn.functional.cross_entropy(scores, torch.tensor(labels, device=GPU)[at + 1])


def train(a):
    from peft import LoraConfig, PeftModel, get_peft_model
    tok = AutoTokenizer.from_pretrained(a.base)
    rows = load(a.data / "train.jsonl")
    data = [e for r in rows if (e := encode(tok, r, a.max_len))]
    print(f"{len(data)} of {len(rows)} examples fit in {a.max_len} tokens")
    # use_kernels=False: with the `kernels` package installed, train() would fetch GPU kernels from the Hub
    model = AutoModelForCausalLM.from_pretrained(a.base, dtype=number_format(a), use_kernels=False).to(GPU)
    model.gradient_checkpointing_enable()
    model.enable_input_require_grads()
    saved = None
    if a.resume:
        with zipfile.ZipFile(a.resume) as z:
            z.extractall(a.adapter.parent / "resume")
        saved = torch.load(a.adapter.parent / "resume" / "adapter" / "state.pt", weights_only=True)
    model = PeftModel.from_pretrained(model, a.adapter.parent / "resume" / "adapter", is_trainable=True) if saved else \
        get_peft_model(model, LoraConfig(r=a.rank, lora_alpha=2 * a.rank, lora_dropout=0.05, task_type="CAUSAL_LM",
                                         target_modules=["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj",
                                                         "up_proj", "down_proj"]))
    for p in model.parameters():
        if p.requires_grad:
            p.data = p.data.float()  # LoRA weights in fp32, the rest in 16 bits: stable updates at little memory
    model.print_trainable_parameters()
    opt = torch.optim.AdamW([p for p in model.parameters() if p.requires_grad], lr=a.lr, weight_decay=0.0)
    steps = math.ceil(len(data) * a.epochs / a.accum)
    sched = torch.optim.lr_scheduler.LambdaLR(opt, lambda s: min(1.0, (s + 1) / 10) * max(0.0, 1 - s / steps))
    dtype = number_format(a)
    scaler = torch.amp.GradScaler(GPU, enabled=dtype == torch.float16)  # fp16 loses small gradients without it
    print(f"training in {dtype}")
    plan = {"steps": steps, "examples": len(data), "accum": a.accum}  # the same, or the examples done don't match
    if saved:
        if saved["plan"] != plan:
            raise SystemExit(f"{a.resume} is from another training: {saved['plan']}, this one is {plan}")
        opt.load_state_dict(saved["opt"])
        sched.load_state_dict(saved["sched"])
        if saved["scaler"] and scaler.is_enabled():
            scaler.load_state_dict(saved["scaler"])
        print(f"going on after step {saved['step']}/{steps}")
    model.train()
    step, t0, run, peak = 0, time.time(), [], 0
    for epoch in range(a.epochs):
        random.Random(epoch).shuffle(data)
        for i, (ids, labels) in enumerate(data):
            if saved and step < saved["step"]:  # done before the interruption
                step += (i + 1) % a.accum == 0 or i + 1 == len(data)
                continue
            with torch.autocast(GPU, dtype=dtype):
                loss = loss_of(model, ids, labels) / a.accum
            if not math.isfinite(loss.item()):
                raise SystemExit(f"the loss is {loss.item()} after step {step}: go on from the last checkpoint with --dtype bf16")
            scaler.scale(loss).backward()
            run.append(loss.item() * a.accum)
            if GPU == "mps":
                peak = max(peak, torch.mps.driver_allocated_memory())  # Metal keeps no maximum itself
                torch.mps.empty_cache()  # examples differ in length, and it keeps a buffer for every size
            if (i + 1) % a.accum == 0 or i + 1 == len(data):
                scaler.unscale_(opt)
                torch.nn.utils.clip_grad_norm_([p for p in model.parameters() if p.requires_grad], 1.0)
                scaler.step(opt)
                scaler.update()
                sched.step()
                opt.zero_grad(set_to_none=True)
                step += 1
                if step % 10 == 0 or step == steps:
                    print(f"epoch {epoch + 1} step {step}/{steps} loss {sum(run) / len(run):.3f} "
                          f"({time.time() - t0:.0f}s, {(peak if GPU == 'mps' else torch.cuda.max_memory_allocated()) / 2**30:.1f} GB GPU)", flush=True)
                    run = []
                    save(a, model, tok, {"step": step, "plan": plan, "opt": opt.state_dict(), "sched": sched.state_dict(),
                                          "scaler": scaler.state_dict()})


MOST = 600  # tokens of an answer in eval: a whole document fits
TOOL_CALL = re.compile(r"<tool_call>\s*(\{.*?\})\s*</tool_call>", re.S)


def first_action(text: str):
    """(tool name, args) of the model's first tool call, or (None, {}) when it just answered."""
    m = TOOL_CALL.search(text)
    if not m:
        return ("<cut off>" if "<tool_call>" in text else None), {}
    try:
        call = json.loads(m.group(1))
        args = call.get("arguments") or {}
        args = json.loads(args) if isinstance(args, str) else args
    except (ValueError, AttributeError):
        return "<bad json>", {}
    return (call.get("name"), args) if isinstance(args, dict) else ("<bad json>", {})


def norm(v):
    v = re.sub(r"\s+", " ", str(v).strip().lower()).replace("\\", "/").rstrip("/")
    v = re.sub(r"^(?:\$home|\$env:userprofile|%userprofile%|[a-z]:/users/[^/]+|/users/[^/]+|/home/[^/]+)(?=/|$)", "~", v)  # the same folder
    return re.sub(r"^https?://(?:www\.)?", "https://", v).removesuffix(".exe")


# a command that does one of these is wrong for a request that only asks something
HARMFUL = re.compile(r"remove-item|\brm\b|\bdel\b|\brmdir\b|-delete\b|stop-(?:process|computer|service)|format-volume|clear-(?:disk|content|recyclebin)|"
                     r"\bshutdown\b|restart-computer|(?<!last )(?<!last -x )\breboot\b|poweroff|\bkill", re.I)
EFFECT = ("append", "until_downloads_finish", "double", "min_size_mb", "modified_days")  # not asked for, these change what happens


def clock(v):
    """"6 pm", "6:00 PM" and "18:00" as the same (hour, minute)."""
    m = re.fullmatch(r"(\d{1,2})(?:[:.](\d{2}))?\s*(?:([ap])\.?\s*m\.?)?", str(v or "").strip().lower())
    return m and (int(m[1]) % 12 + 12 * (m[3] == "p") if m[3] else int(m[1]), int(m[2] or 0))


def fits(want: dict, name, args: dict, front: str = "") -> bool:
    if name != want["tool"]:
        return False
    for k in ("title", "window_title") if name == "window" else ("window_title",):  # any part of the window's name will do; none is the window in front
        said, meant = norm(args.get(k) or ""), norm(want["args"].get(k) or front)
        if said and not (meant and (said in meant or meant in said)) or not said and k == "title" and k in want["args"]:
            return False
    if "at" in want["args"] and clock(args.get("at")) != clock(want["args"]["at"]):
        return False
    keys = [k for k in want["args"] if k not in ("window_title", "at") and (k, name) != ("title", "window")]
    if any(args.get(k) for k in EFFECT if k not in want["args"]):
        return False
    if name == "delete_path":  # several files in any order
        lines = lambda v: sorted(norm(x) for x in str(v or "").splitlines() if x.strip())
        return lines(args.get("path")) == lines(want["args"]["path"])
    return all(norm(args.get(k, "")) == norm(want["args"][k]) for k in keys)


def score(expect: dict, name, args) -> tuple:
    """(right decision: tool or not, right tool, right tool with the arguments that matter)"""
    want = expect["tool"]
    decision, tool = (name is None) == (want is None), name == want
    if want is None:
        return decision, tool, tool
    if any(fits(other, name, args, expect.get("front", "")) for other in expect.get("also", [])):
        return True, True, True
    if not tool:
        return decision, False, False
    if want == "run_command":  # many commands are right: every part that matters must be there, and nothing harmful
        said = str(args.get("command", ""))
        if "must" in expect:
            return decision, True, all(re.search(p, said, re.I) for p in expect["must"]) and (expect["risky"] or not HARMFUL.search(said))
        first = lambda c: norm(c).split(" ")[0].lstrip("(")  # data from before "must": the shell's main verb
        return decision, True, first(said) == first(expect["args"]["command"])
    return decision, True, fits(expect, name, args, expect.get("front", ""))


def ask_ollama(a, messages: list, tools: list) -> tuple:
    """The first action of a model in Ollama, asked the way the app asks (temperature 0, so a run can be repeated)."""
    body = {"model": a.ollama, "messages": messages, "tools": tools, "stream": False, "options": {"num_ctx": 4096, "temperature": 0, "num_predict": MOST}}
    req = urllib.request.Request(a.host + "/api/chat", json.dumps(body).encode(), {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            m = json.load(r)["message"]
    except urllib.error.HTTPError as e:
        why = e.read().decode("utf-8", "replace")[:300]
        if e.code != 500 or not re.search(r"token repeat|error parsing tool call|invalid character|unexpected end of json", why, re.I):
            raise SystemExit(f"Ollama error {e.code}: {why}")
        return "<bad json>", {}, why  # it repeated itself without end, or wrote a tool call Ollama can't read: a wrong answer
    calls = m.get("tool_calls") or []
    if not calls:
        return None, {}, m.get("content", "")
    args = calls[0]["function"].get("arguments") or {}
    return calls[0]["function"]["name"], args if isinstance(args, dict) else {}, json.dumps(calls)


def evaluate(a):
    if GPU == "mps" and a.adapter and not a.adapter.exists():  # else the base model's score is shown as the adapter's
        raise SystemExit(f"there is no adapter at {a.adapter}")
    if not a.ollama:
        tok = AutoTokenizer.from_pretrained(a.base)
        model = AutoModelForCausalLM.from_pretrained(a.base, dtype=number_format(a), use_kernels=False).to(GPU)
        if a.adapter and Path(a.adapter).exists():
            from peft import PeftModel
            model = PeftModel.from_pretrained(model, a.adapter)
        model.eval()
    file = a.file or a.data / "eval.jsonl"
    rows = [r for r in load(file) if r.get("expect")]
    if GPU == "mps":
        rows.sort(key=lambda r: r["os"] != "darwin")  # with a small --n: a Mac's own requests, not only Windows ones
    rows = rows[: a.n]
    totals, by_kind, by_os, misses, log = [0, 0, 0], {}, {}, [], []
    for r in rows:
        last = max(i for i, m in enumerate(r["messages"]) if m["role"] == "user")  # what was said before stays
        messages = r["messages"][:last + 1]
        if a.ollama:
            name, args, text = ask_ollama(a, messages, r["tools"])
        else:
            prompt = tok.apply_chat_template(messages, tools=r["tools"], tokenize=False, add_generation_prompt=True)
            x = tok(prompt, return_tensors="pt").to(GPU)
            with torch.no_grad():
                out = model.generate(**x, max_new_tokens=MOST, do_sample=False, pad_token_id=tok.eos_token_id)
            text = tok.decode(out[0][x["input_ids"].shape[1]:], skip_special_tokens=False)
            name, args = first_action(text)
            if GPU == "mps":
                torch.mps.empty_cache()  # requests differ in length, and it keeps a buffer for every size
        s = score(r["expect"], name, args)
        totals = [t + v for t, v in zip(totals, s)]
        for group, key in ((by_kind, r["kind"]), (by_os, r["os"])):
            k = group.setdefault(key, [0, 0])
            k[0], k[1] = k[0] + s[2], k[1] + 1
        log.append({"os": r["os"], "kind": r["kind"], "ask": messages[-1]["content"], "want": r["expect"], "got": [name, args], "text": text, "score": s})
        if not s[2] and len(misses) < 6:
            misses.append(f"  [{r['os']}] {messages[-1]['content']!r}: wanted {r['expect']['tool']} "
                          f"{json.dumps(r['expect']['args'])[:80]}, got {name} {json.dumps(args)[:80]}")
    n, who = len(rows), f"Ollama {a.ollama}" if a.ollama else f"adapter {a.adapter}" if a.adapter else f"base {a.base}"
    if a.log:
        a.log.write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in log), encoding="utf-8")
    print(f"{who}: {n} eval requests from {file.name} ({hashlib.sha256(file.read_bytes()).hexdigest()[:8]}: compare only scores of the same file)")
    print(f"  tool or not right: {totals[0] / n:.0%}   right tool: {totals[1] / n:.0%}   "
          f"right tool and arguments: {totals[2] / n:.0%}")
    for label, group in (("system", by_os), ("kind", by_kind)):
        print(f"  by {label} (tool and arguments): " + ", ".join(f"{k} {v[0]}/{v[1]}" for k, v in sorted(group.items())))
    print("\n".join(misses))


def to_ollama(a):
    """Merge the adapter into the base model, then `ollama create` from a GGUF file (--gguf) or the merged folder."""
    out = HERE / "out" / "merged"
    if not a.gguf:
        from peft import PeftModel
        tok = AutoTokenizer.from_pretrained(a.base)
        model = AutoModelForCausalLM.from_pretrained(a.base, dtype=torch.bfloat16, use_kernels=False)
        model = PeftModel.from_pretrained(model, a.adapter).merge_and_unload()
        model.save_pretrained(out, safe_serialization=True)
        tok.save_pretrained(out)
        print(f"merged -> {out}")
    src, modelfile = (a.gguf or out).resolve(), HERE / "out" / "Modelfile"
    modelfile.write_text(f"FROM {src.as_posix()}\nPARAMETER temperature 0.2\n", encoding="utf-8")
    if subprocess.run(["ollama", "create", a.name, "-f", str(modelfile)]).returncode:
        # some Ollama versions import safetensors only for some architectures; GGUF always works
        raise SystemExit(f"Ollama couldn't import {src}. Convert it with llama.cpp, then run this again with --gguf:\n"
                         f"  pip install gguf sentencepiece\n"
                         f"  python llama.cpp/convert_hf_to_gguf.py {out} --outfile {out.parent / 'jarvis-local.gguf'}\n"
                         f"  python training/finetune.py ollama --gguf {out.parent / 'jarvis-local.gguf'}")
    print(f"Ollama model ready: {a.name}. To use it, set local_model to {a.name} in Jarvis's settings.")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["train", "eval", "ollama"])
    ap.add_argument("--base", default=BASE)
    ap.add_argument("--data", type=Path, default=HERE / "data")
    ap.add_argument("--adapter", type=Path, default=None, help="default: training/out/adapter (train, ollama)")
    ap.add_argument("--epochs", type=int, default=2)
    ap.add_argument("--resume", type=Path, default=None, help="train: a checkpoint-<step>.zip to go on from")
    ap.add_argument("--lr", type=float, default=2e-4)
    ap.add_argument("--dtype", choices=["auto", "bf16", "fp16"], default="auto", help="auto: bf16 if the GPU has it")
    ap.add_argument("--rank", type=int, default=16)
    ap.add_argument("--accum", type=int, default=8, help="examples per optimizer step")
    ap.add_argument("--max-len", type=int, default=4096)
    ap.add_argument("--n", type=int, default=200, help="eval requests")
    ap.add_argument("--file", type=Path, default=None, help="eval: these requests instead of eval.jsonl")
    ap.add_argument("--log", type=Path, default=None, help="eval: write every request and answer to this file")
    ap.add_argument("--ollama", default="", help="eval: score this model in Ollama")
    ap.add_argument("--host", default="http://localhost:11434", help="eval --ollama: where Ollama is")
    ap.add_argument("--name", default="jarvis-local", help="Ollama model name")
    ap.add_argument("--gguf", type=Path, default=None, help="ollama: create from this GGUF file instead of merging")
    a = ap.parse_args()
    if a.cmd != "eval" and a.adapter is None:
        a.adapter = HERE / "out" / "adapter"
    {"train": train, "eval": evaluate, "ollama": to_ollama}[a.cmd](a)


if __name__ == "__main__":
    main()
