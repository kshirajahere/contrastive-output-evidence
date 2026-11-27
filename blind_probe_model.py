"""Pinned Qwen inference for blinded behavioral probes and controls."""

import hashlib
import json
import time
from pathlib import Path

import modal

MODEL = "Qwen/Qwen2.5-Coder-3B-Instruct"
REVISION = "488639f1ff808d1d3d0ba301aef8c11461451ec5"
WORK = Path("work/blind_probes")
IMAGE = (
    modal.Image.debian_slim(python_version="3.11")
    .pip_install("torch==2.6.0", "transformers==4.49.0", "hf-xet==1.1.10")
    .env({"HF_HOME": "/cache", "HF_HUB_DOWNLOAD_TIMEOUT": "120"})
)
app = modal.App("blind-behavior-review", image=IMAGE)


@app.cls(gpu="L40S", timeout=1800, volumes={
    "/cache": modal.Volume.from_name("specdelta-model-cache", create_if_missing=True),
})
class Reviewer:
    @modal.enter()
    def load(self):
        import torch
        from transformers import AutoModelForCausalLM, AutoTokenizer

        self.tokenizer = AutoTokenizer.from_pretrained(MODEL, revision=REVISION, padding_side="left")
        self.model = AutoModelForCausalLM.from_pretrained(
            MODEL, revision=REVISION, torch_dtype=torch.bfloat16, attn_implementation="sdpa",
        ).to("cuda").eval()
        self.model.generation_config.do_sample = False
        self.model.generation_config.temperature = None
        self.model.generation_config.top_p = None
        self.model.generation_config.top_k = None
        print("Loaded pinned reviewer", torch.cuda.get_device_name(), flush=True)

    @modal.method()
    def infer(self, rows, mode, seed=0):
        import torch

        if mode == "contrast":
            return self.score_continuations(rows)
        started = time.perf_counter()
        outputs = {}
        prefill = {"self_generate": '{"code":"', "self_plan": '{"probes":[', "self_values": '{"values":[',
                   "self_value": '{"'}.get(mode, "")
        prefix = self.tokenizer.encode(prefill, add_special_tokens=False)
        tokenized = [
            (r, self.tokenizer.apply_chat_template(
                [{"role": "user", "content": r["prompt"]}], tokenize=True, add_generation_prompt=True
            ) + prefix) for r in rows
        ]
        tokenized.sort(key=lambda item: len(item[1]))
        max_new = 512 if mode in {"plan", "self_generate", "self_plan"} else 96 if mode == "self_value" else 192
        if mode == "self_generate":
            torch.manual_seed(seed)
        for i in range(0, len(tokenized), 24):
            batch = tokenized[i:i + 24]
            device = self.tokenizer.pad({"input_ids": [ids for _, ids in batch]},
                                        return_tensors="pt").to("cuda")
            with torch.inference_mode():
                if mode in {"direct", "recognize", "binary"}:
                    alphabet = {"direct": "ABCDE", "recognize": "ABC", "binary": "AB"}[mode]
                    choices = [self.tokenizer.encode(letter, add_special_tokens=False) for letter in alphabet]
                    if any(len(choice) != 1 for choice in choices):
                        raise ValueError("Expected single-token direct labels")
                    logits = self.model(**device, logits_to_keep=1).logits[:, -1].float()
                    values = logits[:, [c[0] for c in choices]].softmax(-1).tolist()
                else:
                    options = {"do_sample": True, "temperature": 0.75, "top_p": 0.95} if mode == "self_generate" else {}
                    output = self.model.generate(**device, max_new_tokens=max_new, **options)
                    generated = output[:, device["input_ids"].shape[1]:].tolist()
                    values = [prefill + value for value in self.tokenizer.batch_decode(generated, skip_special_tokens=True)]
            for j, (row, ids) in enumerate(batch):
                record = dict(id=row["id"], output=values[j], input_tokens=len(ids))
                if mode not in {"direct", "recognize", "binary"}:
                    record["output_tokens"] = sum(x != self.tokenizer.pad_token_id for x in generated[j])
                outputs[row["id"]] = record
            print(f"{mode} {min(i+24,len(rows))}/{len(rows)}", flush=True)
        return [outputs[r["id"]] for r in rows], time.perf_counter() - started

    def score_continuations(self, rows):
        import torch

        start = time.perf_counter()
        records, batches = {}, []
        opening = self.tokenizer.encode('{"value":', add_special_tokens=False)
        for row in rows:
            premise = self.tokenizer.apply_chat_template(
                [{"role": "user", "content": row["prompt"]}], tokenize=True, add_generation_prompt=True
            ) + opening
            targets = [self.tokenizer.encode(t, add_special_tokens=False) for t in row["targets"]]
            records[row["id"]] = dict(id=row["id"], output=[None] * len(targets),
                                      input_tokens=len(premise), target_tokens=list(map(len, targets)))
            for i, target in enumerate(targets):
                batches.append((row["id"], i, premise + target, target))
        batches.sort(key=lambda item: len(item[2]))
        for i in range(0, len(batches), 24):
            chunk = batches[i:i + 24]
            batch = self.tokenizer.pad({"input_ids": [seq for _, _, seq, _ in chunk]},
                                       return_tensors="pt").to("cuda")
            width = batch["input_ids"].shape[1]
            with torch.inference_mode():
                hidden = self.model.model(**batch, use_cache=False).last_hidden_state
                chosen = torch.cat([hidden[j, width - len(t) - 1:width - 1]
                                    for j, (_, _, _, t) in enumerate(chunk)])
                labels = torch.as_tensor([token for _, _, _, t in chunk for token in t], device="cuda")
                token_scores = []
                for block, block_labels in zip(chosen.split(128), labels.split(128), strict=True):
                    logits = self.model.lm_head(block).float()
                    good = logits.gather(1, block_labels[:, None]).squeeze(1)
                    token_scores.extend((good - logits.logsumexp(dim=1)).tolist())
            offset = 0
            for id_, j, _, target in chunk:
                end = offset + len(target)
                records[id_]["output"][j] = sum(token_scores[offset:end])
                offset = end
            if i % 240 == 0 or i + 24 >= len(batches):
                print(f"contrast {min(i + 24, len(batches))}/{len(batches)} continuations", flush=True)
        return [records[r["id"]] for r in rows], time.perf_counter() - start


@app.local_entrypoint()
def run(stage: str = "plan"):
    stages = ("direct", "trace", "verify", "visible") if stage == "score" else (stage,)
    reviewer = Reviewer()
    for mode in stages:
        if mode not in {"plan", "trace", "visible", "direct", "verify", "recognize", "replicate", "redacted",
                        "contrast", "witness", "witness_recognize", "option_context"}:
            raise ValueError(f"Unknown stage {mode}")
        path = WORK / f"{mode}_requests.json"
        encoded = path.read_bytes()
        rows = json.loads(encoded)
        inference_mode = {"witness": "contrast", "witness_recognize": "recognize",
                          "option_context": "contrast"}.get(mode, mode)
        response, seconds = reviewer.infer.remote(rows, inference_mode) if rows else ([], 0)
        result = dict(model=MODEL, revision=REVISION, stage=mode, seconds=seconds,
                      input_sha256=hashlib.sha256(encoded).hexdigest(), rows=response)
        (WORK / f"{mode}_responses.json").write_text(json.dumps(result, ensure_ascii=True) + "\n", encoding="utf-8")


@app.local_entrypoint()
def source_swap(informed_only: bool = False):
    from source_swap import run_inference

    run_inference(Reviewer(), MODEL, REVISION, informed_only=informed_only)


@app.local_entrypoint()
def self_audit():
    from self_audit_benchmark import infer

    infer(Reviewer(), MODEL, REVISION)


@app.local_entrypoint()
def self_audit_isolated():
    from self_audit_benchmark import isolated_readings

    isolated_readings(Reviewer())
