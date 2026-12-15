"""Real LoRA backend for the JARVIS learning loop (PyTorch + PEFT, CPU). Run in $R/venv-learning, offline.

  train  STUDENT_DIR TRAIN.jsonl OUT_DIR STEPS
  answer STUDENT_DIR ADAPTER_DIR|- PROMPTS_JSON
  export STUDENT_DIR ADAPTER_DIR OUT_DIR LLAMA_CPP_DIR LLAMA_CPP_BIN   (merge, convert to GGUF, quantize Q4_K_M)

Prints one JSON object on stdout. Never downloads anything (HF_HUB_OFFLINE / TRANSFORMERS_OFFLINE are forced).
"""
import json
import os
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import time

os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"
os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")

import torch  # noqa: E402
from transformers import AutoModelForCausalLM, AutoTokenizer  # noqa: E402

SEED = 1729
MAX_LEN = 256
LORA = {"r": 8, "lora_alpha": 16, "lora_dropout": 0.0,
        "target_modules": ["q_proj", "k_proj", "v_proj", "o_proj"], "task_type": "CAUSAL_LM"}


def load(student, adapter=None):
    tok = AutoTokenizer.from_pretrained(student, local_files_only=True)
    model = AutoModelForCausalLM.from_pretrained(student, local_files_only=True, torch_dtype=torch.float32)
    if adapter:
        from peft import PeftModel
        model = PeftModel.from_pretrained(model, adapter, local_files_only=True)
    return tok, model


def chat(tok, prompt, answer=None):
    messages = [{"role": "user", "content": prompt}]
    head = tok.apply_chat_template(messages, tokenize=False, add_generation_prompt=True, enable_thinking=False)
    return head if answer is None else (head, answer + tok.eos_token)


def train(student, data, out, steps):
    from peft import LoraConfig, get_peft_model
    torch.manual_seed(SEED)
    random.seed(SEED)
    torch.set_num_threads(max(1, os.cpu_count() or 1))
    tok, model = load(student)
    model = get_peft_model(model, LoraConfig(**LORA))
    rows = [json.loads(line) for line in Path(data).read_text(encoding="utf-8").splitlines() if line.strip()]
    examples = []
    for r in rows:
        head, tail = chat(tok, r["prompt"], r["answer"])
        h = tok(head, add_special_tokens=False)["input_ids"]
        t = tok(tail, add_special_tokens=False)["input_ids"]
        ids = (h + t)[:MAX_LEN]
        labels = ([-100] * len(h) + t)[:MAX_LEN]          # loss on the answer only
        examples.append((torch.tensor([ids]), torch.tensor([labels])))
    opt = torch.optim.AdamW([p for p in model.parameters() if p.requires_grad], lr=2e-4)
    model.train()
    start, losses = time.time(), []
    order = []
    for step in range(int(steps)):
        if not order:
            order = list(range(len(examples)))
            random.shuffle(order)                         # deterministic epochs (fixed seed)
        ids, labels = examples[order.pop()]
        loss = model(input_ids=ids, labels=labels).loss
        loss.backward()
        opt.step()
        opt.zero_grad()
        losses.append(float(loss))
    model.save_pretrained(out)
    return {"backend": "peft", "steps": int(steps), "train_loss": round(sum(losses[-10:]) / len(losses[-10:]), 4),
            "seconds": round(time.time() - start, 1), "lora": LORA, "torch": torch.__version__}


def answer(student, adapter, prompts):
    torch.set_num_threads(max(1, os.cpu_count() or 1))
    tok, model = load(student, None if adapter == "-" else adapter)
    model.eval()
    out = []
    for prompt in json.loads(prompts):
        ids = tok(chat(tok, prompt), return_tensors="pt", add_special_tokens=False)
        start = time.time()
        with torch.no_grad():
            gen = model.generate(**ids, max_new_tokens=40, do_sample=False, pad_token_id=tok.eos_token_id)
        text = tok.decode(gen[0][ids["input_ids"].shape[1]:], skip_special_tokens=True)
        out.append({"text": text.strip(), "seconds": round(time.time() - start, 3)})
    return {"answers": out}


def export(student, adapter, out, llama_dir, llama_bin):
    """Merge the LoRA into the student, convert to GGUF (pinned llama.cpp), quantize to Q4_K_M."""
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    tok, model = load(student, adapter)
    merged = model.merge_and_unload()
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        merged.save_pretrained(tmp, safe_serialization=True)
        tok.save_pretrained(tmp)
        f16 = out / "merged-f16.gguf"
        subprocess.run([sys.executable, str(Path(llama_dir) / "convert_hf_to_gguf.py"), tmp, "--outtype", "f16",
                        "--outfile", str(f16)], check=True, capture_output=True, timeout=3600)
    final = out / "model-Q4_K_M.gguf"
    subprocess.run([str(Path(llama_bin) / "llama-quantize"), str(f16), str(final), "Q4_K_M"], check=True,
                   capture_output=True, timeout=3600)
    f16.unlink()
    return {"gguf": str(final), "bytes": final.stat().st_size}


def main():
    cmd, *args = sys.argv[1:]
    result = {"train": train, "answer": answer, "export": export}[cmd](*args)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
